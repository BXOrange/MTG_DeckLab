"""The game engine: turn/phase/step loop, actions, goldfish (docs/02 R4.*).

Reference: docs/requirements/02_MVP_USECASES_REVISED.md R4.1-R4.3 (Game Loop, Priority,
Action Validation), UC3 (Goldfisch), docs/07 PART 1/8.

`RulesEngine` is the toolbox of rules primitives; `GameEngine` is the
loop that drives it: it walks a `TurnSequence`, opens priority windows in
which the stack resolves (RULE 117/608), runs step bodies (untap, draw,
combat damage, cleanup), and exposes validated player actions (play a
land, cast a spell, attack) plus a `legal_actions` query the UI/bot can
ask instead of guessing (docs/02 R4.3 — the frontend has no such check
today). `run_goldfish_turn` wires those together into a solo auto-turn
(UC3).
"""

from __future__ import annotations

from .. import cost_referents, keyword_costs, linked_exile, splice, replicate as replicate_mechanic, kicker_costs

from .. import physical_properties
from .. import assist, harmonize
from ..cast_cost_alternatives import choose_additional_cost
from ..cast_alt_cost_payment import SACRIFICE_SELF
from .. import cast_alt_cost_payment as alt_payment
from ..cast_alt_cost_payment import choose_alt_cost_payment

import dataclasses
import itertools
import re
import inspect
import copy
from functools import wraps
from contextlib import contextmanager
from typing import Any, Optional

from ...models.cards.card import Card
from ...models.game.events import EventType, GameEvent
from ...models.game.game_object import GameObject, Zone
from ...models.game.game_state import GameState, StackItem
from ...models.mana.mana_cost import ManaCost
from ...models.game.player import Player
from .. import (
    blitz as blitz_mechanic, card_registry, combat, condition_query, continuous, durations, face_down, mana_potential, more_than_meets_the_eye, variants,
)
from ...models.decks import formats as game_format
from ...models.decks.formats import GameFormat, get_format
from ..costs import (
    DISCARD_HAND,
    DISCARD_X,
    EXILE_FROM_GRAVEYARD_X,
    PAY_LIFE_X,
    REMOVE_COUNTERS_ANY,
    REMOVE_COUNTERS_X,
    SACRIFICE_COUNT_X,
    SACRIFICE_ENCHANTED,
    SACRIFICE_COUNT_HALF,
    SACRIFICE_COUNT_ANY,
    TAP_OTHERS_X,
    ActivationCost,
    parse_activation_cost,
)
from ..effects.core import ActivatedAbility
from ..mana_abilities import (
    hand_mana_abilities_for,
    mana_abilities_for,
    option_label,
    restriction_predicate_for_activation,
    restriction_predicate_for_cast,
    validate_color_split,
)
from ..phases import GamePhase, GameStep, default_turn_sequence
from ..rules_engine import RulesEngine
from ..rules.graveyard_evidence_mixin import (
    ALT_EVIDENCE_EXILE_SOURCE, EVIDENCE_EXILE_SOURCE, EVIDENCE_EXILE_SOURCES, FORAGE_EXILE_SOURCE, FORAGE_GRAVEYARD_CARDS,
)
from ..targeting import (
    TargetSpec,
    ability_target_specs,
    all_requirements_satisfiable,
    chooser_requirement_satisfiable,
    legal_targets,
    partition_targets,
    per_player_groups,
    validate_that_player_groups,
    requirements_with_targets,
    resolved_count,
    spell_target_specs,
    target_group_within_budget,
    with_chooser_slots,
)
from ..graveyard_cast import has_targeted_graveyard_permission, graveyard_cast_grant_for, temporary_graveyard_pool_grant
from ..top_library import (
    may_cast_flash_from_top_of_library,
    may_cast_spell_from_top_of_library,
    may_play_land_from_top_of_library,
    record_top_library_use,
    top_library_life_payment_required,
    top_library_sacrifice_type,
)

#: Maximum hand size enforced at cleanup (RULE 402.2 / 514.1).


# RULE 118.8a / 601.2b: announce granted optional life costs before paying.
_PIP_LIFE_COST = 2


@contextmanager
def _announced_pip_payment(obj, payments, undecided=()):
    fields = ("_cast_pip_life_payments", "_cast_pip_life_cost", "_cast_pip_life_undecided")
    previous = {key: obj.__dict__.get(key) for key in fields}
    obj._cast_pip_life_payments = payments
    obj._cast_pip_life_cost = _PIP_LIFE_COST * sum(payments.values())
    obj._cast_pip_life_undecided = undecided
    try:
        yield
    finally:
        for key, value in previous.items():
            if value is None:
                obj.__dict__.pop(key, None)
            else:
                setattr(obj, key, value)


def _stamp_cast_permission_cost(cast):
    """RULE 601.2b / 601.3: before anything reads ``obj.additional_cast_cost``, record on a graveyard/exile card whether
    this cast uses the card's *own* self permission (its extra cost then applies) or another one."""
    @wraps(cast)
    def stamp(self, player, obj, *args, **kwargs):
        self._stamp_own_permission_cost(player, obj, face=kwargs.get("face", "front"))
        self._stamp_imposed_cast_cost(obj)
        return cast(self, player, obj, *args, **kwargs)
    return stamp


def _stamps_imposed_cast_cost(cast):
    """RULE 601.2b: before `can_cast` reads ``obj.additional_cast_cost``, record what the battlefield's "Spells cost an
    additional ..." statics (Drought) impose on this spell now (`GameEngine._stamp_imposed_cast_cost`)."""
    @wraps(cast)
    def stamp(self, player, obj, *args, **kwargs):
        self._stamp_imposed_cast_cost(obj)
        return cast(self, player, obj, *args, **kwargs)
    return stamp


def _announced_cost_objects(additional, arguments):
    """RULE 107.1c / 601.2b: the picks a caster announced for an additional cost whose count is "any number of" -- the
    sacrificed or tapped permanents, the cards exiled from hand, one entry per counter removed -- or ``None`` when the
    spell's additional cost announces no such count."""
    if additional is None:
        return None
    if additional.sacrifice_count and additional.sacrifice_count[0] == SACRIFICE_COUNT_ANY:
        return arguments.get("sacrifice_choices")
    if additional.tap_others and additional.tap_others[0] == SACRIFICE_COUNT_ANY:
        return arguments.get("tap_choices")
    if additional.exile_hand_cards == SACRIFICE_COUNT_ANY:
        return arguments.get("hand_card_choices")
    if additional.remove_counters and additional.remove_counters[1] == REMOVE_COUNTERS_ANY:
        return arguments.get("counter_choices")
    return None


def _announces_any_number(additional) -> bool:
    return additional is not None and (
        bool(additional.sacrifice_count and additional.sacrifice_count[0] == SACRIFICE_COUNT_ANY)
        or bool(additional.tap_others and additional.tap_others[0] == SACRIFICE_COUNT_ANY)
        or additional.exile_hand_cards == SACRIFICE_COUNT_ANY
        or bool(additional.remove_counters and additional.remove_counters[1] == REMOVE_COUNTERS_ANY))


def _announce_cost_object_count(cast):
    """RULE 601.2b / 601.2f: while a cast is announced, the objects the caster picked for an "any number of" additional
    cost are known before the total cost is locked, so a spell's own "costs {N} less to cast for each <object> sacrificed /
    tapped / exiled / removed this way" reads them (`continuous`' ``announced_cost_object_count`` selector). The
    announcement is scoped to this cast."""
    signature = inspect.signature(cast)

    @wraps(cast)
    def announce(self, player, obj, *args, **kwargs):
        additional = getattr(obj, "additional_cast_cost", None)
        if not _announces_any_number(additional):
            return cast(self, player, obj, *args, **kwargs)
        bound = signature.bind(self, player, obj, *args, **kwargs)
        bound.apply_defaults()
        choices = _announced_cost_objects(additional, bound.arguments)
        previous = obj.announced_cost_object_count
        obj.announced_cost_object_count = len(choices) if choices is not None else 0
        try:
            return cast(self, player, obj, *args, **kwargs)
        finally:
            obj.announced_cost_object_count = previous

    return announce


def _choose_cast_pip_life_payment(cast):
    signature = inspect.signature(cast)

    @wraps(cast)
    def choose(self, player, obj, *args, **kwargs):
        bound = signature.bind(self, player, obj, *args, **kwargs)
        bound.apply_defaults()
        parameters = {k: v for k, v in bound.arguments.items() if k not in {"self", "player", "obj"}}
        payments = parameters.pop("pip_life_payments")
        probe = obj
        face = parameters.get("face", "front")
        if face != "front":
            card = self._face_card(obj, face)
            if card is None:
                raise ValueError("Ungültige Zauberseite")
            probe = self._spell_as(obj, card)
        limits = {}
        if face != "face_down":
            for color, count in continuous.pip_life_options_for(self.state, player, probe):
                limits[color] = limits.get(color, 0) + count
        if payments is None and limits:
            can_parameters = inspect.signature(self.can_cast).parameters
            validation = {k: v for k, v in parameters.items() if k in can_parameters}
            if not self.can_cast(player, obj, assume_mana_available=True, **validation):
                raise ValueError(f"{player.id} cannot cast {obj.name} now")
            self.state.pending_cast_payment = {
                "player_id": player.id, "instance_id": obj.instance_id,
                "kwargs": parameters, "limits": limits, "colors": list(limits), "selected": {},
            }
            self._offer_cast_pip_life_payment()
            return None
        payments = {} if payments is None else payments
        if not isinstance(payments, dict) or any(
            type(n) is not int or n < 0 or n > limits.get(color, 0) for color, n in payments.items()
        ):
            raise ValueError("Ungültige Lebenszahlung")
        life_cost = _PIP_LIFE_COST * sum(payments.values())
        if player.life < life_cost:
            raise ValueError("Nicht genug Leben für diese Zahlung")
        with _announced_pip_payment(obj, payments):
            return cast(self, player, obj, *args, **{**kwargs, "pip_life_payments": payments})
    return choose


#: `GameObject` attribute carrying the announced "gains N life" opponents while a cast runs: ``{slot: [(id, amount)]}``.
GAIN_LIFE_OPPONENTS_ATTRIBUTE = "_gain_life_opponents"
#: Which cost a "gains N life" payment belongs to: the alternative cost or the additional cost (`_pay_alt_cast_cost`,
#: `_pay_additional_cast_cost`).
ALT_GAIN_LIFE_SLOT = "alt"
ADDITIONAL_GAIN_LIFE_SLOT = "additional"
#: The cast parameters `_owed_gain_life_payments` reads (it takes the splice / replicate announcements separately).
_GAIN_LIFE_COST_PARAMETERS = ("face", "free", "alt_cost", "kicked", "buyback", "entwine", "pay_additional")


def _choose_gain_life_opponents(cast):
    """BUG-106 / RULE 601.2b, 118.9: "an opponent gains N life" is a cost, and the caster chooses the opponent while
    announcing the cast. The opponents travel into the cast as ``gain_life_opponent_ids`` (one per payment, in payment
    order); with several eligible opponents and none named, the same suspended-cast frame the Phyrexian-life payment uses
    (`GameState.pending_cast_payment`, which also resumes an effect-driven cast through `play_resolution_card`) asks the
    caster one question per payment. A single eligible opponent asks nothing; a named opponent who is not eligible is
    refused before anything is paid."""
    signature = inspect.signature(cast)

    @wraps(cast)
    def choose(self, player, obj, *args, **kwargs):
        bound = signature.bind(self, player, obj, *args, **kwargs)
        bound.apply_defaults()
        parameters = {k: v for k, v in bound.arguments.items() if k not in {"self", "player", "obj"}}
        chosen = parameters.pop("gain_life_opponent_ids")
        owed = self._owed_gain_life_payments(
            player, obj, splice_ids=parameters.get("splice_ids"), replicate=parameters.get("replicate"),
            **{name: parameters[name] for name in _GAIN_LIFE_COST_PARAMETERS})
        if not owed:
            if chosen:
                raise ValueError("This cast has no opponent who gains life")
            return cast(self, player, obj, *args, **kwargs)
        pool = self._others_gain_life_pool(player, keyword_costs.OPPONENT_SCOPE)
        if chosen is None and len(pool) > 1:
            if self.state.pending_choice:
                raise ValueError("Zuerst die offene Entscheidung abschließen")
            can_parameters = inspect.signature(self.can_cast).parameters
            if not self.can_cast(player, obj, assume_mana_available=True,
                                 **{k: v for k, v in parameters.items() if k in can_parameters}):
                raise ValueError(f"{player.id} cannot cast {obj.name} now")
            self.state.pending_cast_payment = {
                "kind": "life_gain_opponent", "player_id": player.id, "instance_id": obj.instance_id,
                "kwargs": parameters, "amounts": [amount for _, amount in owed], "chosen": [],
            }
            self._offer_cast_life_gain_opponent()
            return None
        if chosen is None:
            chosen = [pool[0].id] * len(owed) if pool else None  # one eligible opponent: nothing to ask (none: the body refuses)
        elif (not isinstance(chosen, (list, tuple)) or len(chosen) != len(owed)
              or any(type(c) is not str or c not in {p.id for p in pool} for c in chosen)):
            raise ValueError("Ungültiger Gegner für die Lebensgewinn-Kosten")
        announced: dict[str, list[tuple[str, int]]] = {}
        for (slot, amount), opponent_id in zip(owed, chosen or ()):
            announced.setdefault(slot, []).append((opponent_id, amount))
        setattr(obj, GAIN_LIFE_OPPONENTS_ATTRIBUTE, announced)
        try:
            return cast(self, player, obj, *args, **kwargs)
        finally:
            obj.__dict__.pop(GAIN_LIFE_OPPONENTS_ATTRIBUTE, None)
    return choose


class CastingMixin:
    """Casting a spell: legality, alternate costs, cost calculation, stack placement."""

    def _offer_cast_pip_life_payment(self) -> None:
        pending = self.state.pending_cast_payment
        player = self.state.player_by_id(pending["player_id"])
        obj = self.state.find_object(pending["instance_id"])
        index = len(pending["selected"])
        color = pending["colors"][index]
        maximum = min(pending["limits"][color], player.life // _PIP_LIFE_COST - sum(pending["selected"].values()))
        can_parameters = inspect.signature(self.can_cast).parameters
        validation = {k: v for k, v in pending["kwargs"].items() if k in can_parameters}
        cost_parameters = inspect.signature(self.effective_cast_cost).parameters
        cost_args = {k: v for k, v in pending["kwargs"].items() if k in cost_parameters}
        allowed = []
        for n in range(maximum + 1):
            payments = {**pending["selected"], color: n}
            with _announced_pip_payment(obj, payments, pending["colors"][index + 1:]):
                payable = self.can_cast(player, obj, **validation)
                if not payable and self.can_cast(player, obj, assume_mana_available=True, **validation):
                    cost = self.effective_cast_cost(player, obj, **cost_args)
                    trial_player = copy.copy(player)
                    trial_player.life -= obj._cast_pip_life_cost
                    payable = mana_potential.is_castable_via_potential(
                        self, trial_player, cost,
                        allows_restriction=restriction_predicate_for_cast(obj, has_x=cost.has_variable),
                        require_source_kind=getattr(obj, "mana_source_kind_restriction", None),
                    )
                if payable:
                    allowed.append(n)
        if not allowed:
            self.state.pending_cast_payment = None
            raise ValueError(f"{player.id} cannot pay for {obj.name}")
        self.rules._offer_cast_pip_life_payment(allowed)

    def _resume_cast_pip_life_payment(self) -> None:
        pending = self.state.pending_cast_payment
        if len(pending["selected"]) < len(pending["colors"]):
            self._offer_cast_pip_life_payment()
        else:
            self.state.pending_cast_payment = None
            cast = self.cast_spell
            if pending.get("resolution_play"):
                self.rules.open_choice(pending["resolution_play"])
                cast = self.play_resolution_card
            cast(self.state.player_by_id(pending["player_id"]),
                 self.state.find_object(pending["instance_id"]),
                 pip_life_payments=pending["selected"], **pending["kwargs"])

    def _in_main_phase(self) -> bool:
        return self.state.current_step in ("main1", "main2")
    def _face_card(self, obj: GameObject, face: str = "front") -> Optional[Card]:
        """The `Card` ``face`` ("front"/"back"/"fuse") refers to for ``obj``.

        "front" is always ``obj.card`` as it currently stands — which also
        makes this work after a second face has already been switched to,
        since at that point "the current face" *is* the back. "back" is
        whatever `Card.back_face` captured — a modal DFC's back (RULE
        712.10), a split card's other half (RULE 709.3), or an Adventure's
        instant/sorcery half (RULE 716.2b) — or None if nothing was
        captured for this card. "fuse" is a split card's synthetic combined
        cast (RULE 709.4, `Card.fuse_face`), or None without Fuse. Read-only:
        never mutates ``obj``, so callers can use it to preview an un-chosen
        face (e.g. for `legal_actions`) without committing to it.
        """
        if face == "back":
            if obj.card.is_transforming:
                # RULE 712.2 / 310.1: a transforming DFC (a Battle's Siege flip side included) is cast
                # and played front face up only; its back is reached by transforming, never from a zone.
                return None
            return obj.card.back_face()
        if face == "fuse":
            return obj.card.fuse_face()
        if face == "overload":
            if obj.overloaded:
                return obj.card
            if "overload" not in obj.parametric_keywords:
                return None
            from ...parser.oracle.catalogue.overload import variant
            from ...parser.oracle.gate import parse_oracle

            altered = variant(obj.card)
            return altered if altered is not None and parse_oracle(altered).modeled else None
        if face == "cleave":
            if obj.cleaved:
                return obj.card
            if "cleave" not in obj.parametric_keywords:
                return None
            from ...parser.oracle.catalogue.cleave import variant as cleave_variant
            from ...parser.oracle.gate import parse_oracle

            cleaved = cleave_variant(obj.card)
            return cleaved if cleaved is not None and parse_oracle(cleaved).modeled else None
        if face == "prototype":
            from ..prototype import card_for

            return card_for(obj.card)
        if face == "disturb":
            if self._disturb_cost(obj) is None:
                return None
            return obj.card if obj.transformed else obj.card.back_face()
        if face == more_than_meets_the_eye.CONVERTED_FACE:
            # RULE 702.162a / 712.6b: cast converted, the spell has only its back face's characteristics. Once
            # `cast_spell` has switched ``obj`` onto that face, "the current face" already is the back.
            if obj.transformed:
                return obj.card
            return obj.card.back_face() if more_than_meets_the_eye.cost_of(obj) is not None else None
        if face == "face_down":
            # RULE 702.37a/702.168a: casting a card face down is a fourth
            # "face" — the synthetic 2/2 with no text and a flat {3}
            # alternative cost (`game/face_down.py`). Only a card whose own
            # morph/disguise keyword grants that permission has one, so
            # ``None`` here is exactly the RULE 702.37d "you can't normally
            # cast a card face down" default, and `can_cast` fails closed.
            kind = face_down.cast_face_down_kind(obj)
            return face_down.face_down_card(kind) if kind else None
        return obj.characteristic_card()
    @staticmethod
    def _disturb_cost(obj: GameObject) -> Optional[ManaCost]:
        raw = getattr(obj, "_disturb_cast_cost", None)
        if raw is None and obj.card.is_transforming and obj.card.back_face() is not None:
            raw = (obj.parametric_keywords.get("disturb") or {}).get("cost")
        return ManaCost.parse(raw) if raw else None

    def _flashback_cost(self, obj: GameObject) -> Optional["ManaCost"]:
        """RULE 702.34b: ``obj``'s Flashback cost as a `ManaCost`, or
        ``None`` if it carries no Flashback keyword (or one with no parsed
        cost) and no *granted* one either.

        A granted flashback (MEC-24 — "target instant or sorcery card in
        your graveyard gains flashback [until end of turn]", Recoup/
        Snapcaster Mage-shaped) has no printed keyword to read; its cost
        comes from `GameState.temp_flashback_grants` instead, the same
        "no printed text, assemble the cost from the grant" split
        `_escape_cost`'s own `continuous.granted_escape_for` branch uses.
        """
        param = (getattr(obj, "parametric_keywords", None) or {}).get("flashback")
        if param and param.get("cost"):
            return keyword_costs.keyword_mana_cost(param["cost"])  # BUG-105: the mana of "{1}{U}, Pay 3 life"
        granted = self.state.temp_flashback_grants.get(obj.instance_id)
        if granted is not None:
            return ManaCost.parse(str(granted))
        return None
    @staticmethod
    def _flashback_nonmana_cost(obj: GameObject) -> Optional["ActivationCost"]:
        """RULE 702.34a: what a Flashback cost asks beyond its mana ("Pay 3 life", "Sacrifice three creatures"), as the
        additional cost a flashback cast pays (`_stamp_own_permission_cost`), or ``None`` when it is all mana."""
        param = (getattr(obj, "parametric_keywords", None) or {}).get("flashback") or {}
        return keyword_costs.keyword_nonmana_cost(param["cost"]) if param.get("cost") else None

    @staticmethod
    def _foretell_cost(obj: GameObject) -> Optional["ManaCost"]:
        """Return the printed Foretell cost, if present."""
        param = (getattr(obj, "parametric_keywords", None) or {}).get("foretell")
        if not param or not param.get("cost"):
            return None
        return ManaCost.parse(str(param["cost"]))

    def _can_cast_foretold(self, player: Player, obj: GameObject) -> bool:
        """RULE 702.143d: cast a foretold card from exile on a later turn."""
        return (
            obj in player.exile and bool(getattr(obj, "foretold", False))
            and self._foretell_cost(obj) is not None
            and self.state.internal_turn.number > int(getattr(obj, "foretold_turn", -1) or -1)
        )

    #: RULE 702.143a: the mana paid to exile a hand card face down as foretell's special action.
    FORETELL_ACTION_COST = "{2}"

    def _foretell_action_cost(self, player: Player, obj: GameObject) -> "ManaCost":
        """The {2} of RULE 702.143a after "foretelling cards from your hand costs {1} less" statics (`keyword_cost_changes`)."""
        return self._keyword_cost_adjusted(ManaCost.parse(self.FORETELL_ACTION_COST), "foretell", player, obj)

    def can_foretell(self, player: Player, obj: GameObject, *, assume_mana_available: bool = False) -> bool:
        """RULE 702.143a's hand-zone special action, including its {2} (reduced by `_foretell_action_cost`)."""
        if obj not in player.hand:
            return False
        if player is not self.state.active_player and not continuous.keyword_action_any_turn(
            self.state, player.id, "foretell",
        ):
            return False
        if self._foretell_cost(obj) is None:
            return False
        return assume_mana_available or player.mana_pool.can_pay(
            self._foretell_action_cost(player, obj), life_available=player.life,
        )

    @staticmethod
    def _suspend_params(obj: GameObject) -> Optional[dict[str, Any]]:
        """Return the printed Suspend parameters, if this card has them.

        RULE 702.62a's first ability is a hand-zone special action. A
        Suspend granted later (for example by Delay) deliberately does not
        create that action: it has no printed ``N—cost`` to pay.
        """
        params = (getattr(obj, "parametric_keywords", None) or {}).get("suspend")
        if not isinstance(params, dict) or params.get("cost") is None:
            return None
        try:
            if params.get("n") != "X" and int(params.get("n", 0)) < 0:
                return None
        except (TypeError, ValueError):
            return None
        return params

    def can_suspend(self, player: Player, obj: GameObject, *, x: Optional[int] = None,
                    assume_mana_available: bool = False) -> bool:
        """RULE 702.62a: may ``player`` suspend this hand card now?"""
        params = self._suspend_params(obj)
        if obj not in player.hand or player is not self.state.active_player or params is None:
            return False
        # Suspending is permitted only at a time the card could be cast.
        # ``can_cast`` cannot be reused because it also requires payment of
        # the normal mana cost, which is precisely what Suspend replaces.
        card = obj.card
        sorcery_speed = not (card.is_instant or combat.has(obj, "flash"))
        if sorcery_speed and (not self._in_main_phase() or bool(self.state.stack)):
            return False
        chosen_x = int(params.get("min_x", 0)) if x is None else x
        if params.get("n") == "X" and (not isinstance(chosen_x, int) or isinstance(chosen_x, bool)
                or chosen_x < int(params.get("min_x", 0))):
            return False
        cost = ManaCost.parse(str(params["cost"])).with_x(chosen_x)
        return assume_mana_available or player.mana_pool.can_pay(cost, life_available=player.life)

    def max_affordable_suspend_x(self, player: Player, obj: GameObject) -> int:
        params = self._suspend_params(obj) or {}
        bound = player.mana_pool.total() + mana_potential.max_potential_total(self, player)
        for chosen in range(bound, int(params.get("min_x", 0)) - 1, -1):
            if self.can_suspend(player, obj, x=chosen, assume_mana_available=True):
                cost = ManaCost.parse(str(params["cost"])).with_x(chosen)
                if mana_potential.is_castable_via_potential(self, player, cost):
                    return chosen
        return -1

    def suspend(self, player: Player, obj: GameObject, *, x: int = 0) -> None:
        """Pay Suspend's alternate cost and exile the card with time counters.

        This is a special action, so it never uses the stack (RULE 116.2f).
        The existing upkeep trigger scans exile for the printed keyword plus
        these counters; no separate marker is necessary for a printed
        Suspend card.
        """
        if not self.can_suspend(player, obj, x=x):
            if self.can_suspend(player, obj, x=x, assume_mana_available=True):
                try:
                    params = self._suspend_params(obj)
                    assert params is not None
                    self.auto_tap_for(player, cost=ManaCost.parse(str(params["cost"])).with_x(x))
                except ValueError:
                    pass
        if not self.can_suspend(player, obj, x=x):
            raise ValueError(f"{player.id} cannot suspend {obj.name} now")
        params = self._suspend_params(obj)
        assert params is not None
        player.mana_pool.pay(ManaCost.parse(str(params["cost"])).with_x(x), life_available=player.life)
        self.rules.exile(obj)
        obj.add_counters("time", x if params["n"] == "X" else int(params["n"]))

    def foretell(self, player: Player, obj: GameObject) -> None:
        """Pay {2}, then exile a hand card face down (no stack involved)."""
        cost = self._foretell_action_cost(player, obj)
        if not self.can_foretell(player, obj):
            if self.can_foretell(player, obj, assume_mana_available=True):
                try:
                    self.auto_tap_for(player, cost=cost)
                except ValueError:
                    pass
        if not self.can_foretell(player, obj):
            raise ValueError(f"{player.id} cannot foretell {obj.name} now")
        player.mana_pool.pay(cost, life_available=player.life)
        self.rules.exile(obj)
        obj.face_down_in_exile = True
        obj.foretold = True
        obj.foretold_turn = self.state.internal_turn.number
    @staticmethod
    def _mutate_cost(obj: GameObject) -> Optional["ManaCost"]:
        """RULE 702.140b: ``obj``'s Mutate cost as a `ManaCost`, or ``None``
        if it carries no Mutate keyword (or one with no parsed cost) — the
        same shape `_buyback_cost`/`_flashback_cost` take for their own
        keywords' costs."""
        param = (getattr(obj, "parametric_keywords", None) or {}).get("mutate")
        if not param or not param.get("cost"):
            return None
        return ManaCost.parse(str(param["cost"]))
    def _warp_cost(self, obj):
        from ...models.mana.mana_cost import ManaCost
        raw = (obj.parametric_keywords or {}).get("warp", {}).get("cost")
        return ManaCost.parse(raw) if raw else continuous.granted_warp_cost_for(self.state, obj)

    @staticmethod
    def _plot_cost(obj: GameObject) -> Optional[ManaCost]:
        raw = obj.parametric_keywords.get("plot", {}).get("cost")
        return ManaCost.parse(raw) if raw else None

    def _plot_action_cost(self, player: Player, obj: GameObject) -> Optional[ManaCost]:
        """The plot cost after "plotting cards from your hand costs {2} less" statics (`keyword_cost_changes`, RULE 601.2f)."""
        return self._keyword_cost_adjusted(self._plot_cost(obj), "plot", player, obj)

    def can_plot(self, player: Player, obj: GameObject, *, assume_mana_available: bool = False) -> bool:
        # RULE 702.170a / 116.2k: Plot is a special action at sorcery timing.
        if obj not in player.hand or not self._sorcery_speed_ok(player):
            return False
        priority = self.state.priority_player_index
        if priority is not None and self.state.players[priority] is not player:
            return False
        cost = self._plot_action_cost(player, obj)
        return cost is not None and (
            assume_mana_available or player.mana_pool.can_pay(cost, life_available=player.life)
        )

    def plot(self, player: Player, obj: GameObject) -> None:
        from ..effects.exile_spell_and_plot import designate_plotted

        if not self.can_plot(player, obj, assume_mana_available=True):
            raise ValueError(f"{player.id} cannot plot {obj.name} now")
        cost = self._plot_action_cost(player, obj)
        assert cost is not None
        if not player.mana_pool.can_pay(cost, life_available=player.life):
            self.auto_tap_for(player, cost=cost, reserved_ids=(obj.instance_id,))
        life_spent = player.mana_pool.pay(cost, life_available=player.life)
        self.rules.lose_life(player, life_spent, cause="cost")
        self.rules.exile(obj)
        designate_plotted(self.state, obj)
        self.give_priority(player)

    def _has_plot_permission(self, player, obj):
        # RULE 702.170d: the owner may cast a plotted card from exile without paying its mana cost, as a sorcery,
        # on a later turn than the one it became plotted on (and only the visit that was plotted, RULE 400.7).
        return (obj.zone == Zone.EXILE and obj.owner_id == player.id
                and obj.plotted_card
                and obj.plot_exiled_incarnation == obj.zone_incarnation
                and self.state.internal_turn.number > obj.plot_exiled_turn)

    def _has_warp_permission(self, player, obj):
        # RULE 702.185a/b: owner only, after this turn, same exiled object.
        return (obj.zone == Zone.EXILE and obj.owner_id == player.id
                and obj.warped_card
                and obj.warp_exiled_incarnation == obj.zone_incarnation
                and self.state.internal_turn.number > obj.warp_exiled_turn)

    @staticmethod
    def _evoke_cost(obj: GameObject) -> Optional["ManaCost"]:
        """RULE 702.74b: ``obj``'s Evoke cost as a `ManaCost`, or ``None``
        if it carries no Evoke keyword (or one with no parsed cost) — the
        same shape `_mutate_cost`/`_escalate_cost` take for their own
        cost-bearing keywords. Structurally closest to Mutate (a hand-cast
        substitution with its own post-resolution behaviour), not
        Flashback/Escape (both graveyard-only) — see `_finish` in
        `game/rules/casting_mixin.py`'s `_resolve_permanent_spell` for the
        "sacrificed when it enters" half (MEC-42, Ashling, the Limitless's
        own granted evoke also reads this).
        """
        param = (getattr(obj, "parametric_keywords", None) or {}).get("evoke")
        if not param or not param.get("cost"):
            return None
        return ManaCost.parse(str(param["cost"]))

    @staticmethod
    def _surge_cost(obj: GameObject) -> Optional["ManaCost"]:
        """RULE 702.117a: ``obj``'s Surge cost as a `ManaCost`, or ``None``
        if it carries no Surge keyword (or one with no parsed cost) — the
        same shape as `_evoke_cost`/`_mutate_cost`."""
        param = (getattr(obj, "parametric_keywords", None) or {}).get("surge")
        if not param or not param.get("cost"):
            return None
        return ManaCost.parse(str(param["cost"]))

    def _emerge_payment(
        self, player: Player, obj: GameObject, chosen_id: Optional[int] = None,
    ) -> Optional[tuple[ActivationCost, GameObject]]:
        """RULE 702.119a,c: lock the sacrifice choice before calculating the total cost."""
        param = (getattr(obj, 'parametric_keywords', None) or {}).get('emerge')
        if not param or not param.get('cost'):
            return None
        self.recompute_continuous_effects()
        for victim in self.state.permanents_controlled_by(player.id):
            if (not victim.is_creature or victim.cant_be_sacrificed_this_turn
                    or (chosen_id is not None and victim.instance_id != chosen_id)):
                continue
            base = ManaCost.parse(str(param['cost']))
            # Increases (including commander tax) precede generic reductions, RULE 601.2f.
            base = base.increase_generic(self.commander_tax(player, obj))
            cost = self._adjust_cost(base, player, obj, extra_reduction=int(victim.mana_value))
            payment = ActivationCost(mana=cost)
            if self._can_pay_alt_cast_cost(player, obj, payment):
                return payment, victim
        return None

    def _offering_payment(self, player: Player, obj: GameObject, chosen_id: Optional[int] = None):
        """Lock a legal Offering sacrifice and its corresponding mana payment."""
        from .. import offering

        quality = (obj.parametric_keywords.get("offering") or {}).get("quality")
        if not quality:
            return None
        prohibit_nonland = continuous.cost_restricted(self.state, "sacrifice_nonland_permanent")
        base = self.rules.mana_cost_of(obj.card).increase_generic(self.commander_tax(player, obj))
        for victim in self.state.permanents_controlled_by(player.id):
            if chosen_id is not None and victim.instance_id != chosen_id:
                continue
            if victim.cant_be_sacrificed_this_turn or (prohibit_nonland and not victim.is_land):
                continue
            if not self._matches_sacrifice_type(victim, quality, state=self.state, source=obj):
                continue
            for reduction in offering.reductions(self.rules.mana_cost_of(victim.characteristic_card())):
                cost = self._adjust_cost(base, player, obj, offering_reduction=reduction)
                payment = ActivationCost(mana=cost)
                if self._can_pay_alt_cast_cost(player, obj, payment):
                    return payment, victim
        return None

    def _surge_enabled(self, player: Player) -> bool:
        """RULE 702.117a: a Surge cost may be paid only "if you or one of
        your teammates has cast another spell this turn". The engine has no
        team play (RULE 810), so only ``player``'s own count applies; read
        while the surge spell is not yet cast, so it counts *other* spells."""
        return self.state.spells_cast_this_turn.get(player.id, 0) > 0

    @staticmethod
    def _evoke_exile_hand_color(obj: GameObject) -> Optional[str]:
        """The coloured-card alternative Evoke payment, if printed."""
        param = (getattr(obj, "parametric_keywords", None) or {}).get("evoke") or {}
        color = param.get("exile_hand_card_color")
        return str(color) if color in {"W", "U", "B", "R", "G"} else None

    def _has_evoke(self, obj: GameObject) -> bool:
        return (
            self._evoke_cost(obj) is not None
            or self._evoke_exile_hand_color(obj) is not None
            or continuous.granted_evoke_cost_for(self.state, obj) is not None
        )
    @staticmethod
    def _entwine_cost(obj: GameObject) -> Optional["ManaCost"]:
        """RULE 702.42a: ``obj``'s Entwine cost as a `ManaCost`, or ``None``
        if it isn't a modal spell carrying one.

        Entwine is an *additional* cost that changes what the modal header
        means — pay it and "choose one" becomes "choose all" — so unlike
        Kicker/Buyback it isn't stored as a parametric keyword on the card
        but on the modal block itself (`effect_binder._attach_modes`), next
        to the modes it upgrades.
        """
        raw = getattr(obj, "spell_modes_entwine", None)
        if not raw:
            return None
        return keyword_costs.keyword_mana_cost(raw)  # MEC-187: "Entwine--Sacrifice two lands" owes no mana
    @staticmethod
    def _escalate_cost(obj: GameObject) -> Optional["ManaCost"]:
        """RULE 702.120: ``obj``'s Escalate cost as a `ManaCost`, or ``None``
        if it carries no Escalate keyword (or one with no parsed cost) —
        the same shape `_buyback_cost`/`_mutate_cost` take for their own
        cost-bearing keywords. Already a plain parsed parametric keyword
        (`parser/oracle/catalogue/keywords.py`'s cost-bearing table) —
        Escalate needed no parser handler of its own (MEC-31): only
        `_modal_extra_cost` below, which reads this once per mode chosen
        *beyond the first*, was missing.
        """
        param = (getattr(obj, "parametric_keywords", None) or {}).get("escalate")
        if not param or not param.get("cost"):
            return None
        raw = str(param["cost"])
        return ManaCost.parse(raw) if raw.lstrip().startswith("{") else None

    @staticmethod
    def _escalate_discard_count(obj: GameObject, mode: Any) -> int:
        """RULE 702.120a: discard costs are paid once per additional mode."""
        if not isinstance(mode, (list, tuple)):
            return 0
        param = (getattr(obj, "parametric_keywords", None) or {}).get("escalate") or {}
        raw = str(param.get("cost", ""))
        if re.fullmatch(r"discard (?:a|one|\d+) cards?", raw.strip(), re.I) is None:
            return 0
        return parse_activation_cost(raw).discard * max(0, len(mode) - 1)

    @staticmethod
    def _keyword_additional_costs(obj: GameObject, kicked: Any = 0, buyback: bool = False,
                                  entwine: bool = False) -> list["ActivationCost"]:
        """RULE 601.2b / 702.33a / 702.27a (BUG-105): what the Kicker and Buyback costs this cast pays ask beyond their mana
        ("Kicker--Sacrifice a land", "Buyback--Pay 3 life"), one `ActivationCost` per payment, so they join the spell's
        additional cost and are paid by the one additional-cost payer. MEC-187 adds the other keyword additional costs of the
        cast: Entwine's (RULE 702.42a, "Sacrifice two lands"), each announced Splice card's (RULE 702.47a, `splice.announced`)
        and every Replicate payment's (RULE 702.56a, `replicate.announced`)."""
        keywords = getattr(obj, "parametric_keywords", None) or {}
        extras: list["ActivationCost"] = []
        kicker = keyword_costs.keyword_nonmana_cost((keywords.get("kicker") or {}).get("cost") or "")
        if kicker is not None:
            extras.extend(dataclasses.replace(kicker) for _ in range(kicker_costs.kicked_count(kicked)))
        if buyback:
            paid = keyword_costs.keyword_nonmana_cost((keywords.get("buyback") or {}).get("cost") or "")
            if paid is not None:
                extras.append(paid)
        if entwine:
            paid = keyword_costs.keyword_nonmana_cost(getattr(obj, "spell_modes_entwine", None) or "")
            if paid is not None:
                extras.append(paid)
        extras.extend(dataclasses.replace(part) for part in getattr(obj, "_splice_extra_costs", ()))
        extras.extend(dataclasses.replace(part) for part in getattr(obj, "_replicate_extra_costs", ()))
        return extras

    def _additional_cost_with_escalate(self, obj: GameObject, mode: Any, x: int,
                                      cost: Optional["ActivationCost"], pay_additional: bool,
                                      kicked: Any = 0, buyback: bool = False, entwine: bool = False) -> Optional["ActivationCost"]:
        """RULE 601.2f/702.120a: combine mandatory Escalate, and (BUG-105) the non-mana part of the Kicker and Buyback costs
        this cast pays, with other cast costs.

        One selection pays the whole discard count, so the same card cannot
        satisfy an existing additional cost and an Escalate payment twice.
        """
        extra = self._escalate_discard_count(obj, mode)
        keyword_extras = self._keyword_additional_costs(obj, kicked, buyback, entwine)
        if not extra and not keyword_extras:
            return cost
        if getattr(obj, "additional_cast_cost_optional", False) and not pay_additional:
            cost = None
        elif cost is not None and cost.either_alt is not None and pay_additional:
            cost = cost.either_alt
        elif cost is not None and cost.sacrifice_or_mana and not pay_additional:
            cost = None
        combined = copy.copy(cost) if cost is not None else ActivationCost()
        combined.either_alt = None
        combined.sacrifice_or_mana = False
        if combined.discard != DISCARD_HAND:
            combined.discard = (x if combined.discard == DISCARD_X else combined.discard) + extra
        for paid in keyword_extras:
            # RULE 107.3: a Kicker or Buyback "Discard X cards" is the spell's own X, announced with the cast.
            if paid.discard == DISCARD_X:
                paid = dataclasses.replace(paid, discard=x)
            combined = keyword_costs.add_additional_costs(combined, paid)
        # "Discard your hand" can be paid after the individual Escalate
        # discards. The combined payment discards every remaining hand card;
        # can_cast separately validates the chosen Escalate cards first.
        return combined

    @staticmethod
    def _escalate_tap_count(obj: GameObject, mode: Any) -> int:
        """RULE 702.120 Escalate—"Tap an untapped creature you control": how many creatures a chosen mode *combination* taps
        (one per mode beyond the first); 0 for a card without that cost or a single mode."""
        if not getattr(obj, "spell_modes_escalate_tap", False) or not isinstance(mode, (list, tuple)):
            return 0
        return max(0, len(mode) - 1)

    def _escalate_tap_candidates(self, player: Player) -> list[GameObject]:
        """Untapped creatures ``player`` controls that could pay an Escalate tap, least valuable (lowest power) first.
        Summoning sickness does not matter: the cost is not a {T} ability of the creature."""
        return sorted(
            (o for o in self.state.permanents() if o.controller_id == player.id and o.is_creature and not o.tapped),
            key=lambda o: (o.power or 0, o.instance_id),
        )

    def _modal_extra_cost(self, obj: GameObject, mode: Any) -> Optional["ManaCost"]:
        """RULE 702.172a Spree / RULE 702.120 Escalate (MEC-31): the extra
        mana a chosen mode *combination* costs on top of the spell's own
        printed cost, for a "choose one or more" modal block whose modes
        aren't priced identically.

        Spree prices each mode individually — ``obj.spell_modes[i]["cost"]``
        (attached per option by `effect_binder._build_mode_entries` from the
        parser's ``modes["mode_costs"]``, or a hand-authored catalogue
        entry's own ``modes`` dict) — so the total is the sum of every
        *chosen* mode's own cost. Escalate is the opposite split: one flat
        keyword cost (`_escalate_cost`) paid once per mode chosen *beyond
        the first*, regardless of which modes those are — Blessed
        Alliance's "Escalate {2}" printed once, not per mode. The two never
        appear on the same card; Spree is checked first since it's the one
        that needs ``obj.spell_modes`` at all.

        ``None`` (no surcharge) for a bare int/``"both"`` mode — neither
        mechanic's header is ever anything but "choose one or more", so a
        single-mode/"both" selection can't be either — or when ``obj``
        carries neither.
        """
        if isinstance(mode, int) and not isinstance(mode, bool):
            # RULE 702.183 Tiered: "choose one" additional cost — the one chosen mode prices itself.
            mode = [mode]
        if not isinstance(mode, (list, tuple)):
            return None
        modes = list(getattr(obj, "spell_modes", None) or [])
        total: Optional["ManaCost"] = None
        for i in mode:
            if 0 <= i < len(modes):
                raw = modes[i].get("cost")
                if raw:
                    piece = ManaCost.parse(str(raw))
                    total = piece if total is None else total.add(piece)
        if total is not None:
            return total
        escalate_cost = self._escalate_cost(obj)
        if escalate_cost is None:
            return None
        extra = max(0, len(mode) - 1)
        if extra <= 0:
            return None
        total = escalate_cost
        for _ in range(extra - 1):
            total = total.add(escalate_cost)
        return total
    def legal_mutate_hosts(self, player: Player, obj: GameObject) -> list[GameObject]:
        """RULE 702.140a: the creatures ``obj`` could mutate onto — "target
        **non-Human** creature you own".

        Ownership, not control (RULE 108.3): a creature you own but an
        opponent currently controls is still a legal host. Shared by
        `can_cast` (which refuses a mutate cast with no host) and
        `_cast_current_face` (which refuses an illegal one).
        """
        options = legal_targets(
            self.state, player.id, TargetSpec(kind="non_human_creature_you_own"), obj
        )
        ids = {entry["instance_id"] for entry in options}
        return [o for o in self.state.permanents() if o.instance_id in ids]
    def _bargain_pool(self, player: Player) -> list[GameObject]:
        """RULE 702.166a/b: every permanent ``player`` could sacrifice to Bargain -- "an artifact, enchantment, or token"."""
        return [obj for obj in self.state.permanents_controlled_by(player.id)
                if obj.is_token or obj.is_artifact or obj.is_enchantment]

    def _bargain_candidate(self, player: Player, chosen_id: Optional[int] = None) -> Optional[GameObject]:
        """The permanent ``player`` sacrifices to Bargain: the caster's pick ``chosen_id`` (RULE 601.2b, answered with
        ``sacrifice_choices``; BUG-110) when one is given, else (a caller with nobody to ask) an auto-pick preferring a token,
        since sacrificing a Treasure/Clue is what a real player bargains with."""
        candidates = self._bargain_pool(player)
        if chosen_id is not None:
            return next((o for o in candidates if o.instance_id == chosen_id), None)
        if not candidates:
            return None
        return next((o for o in candidates if o.is_token), candidates[0])

    def gift_opponents(self, player: Player) -> list[Player]:
        """The opponents ``player`` may choose as a gift's recipient (RULE 702.174a)."""
        return [p for p in self.state.living_players() if p.id != player.id]

    def _require_legal_gift_choice(self, player: Player, obj: GameObject, opponent_id: str) -> None:
        """RULE 702.174a: the gift cost is "you may choose an opponent" — only a spell that
        actually has Gift offers it, and the choice must be one of the caster's opponents.
        Refused rather than ignored, so an API caller can't stamp an arbitrary spell as
        gifted (the same guard `can_cast` puts on ``bargained``)."""
        if "gift" not in (obj.parametric_keywords or {}):
            raise ValueError(f"{obj.name} has no gift cost")
        if opponent_id not in {p.id for p in self.gift_opponents(player)}:
            raise ValueError(f"{opponent_id} is not an opponent of {player.id}")

    def _teamwork_candidates(self, player: Player) -> list[GameObject]:
        """Untapped creatures available for Teamwork (RULE 702.194)."""
        self.recompute_continuous_effects()
        return [obj for obj in self.state.permanents_controlled_by(player.id)
                if obj.is_creature and not obj.tapped]

    def _teamwork_selection(self, player: Player, obj: GameObject,
                            choices: Optional[list[int]] = None) -> Optional[list[GameObject]]:
        params = (getattr(obj, "parametric_keywords", None) or {}).get("teamwork") or {}
        try:
            threshold = int(params.get("n", -1))
        except (TypeError, ValueError):
            return None
        candidates = self._teamwork_candidates(player)
        by_id = {candidate.instance_id: candidate for candidate in candidates}
        if choices is None:
            picked: list[GameObject] = []
            power = 0
            for candidate in sorted(candidates, key=lambda c: c.power, reverse=True):
                picked.append(candidate)
                power += candidate.power
                if power >= threshold:
                    return picked
            return None
        picked = []
        seen: set[int] = set()
        for instance_id in choices:
            if instance_id in seen or instance_id not in by_id:
                return None
            seen.add(instance_id)
            picked.append(by_id[instance_id])
        return picked if sum(candidate.power for candidate in picked) >= threshold else None
    def _escape_cost(self, obj: GameObject) -> Optional["ActivationCost"]:
        """RULE 702.138b: ``obj``'s Escape cost — mana plus "exile N other
        cards from your graveyard" — as a parsed `ActivationCost`, or
        ``None`` if it carries no Escape keyword (or one with no parsed
        cost). Uses the full activated-ability cost grammar (`game/costs.
        parse_activation_cost`), not just `ManaCost`, since Escape's cost
        has a non-mana component the mana model alone can't hold.

        A *granted* escape (Underworld Breach's "the escape cost is equal to
        the card's mana cost plus exile three other cards from your
        graveyard") has no printed cost text to read, so its cost is
        assembled per-card from the grant's parameters plus the card's own
        mana cost — which is why the grant can't just hand back a fixed
        string like a printed keyword does.
        """
        param = (getattr(obj, "parametric_keywords", None) or {}).get("escape")
        if param and param.get("cost"):
            return parse_activation_cost(str(param["cost"]))
        grant = continuous.granted_escape_for(self.state, obj)
        if grant is None:
            return None
        cost = parse_activation_cost(obj.card.mana_cost_string or "{0}")
        cost.exile_from_graveyard = int(grant.get("exile_from_graveyard", 0) or 0)
        return cost

    def _other_cast_permission_applies(self, player, obj, face="front") -> bool:
        """Whether ``obj``, in a graveyard or exile, is castable through a permission other than its own self permission
        (flashback/escape, Muldrotha/Lurrus-style grants, Yawgmoth's Will, foretell, plot, warp, a temporary play grant).
        The player may always pick that one, and it carries none of the self permission's extra cost (RULE 601.2b)."""
        cast_face = self._face_card(obj, face)
        if obj in player.graveyard:
            return bool(
                self._graveyard_cast_keyword(obj) is not None or self._castable_from_graveyard(obj)
                or self._graveyard_cast_permission(player, obj, cast_face)
                or temporary_graveyard_pool_grant(player, self.state, obj) is not None
                or self._has_resolution_play_permission(player, obj)
                or self._has_temp_play_permission(obj, player, face=face)
                or has_targeted_graveyard_permission(player, self.state, obj)
            )
        if obj in player.exile:
            return bool(
                self._castable_from_exile(obj) or self._can_cast_foretold(player, obj)
                or self._has_plot_permission(player, obj) or self._has_warp_permission(player, obj)
                or self._has_resolution_play_permission(player, obj)
                or self._has_temp_play_permission(obj, player, face=face)
                or self._has_conditional_exile_permission(obj, player, face=face, land=False)
            )
        return False

    def _stamp_imposed_cast_cost(self, obj) -> None:
        """RULE 601.2b: set `GameObject._imposed_cast_cost` to what the "Spells cost an additional ..." statics on the
        battlefield (`continuous.imposed_additional_cast_cost`) add to casting ``obj`` right now, so every reader of
        `GameObject.additional_cast_cost` -- the offer, `can_cast`, the payment -- sees one cost."""
        if obj.zone == Zone.BATTLEFIELD:
            return
        obj.__dict__["_imposed_cast_cost"] = continuous.imposed_additional_cast_cost(self.state, obj)

    def _stamp_own_permission_cost(self, player, obj, face="front") -> None:
        """RULE 601.2b: set `GameObject.cast_permission_cost` -- the extra cost of the card's own graveyard/exile cast
        permission -- only when no other permission covers the cast. Only a card sitting in a graveyard or exile is
        (re)stamped; one on the stack keeps the stash its cast wrote."""
        if obj.zone not in (Zone.GRAVEYARD, Zone.EXILE) or getattr(self, "_stamping_permission_cost", False):
            return
        # Some permission probes call `can_cast` themselves; the guard keeps that inner call from re-stamping.
        self._stamping_permission_cost = True
        try:
            flashback_cast = obj.zone == Zone.GRAVEYARD and self._graveyard_cast_keyword(obj) == "flashback"
            other = False if flashback_cast else self._other_cast_permission_applies(player, obj, face)
        finally:
            self._stamping_permission_cost = False
        if flashback_cast:
            # RULE 702.34a / 601.2b: the part of the flashback cost that is not mana is an additional cost of this cast,
            # paid by the one additional-cost payer with the caster's own picks (BUG-105).
            obj.cast_permission_cost = self._flashback_nonmana_cost(obj)
            return
        own = None if other else self._self_cast_permission_effect(obj, player)
        obj.cast_permission_cost = own.parsed_additional_cost() if own is not None else None

    @_stamp_cast_permission_cost
    @_stamps_imposed_cast_cost
    @splice.with_splice
    @replicate_mechanic.with_replicate
    def can_cast(
        self,
        player: Player,
        obj: GameObject,
        x: int = 0,
        face: str = "front",
        mode: Optional[Any] = None,
        kicked: int = 0,
        kicker_x: int = 0,
        buyback: bool = False,
        free: bool = False,
        alt_cost: bool = False,
        mutate: bool = False,
        bargained: bool = False,
        entwine: bool = False,
        blitz: Optional[int] = None,
        evoke: bool = False,
        warp: bool = False,
        surge: bool = False,
        exile_discount: int = 0,
        sacrifice_choice: Optional[int] = None,
        graveyard_sacrifice_choice: Optional[int] = None,
        discard_choices: Optional[list[int]] = None,
        targets: Optional[list[Any]] = None,
        assume_mana_available: bool = False,
        help_pay: bool = False,
        pay_additional: bool = False,
        teamwork: bool = False,
        teamwork_choices: Optional[list[int]] = None,
        tap_choices: Optional[list[int]] = None,
        replicate: Optional[list[int]] = None,
    ) -> bool:
        """RULE 601/602.5: is this spell castable by ``player`` right now?

        ``x`` is the value that would be announced for a cost containing
        ``{X}`` (ignored otherwise) — pass 0 (the default) to check bare
        castability, or a specific value to check whether *that* X is
        affordable. ``face="back"``/``"fuse"`` check a second castable face
        (see `_face_card`) instead, without mutating ``obj`` — a preview,
        used by `legal_actions` to decide whether to offer casting it.
        ``kicked`` is how many times Kicker (RULE 702.33) would be paid — 0
        (the default), or a value validated against the object's own
        ``kicker`` parametric keyword (see `_kicker_cost`): any nonzero value
        without one is illegal, and only Multikicker permits more than 1.
        ``kicker_x`` (PAR-7) is the value announced for Kicker's *own*
        ``{X}`` when ``obj``'s Kicker cost is itself variable (Emblazoned
        Golem-shaped — a wholly separate announced value from the spell's
        own ``x`` above); ignored otherwise. See `max_affordable_kicker_x`.
        ``buyback`` is whether Buyback's own additional cost (RULE 702.27)
        would also be paid — illegal (``False``) for an object with no
        ``buyback`` parametric keyword. ``free=True`` checks the RULE
        601.2f-adjacent condition-gated free-cast alternative cost instead
        of paying the mana cost at all ("If you control a commander, you may
        cast this spell without paying its mana cost." — Deadly Rollick/
        Deflecting Swat/Fierce Guardianship-shaped): legal only when ``obj``
        carries a `free_cast_condition` (`game/binding/core.py`) whose
        condition currently holds (`condition_query.
        free_cast_condition_holds`); illegal for an object with no such
        condition at all. ``alt_cost=True`` (RULE 118.9, MEC-15 — "You may
        pay `<cost>` rather than pay this spell's mana cost." — Force of
        Will/Negation/Vigor/Daze-shaped) checks a *different* alternative
        cost instead: legal only when ``obj`` carries a `GameObject.
        alt_cast_cost` (bound from `AbilitySpec.alt_cost`) whose own
        optional gate (``alt_cast_condition``, if any) currently holds and
        whose payment (life/return-to-hand/exile-a-hand-card-of-a-color) is
        actually payable right now (`_can_pay_alt_cast_cost`) — mutually
        exclusive with ``free`` in practice (no real card prints both).
        ``sacrifice_choice``/``discard_choices`` are the
        caster's own pick for an "as an additional cost, sacrifice/discard
        …" clause (RULE 601.2b) — the same RULE 602.1 cost-choice shape
        `can_activate`'s ``sacrifice_choice``/``tap_choices`` are; ``None``
        falls back to an auto-pick, for non-interactive callers and for
        every other caller of `can_cast` that isn't checking one specific
        choice (`legal_actions`, the mid-cast face-swap validation above).
        ``targets``, when given, is consulted only by a `conditional_flash`
        condition that depends on the actual chosen target (``"targets_a_
        commander"``, MEC-7) — every offer-time caller omits it (``None``),
        which answers that condition optimistically; `_cast_current_face`
        passes the real chosen targets for the final, enforced check.
        ``assume_mana_available`` (default ``False``) skips only the mana-
        pool payability check above, leaving every other legality
        requirement (timing, targets, additional costs, …) enforced as
        normal — a read-only probe `_cast_current_face` uses to decide
        whether an otherwise-legal cast is *just* short on mana, in which
        case it's worth trying to auto-tap for the rest (`game/mana_
        potential.py`) before failing for real.

        ``mode`` (MEC-31), when it's a chosen combination of modal indices,
        is consulted only for its cost side here — RULE 702.172a Spree/RULE
        702.120 Escalate's own per-combination surcharge
        (`_modal_extra_cost`), folded into the mana-pool check below via
        `effective_cast_cost`. Every other modal shape (a bare int, or
        ``"both"``) prices identically regardless of ``mode``, so passing it
        is harmless there too.
        """
        if alt_cost and 'emerge' in (getattr(obj, 'parametric_keywords', None) or {}):
            if free or evoke or surge or mutate or blitz is not None or face != 'front':
                return False
        if alt_cost and obj.miracle and not (obj.miracle_armed and self._has_resolution_play_permission(player, obj)):
            return False
        # A commander may be cast from the command zone as well as the
        # hand (RULE 903.6, 903.8) — commander tax (RULE 903.8, +{2} per
        # previous cast from there) isn't modeled yet. An Adventure creature
        # or a prepared copy sitting in exile may also be castable — see
        # `_castable_from_exile`. A graveyard card with Flashback/Escape may
        # be castable from there too — see `_castable_from_graveyard` — as
        # may one some other permanent grants standing permission for
        # (Lurrus of the Dream-Den-shaped) — see `_graveyard_cast_permission`.
        # The top of the library may be castable too (Oracle of Mul Daya/
        # Glarb, Calamity's Augur-shaped) — see `_castable_from_library`;
        # only the top card itself ever qualifies, never anything deeper.
        # RULE 702.61b (Legolas's Quick Reflexes, MEC-43): a split second
        # spell on the stack blocks casting anything else at all (mana
        # abilities never reach `can_cast` — see `continuous.split_second_
        # active`'s own docstring for why that needs no exemption here).
        if self.state.resolution_play_choice is not None and not self._has_resolution_play_permission(player, obj):
            return False  # RULE 608.2g: only the cards this resolving effect offered may be cast.
        if continuous.split_second_active(self.state):
            return False
        if player.id in self.state.no_more_spells_this_turn or player.id in self.state.epic_cast_prohibitions:
            return False  # Conduit of Worlds: "you can't cast additional spells this turn"
        x_cap_selector = getattr(obj, "x_cap_selector", None)
        if x_cap_selector is not None and x > continuous.count_selector(self.state, player.id, x_cap_selector, obj):
            # RULE 107.3: "X can't be greater than the number of snow lands you control" (Winter's Chill) bounds the
            # value the caster may announce, read when the spell is cast (RULE 601.2b).
            return False
        taps = self._escalate_tap_count(obj, mode)
        if taps and len(self._escalate_tap_candidates(player)) < taps:
            return False  # Collective Effort: not enough untapped creatures to pay the Escalate cost
        if help_pay and self._help_pay_keyword(obj) is None:
            # RULE 702.51/702.66/702.126 (PAR-23): the "cast using Convoke/
            # Delve/Improvise" offer is illegal for a spell that has none of
            # them — same guard shape as `evoke`/`buyback` without the keyword.
            return False
        if teamwork:
            params = (getattr(obj, "parametric_keywords", None) or {}).get("teamwork")
            if not params or self._teamwork_selection(player, obj, teamwork_choices) is None:
                return False
        if blitz is not None:
            options = blitz_mechanic.costs_for(self.state, player, obj)
            if isinstance(blitz, bool) or not isinstance(blitz, int) or not 0 <= blitz < len(options):
                return False
            if not options[blitz].available(obj.card, x):
                return False
            if free or alt_cost or evoke or surge or mutate or face != "front":
                return False  # RULE 118.9a: only one alternative cost.
            if not self._can_pay_additional_cast_cost(
                player, obj, options[blitz].payment, x, sacrifice_choice, discard_choices, True,
            ):
                return False
        if warp and (obj not in player.hand or self._warp_cost(obj) is None
                     or free or alt_cost or evoke or surge or mutate or blitz is not None
                     or face != "front"):
            return False  # RULE 702.185a / 118.9a: from hand, one alternative cost.
        if (warp and x and self.rules.mana_cost_of(obj.card).has_variable
                and not self._warp_cost(obj).has_variable):
            return False  # RULE 107.3b: an alternative cost without X fixes X at zero.
        if face == more_than_meets_the_eye.CONVERTED_FACE and (
            more_than_meets_the_eye.cost_of(obj) is None
            # RULE 702.162a + 118.9a: an alternative cost, so no other one may be paid for the same spell.
            or free or alt_cost or evoke or surge or mutate or warp or blitz is not None
            or self._has_resolution_play_permission(player, obj) or self.state.has_free_cast_permission(obj)
            # RULE 702.162a "functions in any zone from which the spell may be cast": only the hand and the
            # command zone are offered, since every other zone's cast permission may carry its own alternative cost.
            or not (obj in player.hand or obj in player.command)
        ):
            return False
        disturbing = face == "disturb"
        if disturbing and (
            obj not in player.graveyard or self._disturb_cost(obj) is None or
            free or alt_cost or evoke or surge or mutate or warp or blitz is not None or
            self._has_resolution_play_permission(player, obj) or self.state.has_free_cast_permission(obj)
        ):
            return False  # RULE 702.146a / 118.9a: from the graveyard with one alternative cost.
        if face in ("overload", "cleave") and (
            free or alt_cost or evoke or surge or mutate or warp or blitz is not None
            or self._has_resolution_play_permission(player, obj) or self.state.has_free_cast_permission(obj)
        ):
            return False  # RULE 118.9a: Overload and cleave are alternative costs.
        cast_face = self._face_card(obj, face)
        aftermath = cast_face is not None and cast_face.has_aftermath
        # RULE 702.127a: the back half supplies its own permission and is forbidden elsewhere.
        if aftermath and obj.zone != Zone.GRAVEYARD:
            return False
        from ..sideboard import can_cast_from_sideboard
        in_castable_zone = (
            can_cast_from_sideboard(self.state, player, obj, self._face_card(obj, face)) or
            obj in player.hand
            or (aftermath and obj in player.graveyard) or disturbing
            or (obj in player.graveyard and blitz is not None and blitz_mechanic.graveyard_permission(obj))
            or self._has_resolution_play_permission(player, obj)
            or temporary_graveyard_pool_grant(player, self.state, obj) is not None
            or obj in player.command
            or self._has_warp_permission(player, obj)
            or self._has_plot_permission(player, obj)
            or (obj in player.exile and self._castable_from_exile(obj))
            or (obj.zone in (Zone.EXILE, Zone.GRAVEYARD, Zone.LIBRARY)
                and self._has_temp_play_permission(obj, player, face=face))
            or (obj.zone == Zone.EXILE and self._has_conditional_exile_permission(obj, player, face=face, land=False))
            or self._can_cast_foretold(player, obj)
            or (obj in player.graveyard and blitz is None and self._castable_from_graveyard(obj))
            or (obj in player.graveyard and self._graveyard_cast_permission(player, obj, self._face_card(obj, face)))
            or (
                # "…you may cast a spell from among those cards" (Locke) — cards milled into *any* graveyard.
                obj.zone == Zone.GRAVEYARD
                and has_targeted_graveyard_permission(player, self.state, obj)
            )
            or (
                # Hildibrand Manderville: a temporary permission to cast the Adventure half from the graveyard.
                obj in player.graveyard
                and obj.instance_id in self.state.temp_play_adventure_only
                and self._has_temp_play_permission(obj, player)
            )
            or (
                obj in player.graveyard
                and self._self_graveyard_or_exile_cast_permission(obj, player)
            )
            or (
                obj in player.exile
                and self._self_graveyard_or_exile_cast_permission(obj, player)
            )
            or (
                bool(player.library)
                and obj is player.library[-1]
                and self._castable_from_library(player, obj)
            )
        )
        if not in_castable_zone:
            return False
        if self._self_permission_forbids_zone(obj):
            return False
        if (
            obj in player.graveyard
            and obj.instance_id in self.state.temp_play_adventure_only
            and not (face == "back" and obj.card.is_adventure)
            # `cast_spell(face="back")` has already switched ``obj.card`` to the Adventure half by the time it asks again.
            and "adventure" not in obj.card.type_line.lower().partition("—")[2]
            and not (self._castable_from_graveyard(obj)
                     or self._graveyard_cast_permission(player, obj, self._face_card(obj, face)))
        ):
            return False  # the permission only covers casting it "as an Adventure"
        # RULE 601.3a: "Players can't cast spells from graveyards or
        # libraries." (Grafdigger's Cage/Weathered Runestone) — checked
        # once here rather than duplicated into every graveyard/library
        # permission source above (Flashback/Escape, a Lurrus-shaped grant,
        # the top-of-library permission); hand/command/exile castability is
        # unaffected.
        if obj.zone in (Zone.GRAVEYARD, Zone.LIBRARY) and continuous.graveyard_library_cast_prohibited(
            self.state, zone=obj.zone.value
        ):
            return False
        card = cast_face
        if card is None or card.is_land:
            return False
        resolution = self.state.resolution_play_choice
        allowed_types = resolution.get("allowed_spell_types") if resolution else None
        if (resolution and resolution.get("noncreature_only")
                and self._has_resolution_play_permission(player, obj) and card.is_creature):
            return False
        if allowed_types and self._has_resolution_play_permission(player, obj) and not any(
                word.lower() in card.type_line.lower().split("—")[0].split() for word in allowed_types):
            return False
        # RULE 601.3a: "Each player can't cast more than N [<class>] spells each turn." (Rule of Law, Deafening Silence)
        if continuous.cast_limit_reached(self.state, player, obj, card):
            return False
        # RULE 601.3a: a *conditional* prohibition on this specific spell,
        # rather than a flat per-turn count — a standing static (Lavinia,
        # Azorius Renegade's "each opponent can't cast noncreature spells
        # with mana value greater than the number of lands that player
        # controls") or a duration-bounded player effect with no permanent
        # left behind it at all (Hope of Ghirapur, which sacrificed itself).
        if continuous.cast_prohibited(self.state, player, card, zone=obj.zone):
            return False
        if any(
            getattr(e, "player_cast_restriction", False) and e.restricts(card)
            for e in player.player_effects
        ):
            return False
        cast_condition = getattr(obj, "cast_condition", None)
        # RULE 205.4e applies to every legendary instant and sorcery, including cards
        # whose catalogue entry does not repeat the reminder-text gate.
        if (card.is_sorcery or card.is_instant) and "legendary" in (card.type_line or "").lower().split():
            if not any(
                permanent.controller_id == player.id and permanent.is_legendary
                and (permanent.is_creature or permanent.is_planeswalker)
                for permanent in self.state.battlefield
            ):
                return False
        if cast_condition is not None and not condition_query.free_cast_condition_holds(
            cast_condition, obj, self.state
        ):
            return False
        restriction = getattr(obj, "cast_timing_restriction", None)
        if restriction is not None:
            from ..cast_timing import combat_cast_window_allows
            if not combat_cast_window_allows(self, player, restriction):
                return False
            if restriction.get("phase") and self.state.current_phase != restriction["phase"]:
                return False
            if restriction.get("step") and self.state.current_step != restriction["step"]:
                return False
            if restriction.get("opponents_turn") and self.state.active_player is player:
                return False
            if restriction.get("controller_attacked") and not any(
                self._defending_player(attacker.combat_defender) is player
                for attacker in self.state.battlefield
                if getattr(attacker, "attacking", False)
            ):
                return False
        # Timing (RULE 601.3a): sorcery-speed spells need an empty stack,
        # the player's own main phase, and their priority. RULE 702.8b:
        # Flash lets an otherwise-sorcery-speed card (Embercleave, The
        # Wandering Emperor) be cast any time its controller could cast an
        # instant instead — checked off the *object* (`combat.has`, the same
        # printed+intrinsic+granted keyword union combat reads elsewhere),
        # not just the card, so a temporary flash grant works too. A
        # `conditional_flash` (RULE 702.8b's "as though it had flash if
        # <condition>") grants the same permission only while its condition
        # holds, checked live (`condition_query`).
        conditional_flash = getattr(obj, "conditional_flash", None)
        has_conditional_flash = (
            conditional_flash is not None
            and condition_query.conditional_flash_holds(
                conditional_flash, obj, self.state, targets=targets, announced_x=x,
                announced_teamwork=teamwork, announced_additional=pay_additional,
            )
        )
        normal_sorcery_window = (
            player is self.state.active_player and self._in_main_phase() and not self.state.stack
        )
        flash_extra_cost = getattr(obj, "flash_extra_cost", None)
        has_paid_conditional_flash = bool(flash_extra_cost) and not normal_sorcery_window
        # "You may cast spells this turn as though they had flash." (Borne
        # Upon a Wind-shaped) — a temporary, player-scoped blanket flash
        # grant (`GameState.temp_flash_until_turn`, `GrantFlashUntilEndOf
        # TurnEffect`), independent of any keyword/condition on the object
        # itself.
        has_temp_flash = self.state.temp_flash_until_turn.get(player.id) == self.state.internal_turn.number
        has_temp_flash |= any(
            continuous.next_spell_flash_grant_matches(self.state, g, player.id, obj)
            for g in self.state.next_spell_flash_grants
            if not g.get("help_pay_keyword") and not g.get("no_flash")  # a help-pay grant (Archway of Innovation) or a riders-only record (Summon: Fenrir) is not a flash permission
        )
        # PAR-124: "You may cast sorcery spells this turn as though they
        # had flash." (Complete the Circuit) — the type-scoped sibling of
        # the blanket grant just above (`GameState.temp_flash_until_turn_
        # types`), checked against the object's own printed type words.
        type_scoped_flash = self.state.temp_flash_until_turn_types.get(player.id)
        if type_scoped_flash is not None:
            grant_turn, grant_types = type_scoped_flash
            if grant_turn == self.state.internal_turn.number and any(
                t in (getattr(obj, "type_words", None) or set()) for t in grant_types
            ):
                has_temp_flash = True
        # Elsha of the Infinite-shaped: "you may cast [noncreature spells
        # cast this way] as though [they] had flash" — a standing grant
        # tied to the *permission*, not the object's own printed/granted
        # keywords, so it's consulted live off `game/top_library.py` like
        # every other part of this permission family.
        has_top_library_flash = (
            bool(player.library)
            and obj is player.library[-1]
            and may_cast_flash_from_top_of_library(player, self.state, card)
        )
        # Aluren-shaped: "…and as though they had flash." is bundled into
        # the *same* standing permission as the free cost right below, not
        # a blanket flash grant on the card itself — it only exempts the
        # `free=True` cast this permission itself authorizes; paying the
        # real mana cost at sorcery speed is still an ordinary cast,
        # unaffected (see `continuous.standing_free_cast_grants_flash`'s
        # own docstring for why this is gated on ``free`` rather than
        # joining `has_standing_flash_permission` unconditionally above).
        has_aluren_free_cast_flash = free and continuous.standing_free_cast_grants_flash(
            self.state, player, card, obj
        )
        # Etali, Primal Storm/Primal Conqueror (RULE 601.3b analogue):
        # "timing permissions based on a card's type are ignored" for a
        # card exiled by one of these — `grant_free_cast_window_from_exile
        # (ignore_timing=True)`'s own marker, not a real Flash grant, so it
        # doesn't leak into anything that reads the object's own keywords.
        has_free_cast_timing_override = obj.instance_id in self.state.free_cast_ignore_timing_instance_ids
        # RULE 702.8: "...without paying its mana cost and as though it had flash" (Qasali Ambusher) -- the flash is
        # part of that one free-cast permission, so it only exempts the free cast whose condition currently holds.
        free_condition = getattr(obj, "free_cast_condition", None) or {}
        bundled_flash = (free_condition.get("creature_attacking_you_and_control_land_types") or {}).get("grants_flash")
        has_free_condition_flash = bool(free and bundled_flash and condition_query.free_cast_condition_holds(
            free_condition, obj, self.state))
        sorcery_speed = not (
            card.is_instant or combat.has(obj, "flash") or has_conditional_flash or has_paid_conditional_flash or has_temp_flash
            or has_top_library_flash
            or continuous.has_standing_flash_permission(self.state, player, card, obj, as_bestow=face == "bestow")
            or has_aluren_free_cast_flash
            or has_free_condition_flash
            or has_free_cast_timing_override
            or (alt_cost and ({"offering", "sneak"} & obj.parametric_keywords.keys()))
        )
        if self._has_plot_permission(player, obj):
            sorcery_speed = True  # RULE 702.170d: a plotted card is cast "any time you could cast a sorcery".
        if continuous.forced_sorcery_speed_only(self.state, player):
            # Teferi, Time Raveler (MEC-42): "each opponent can cast spells
            # only any time they could cast a sorcery" — overrides every
            # Flash/instant-speed exemption just computed above, for a
            # restricted player.
            sorcery_speed = True
        if face in (more_than_meets_the_eye.CONVERTED_FACE, "disturb") and not card.is_instant:
            # RULE 601.3: timing follows the spell's own characteristics, which are the back face's (RULE 712.6b);
            # the front face's Flash does not carry over.
            sorcery_speed = True
        if face == "face_down":
            # RULE 708.4: an object cast face down is turned face down
            # *before* it goes on the stack, so "effects that care about the
            # characteristics of a spell will see only the face-down spell's
            # characteristics" — a 2/2 creature with no text. The face-up
            # card's own Flash (which `combat.has` reads off the still-face-up
            # object above) therefore doesn't apply to this cast.
            sorcery_speed = True
            if player is not self.state.active_player:
                return False
            if not self._in_main_phase() or self.state.stack:
                return False
        if sorcery_speed:
            if player is not self.state.active_player:
                return False
            if not self._in_main_phase() or self.state.stack:
                return False
        if kicked:
            kicker_cost = self._kicker_cost(obj)
            if kicker_cost is None:
                return False
            # RULE 702.33b/d (ENG-62): two printed kicker costs are each payable once, in any
            # combination; an announcement that repeats or invents a cost is illegal.
            if kicker_costs.paid_indices(obj, kicked) is None:
                return False
            if (kicker_costs.kicked_count(kicked) > 1 and not self._repeatable_extra_mana_cost(obj)
                    and not kicker_costs.is_multi_cost(obj)):
                return False
            count = kicker_costs.kicked_count(kicked)
            # RULE 107.1b / 702.33a: "Kicker {X}. X can't be 0." (Thieving Skydiver) -- a kicked announcement with a smaller X is illegal.
            if kicker_x < int((obj.parametric_keywords.get("kicker") or {}).get("min_x") or 0):
                return False
            squad = obj.parametric_keywords.get("squad", {})
            if squad.get("discard") and self._resolve_discard_cost(
                player, count * squad["discard"], discard_choices, exclude=obj,
            ) is None:
                return False
            if squad.get("exile") and self._resolve_graveyard_cast_exile(
                player, obj, count * squad["exile"], None,
            ) is None:
                return False
        if buyback and self._buyback_cost(obj) is None:
            return False
        if face == "bestow" and self._bestow_cost(obj) is None:
            # RULE 702.103: only a card that actually carries Bestow can be
            # cast this way — fails closed, like evoke/buyback above.
            return False
        if mutate:
            if self._mutate_cost(obj) is None:
                return False
            # RULE 702.140a: mutate targets "**non-Human** creature you
            # own" — with no legal host the spell simply can't be cast this
            # way (RULE 601.2c), only for its printed cost.
            if not self.legal_mutate_hosts(player, obj):
                return False
        if entwine and self._entwine_cost(obj) is None:
            # RULE 702.42a: Entwine is only payable on a spell that has one.
            return False
        if surge and (self._surge_cost(obj) is None or not self._surge_enabled(player)):
            # RULE 702.117a: Surge needs a printed Surge cost and an earlier
            # spell this turn — fails closed, like evoke below.
            return False
        if evoke and not self._has_evoke(obj):
            # RULE 702.74b: Evoke is only payable on a spell that carries
            # (or was granted, Ashling the Limitless-shaped) one.
            return False
        if evoke:
            evoke_exile_color = self._evoke_exile_hand_color(obj)
            if evoke_exile_color and self._exile_hand_card_candidate(
                player, evoke_exile_color, exclude=obj
            ) is None:
                return False
        if exile_discount:
            # March of Swirling Mist (MEC-42): only legal on a spell that
            # actually prints this additional cost, and only up to the
            # number of *other* matching-color cards actually in hand.
            spec = continuous.exile_discount_spec_for(obj)
            if spec is None:
                return False
            color = str(spec.get("color", "U"))
            eligible_in_hand = sum(
                1 for c in player.hand
                if c is not obj and color in (getattr(c, "colors", None) or set())
            )
            if exile_discount > eligible_in_hand:
                return False
        if bargained:
            # RULE 702.166: the flag is a cost choice only for a spell that
            # actually has Bargain.  Besides enforcing the rules, this keeps
            # an arbitrary API caller from sacrificing a permanent to mark an
            # unrelated spell as bargained.
            if "bargain" not in getattr(obj, "intrinsic_keywords", set()):
                return False
            if not self._bargain_candidate(player):
                # Bargain is optional, but choosing it requires something to
                # sacrifice.
                return False
        if blitz is None and obj in player.graveyard and self._graveyard_cast_keyword(obj) == "escape":
            # RULE 702.138b: "exile N *other* cards from your graveyard" —
            # ``obj`` itself doesn't count toward that N.
            escape_cost = self._escape_cost(obj)
            if escape_cost is None:
                return False
            if len(player.graveyard) - 1 < escape_cost.exile_from_graveyard:
                return False
        if blitz is None and obj in player.graveyard and self._graveyard_cast_keyword(obj) == "beam_me_up":
            # RULE 702.196a: the cost includes returning a creature you control to its owner's hand; with none that
            # can be returned (RULE 702.196b) the cost can't be paid, so the spell can't be cast this way.
            if not self.beam_me_up_return_pool(player, obj):
                return False
        if obj in player.graveyard and self._graveyard_cast_keyword(obj) == "jump_start" and not player.hand:
            return False
        if obj in player.graveyard and self._graveyard_cast_keyword(obj) == "retrace":
            # RULE 702.81a: "…by discarding a land card in addition to paying
            # its other costs." — unpayable with no land card in hand.
            if not any(getattr(c, "is_land", False) for c in player.hand):
                return False
        if (replicate_mechanic.has_added_cost(obj) and not assume_mana_available
                and (free or self.state.has_free_cast_permission(obj)
                     or self._cast_pays_life(player, obj, card))):
            splice_total = self.effective_cast_cost(player, obj, x, targets=targets)
            if not player.mana_pool.can_pay(splice_total, **splice.payment_options(self.state, player, obj, splice_total)):
                return False
        if free:
            # Two independent sources of a "you may cast this without
            # paying its mana cost" permission: a per-object condition
            # bound at bind-on-load (RULE 601.2f, `GameObject.free_cast_
            # condition` — Deadly Rollick-shaped, "if you control a
            # commander, …"), or a standing board-wide permission that
            # covers *any* qualifying card, not just this one specifically
            # bound (Aluren, `continuous.has_standing_free_cast_
            # permission`) — legal if either currently holds.
            free_cast_condition = getattr(obj, "free_cast_condition", None)
            condition_ok = (
                free_cast_condition is not None
                and condition_query.free_cast_condition_holds(free_cast_condition, obj, self.state)
            )
            if (not self.state.has_free_cast_permission(obj) and not condition_ok
                    and not continuous.has_standing_free_cast_permission(
                self.state, player, card, obj
            )):
                return False
            owed = self._free_cast_cost(player, obj, kicked=kicked, kicker_x=kicker_x, buyback=buyback,
                                        x=x, pay_additional=pay_additional)
            if owed is not None and not player.mana_pool.can_pay(owed, life_available=player.life):
                return False  # RULE 118.9d: cost increases are still owed on a free cast
        elif alt_cost:
            params = obj.parametric_keywords
            if "awaken" in params and not any(land.is_land for land in self.state.permanents_controlled_by(player.id)):
                return False
            sacrifice_payment = None
            if "emerge" in params:
                sacrifice_payment = self._emerge_payment(player, obj, sacrifice_choice)
            elif "offering" in params:
                sacrifice_payment = self._offering_payment(player, obj, sacrifice_choice)
            if ("emerge" in params or "offering" in params) and sacrifice_payment is None:
                return False
            alt_cast_cost = getattr(obj, "alt_cast_cost", None) or continuous.granted_alt_cast_cost_for(
                self.state, player, card, obj
            )
            if sacrifice_payment is not None:
                alt_cast_cost = sacrifice_payment[0]
            if alt_cast_cost is None:
                return False
            alt_cast_condition = getattr(obj, "alt_cast_condition", None)
            if alt_cast_condition and not condition_query.free_cast_condition_holds(
                alt_cast_condition, obj, self.state
            ):
                return False
            if getattr(alt_cast_cost, "granted", False) and self._printed_alternative_cast_applies(player, obj, card):
                return False  # RULE 118.9a: flashback / escape / foretell / plot is itself the spell's one alternative cost
            if (x and not alt_cast_cost.mana.has_variable and self.rules.mana_cost_of(card).has_variable
                    and getattr(alt_cast_cost, "granted", False)):
                return False  # RULE 107.3b: an alternative cost without X fixes the spell's X at zero (Jodah ruling)
            if not self._can_pay_alt_cast_cost(player, obj, alt_cast_cost, self._alt_cast_additions(
                    player, obj, kicked=kicked, kicker_x=kicker_x, buyback=buyback, x=x, pay_additional=pay_additional)):
                return False
        elif (self.state.has_free_cast_permission(obj)
              and not self._has_resolution_play_permission(player, obj)):
            # RULE 702.88b Rebound's own free-cast window
            # (`RulesEngine.grant_free_cast_window_from_exile`) — already
            # armed for this specific instance, no mana check needed.
            pass
        elif self._cast_pays_life(player, obj, card):
            # Bolas's Citadel-shaped: casting this way pays life equal to
            # the spell's mana value instead of its mana cost — mandatory,
            # not optional, so no mana-pool check applies at all here.
            if player.life < card.converted_mana_cost:
                return False
            if x and self.rules.mana_cost_of(card).has_variable:
                return False  # RULE 107.3b: an alternative cost without X fixes the spell's X at zero
        elif not assume_mana_available:
            cost = self.effective_cast_cost(
                player, obj, x, face=face, mode=mode, kicked=kicked, kicker_x=kicker_x, buyback=buyback,
                mutate=mutate, entwine=entwine, blitz=blitz, evoke=evoke, warp=warp, surge=surge, exile_discount=exile_discount, targets=targets,
                help_pay=help_pay, pay_additional=pay_additional,
                tap_choices=tap_choices, bargained=bargained,
            )
            allows_restriction = restriction_predicate_for_cast(obj, has_x=cost.has_variable)
            wildcard = (
                self.state.mana_wildcard_permission.get(obj.instance_id)
                or linked_exile.mana_wildcard(self.state, player, obj)
                or continuous.standing_mana_wildcard(self.state, player, obj)
            )
            require_source_kind = getattr(obj, "mana_source_kind_restriction", None)
            # MEC-43: K'rrik, Son of Yawgmoth's standing "pay 2 life instead
            # of a {B} pip" permission (`continuous.life_for_mana_pip_color`).
            extra_life_color = continuous.life_for_mana_pip_color(self.state, player)
            if not player.mana_pool.can_pay(
                cost, life_available=player.life - getattr(obj, "_cast_pip_life_cost", 0),
                allows_restriction=allows_restriction, wildcard=wildcard,
                require_source_kind=require_source_kind, extra_life_color=extra_life_color,
            ):
                return False
            if kicked and kicker_x > 0 and self._kicker_x_distinct_colors(obj):
                # PAR-7: Kicker's own distinct-color-capped {X} is excluded
                # from ``cost`` above (see `effective_cast_cost`) and paid
                # separately, so it must also be checked separately — against
                # whatever the pool has *left* once the rest of the cost is
                # paid, not the pool as a whole (the same mana can't cover
                # both). A clone keeps this a pure read.
                remaining = player.mana_pool.clone()
                remaining.pay(
                    cost, life_available=player.life, allows_restriction=allows_restriction, wildcard=wildcard,
                    extra_life_color=extra_life_color,
                )
                if not remaining.can_pay_distinct_colors(kicker_x):
                    return False
        if (obj in player.graveyard and self._graveyard_cast_keyword(obj) == "harmonize" and tap_choices
                and harmonize.selection(self, player, tap_choices) is None):
            return False
        # RULE 601.2b: an "as an additional cost to cast this spell, …"
        # clause is a separate legality gate from the mana cost above — a
        # sacrifice/discard/life payment that isn't payable makes the spell
        # uncastable even with the mana in hand.
        additional_cost = getattr(obj, "additional_cast_cost", None)
        if face == "face_down":
            # RULE 708.4 again: no text means no "as an additional cost to
            # cast this spell, …" clause either — the {3} is the whole price.
            additional_cost = None
        grant = self._standing_graveyard_grant(player, obj)
        if grant is not None and grant.sacrifice_type:
            if self._graveyard_sacrifice_payment(player, obj, grant, graveyard_sacrifice_choice,
                                                   sacrifice_choice, pay_additional) is None:
                return False
        required, victim = self._top_library_sacrifice_victim(player, obj, card, graveyard_sacrifice_choice)
        if required and victim is None:
            return False  # Into the Pit: nothing to sacrifice for the top-of-library cast (RULE 601.2b)
        if required and self._permission_sacrifice_payment(
            player, obj, top_library_sacrifice_type(player, self.state, card),
            graveyard_sacrifice_choice, sacrifice_choice, pay_additional, x=x,
        ) is None:
            return False
        if grant is not None and grant.exile_graveyard_cards and (
            len([o for o in player.graveyard if o is not obj]) < grant.exile_graveyard_cards
        ):
            return False  # Kotis: not enough *other* cards in the graveyard to exile as the cost
        if not self._can_pay_cast_life_tax(player, obj, targets):
            return False
        combined_additional = self._additional_cost_with_escalate(
            obj, mode, x, additional_cost, pay_additional, kicked=kicked, buyback=buyback, entwine=entwine)
        keyword_costs_paid = bool(self._keyword_additional_costs(obj, kicked, buyback, entwine))
        extra_discards = self._escalate_discard_count(obj, mode)
        if (extra_discards and combined_additional is not None and combined_additional.discard == DISCARD_HAND
                and self._resolve_discard_cost(player, extra_discards, discard_choices, exclude=obj) is None):
            return False
        return self._can_pay_additional_cast_cost(
            player, obj, combined_additional, x,
            sacrifice_choice=sacrifice_choice, discard_choices=discard_choices,
            pay_additional=pay_additional or bool(self._escalate_discard_count(obj, mode)) or keyword_costs_paid,
            tap_choices=tap_choices,
        )
    def _resolve_graveyard_cast_exile(self, player, spell, count, chosen_ids, filter_word=None, exclude=()):
        """RULE 601.2h: distinct other graveyard cards paying a cast permission, an additional cast cost or Escape.

        ``filter_word`` narrows the pool the way "exile N creature cards" does (`_graveyard_exile_cost_candidates`);
        ``exclude`` holds cards an earlier exile cost of the same cast already claimed (a card is exiled once).
        """
        pool = [obj for obj in self._graveyard_exile_cost_candidates(player, len(player.graveyard), filter_word)
                if obj is not spell and obj not in exclude]
        if chosen_ids is None:
            return pool[:count] if len(pool) >= count else None
        if len(chosen_ids) != count or len(set(chosen_ids)) != count:
            return None
        by_id = {obj.instance_id: obj for obj in pool}
        if any(instance_id not in by_id for instance_id in chosen_ids):
            return None
        return [by_id[instance_id] for instance_id in chosen_ids]

    def _cast_exile_cost_sources(self, player, obj, additional, paying, pay_additional, blitz=None, x=None, alt_cost=False):
        """The graveyard-exile costs of this cast as ``[(kind, count, filter_word)]`` (RULE 601.2h): a standing
        permission's ("grant"), Escape's (RULE 702.138b, "escape") and the spell's own additional cost
        ("additional"; an "exile X" count stays on the non-interactive fallback). One ``graveyard_exile_choices``
        list answers the first entry; any later one auto-picks."""
        sources = []
        grant = self._standing_graveyard_grant(player, obj)
        if grant is not None and grant.exile_graveyard_cards:
            sources.append(("grant", grant.exile_graveyard_cards, None))
        if blitz is None and obj in player.graveyard and self._graveyard_cast_keyword(obj) == "escape":
            escape_cost = self._escape_cost(obj)
            if escape_cost is not None and escape_cost.exile_from_graveyard:
                sources.append(("escape", escape_cost.exile_from_graveyard, None))
        if paying:
            effective = additional.either_alt if pay_additional and additional.either_alt is not None else additional
            count = effective.exile_from_graveyard
            if count == EXILE_FROM_GRAVEYARD_X and x is not None:
                count = x  # RULE 107.3: "Exile X blue cards" -- X is announced with the cast (MEC-187)
            if count and count != EXILE_FROM_GRAVEYARD_X:
                sources.append(("additional", count, effective.exile_from_graveyard_filter))
            if effective.forage:
                # BUG-108 / RULE 701.61a, 601.2b: three graveyard cards, or one Food instead (its id leads the answer).
                sources.append((FORAGE_EXILE_SOURCE, FORAGE_GRAVEYARD_CARDS, None))
            if effective.collect_evidence > 0:
                # BUG-108 / RULE 701.59a, 601.2b: "collect evidence N" -- the count is the total mana value to reach.
                sources.append((EVIDENCE_EXILE_SOURCE, effective.collect_evidence, None))
        alternative = alt_payment.announced_alt_cost(self, player, obj, {"alt_cost": alt_cost})
        if alternative is not None and alternative.collect_evidence > 0:
            # RULE 118.9 / 701.59a: "collect evidence N rather than pay the mana cost" (Conspiracy Unraveler's grant).
            sources.append((ALT_EVIDENCE_EXILE_SOURCE, alternative.collect_evidence, None))
        return sources

    def _standing_graveyard_grant(self, player, obj):
        from ..graveyard_cast import has_temporary_graveyard_play_permission
        if obj.zone is None:
            from ..sideboard import has_permission, outside_play_grant_for
            return None if has_permission(self.state, player) else outside_play_grant_for(self.state, player, obj)

        pool_grant = temporary_graveyard_pool_grant(player, self.state, obj)
        if pool_grant is not None and not self._has_resolution_play_permission(player, obj):
            return pool_grant
        if (obj not in player.graveyard or self._has_resolution_play_permission(player, obj)
                or self._graveyard_cast_keyword(obj) is not None
                or has_temporary_graveyard_play_permission(player, self.state)
                or has_targeted_graveyard_permission(player, self.state, obj)
                or (self._self_graveyard_or_exile_cast_permission(obj, player)
                    and not self._other_cast_permission_applies(player, obj))):
            return None
        return graveyard_cast_grant_for(player, self.state, obj.characteristic_card())

    def _graveyard_sacrifice_payment(self, player, obj, grant, chosen_id, printed_choice, pay_additional):
        return self._permission_sacrifice_payment(
            player, obj, grant.sacrifice_type, chosen_id, printed_choice, pay_additional,
        )

    def _permission_sacrifice_payment(self, player, obj, sacrifice_type, chosen_id, printed_choice,
                                      pay_additional, x=0, sacrifice_choices=None):
        """Find two distinct sacrifices when the spell has its own cost too.

        Explicit choices stay fixed; unspecified choices may use any payable
        pair. The returned pair is also used by the real payment path.
        """
        cost = getattr(obj, "additional_cast_cost", None)
        if cost is not None and pay_additional and cost.either_alt is not None:
            cost = cost.either_alt
        if sacrifice_type != "land" and continuous.cost_restricted(
            self.state, "sacrifice_nonland_permanent"
        ):
            return None
        candidates = [
            o for o in self.state.permanents_controlled_by(player.id)
            if self._matches_sacrifice_type(o, sacrifice_type, state=self.state)
            and not o.cant_be_sacrificed_this_turn
            and (chosen_id is None or o.instance_id == chosen_id)
        ]
        printed_required = (cost is not None and cost.sacrifice
                            and (not getattr(obj, "additional_cast_cost_optional", False) or pay_additional))
        if cost is not None and cost.sacrifice_count and (
            not getattr(obj, "additional_cast_cost_optional", False) or pay_additional
        ):
            for candidate in candidates:
                picks = self._cast_sacrifice_selection(player, obj, cost, x, sacrifice_choices)
                if picks is None:
                    continue
                if candidate in picks:
                    if sacrifice_choices is not None:
                        continue
                    available = [o.instance_id for o in self._sacrifice_count_pool(player, cost.sacrifice_count[1], obj)
                                 if o is not candidate and not o.cant_be_sacrificed_this_turn]
                    picks = self._cast_sacrifice_selection(player, obj, cost, x, available[:len(picks)])
                if picks is not None:
                    return None, candidate
            return None
        if not printed_required:
            return (None, candidates[0]) if candidates else None
        choices = ([printed_choice] if printed_choice is not None else
                   [o.instance_id for o in self.state.permanents_controlled_by(player.id)])
        for candidate in candidates:
            for choice in choices:
                printed = self._sacrifice_candidate(player, obj, cost.sacrifice, chosen_id=choice)
                if printed is not None and printed is not candidate:
                    return printed, candidate
        return None

    def _cast_life_tax(self, player: Player, obj: GameObject, targets: Optional[list[Any]]) -> int:
        """RULE 601.2f: life a standing "cost an additional N life to cast"
        static (Terror of the Peaks) adds to this cast — 0 without chosen
        ``targets`` (see `continuous.cast_life_tax_for`)."""
        return continuous.cast_life_tax_for(self.state, player, obj, targets)

    def _can_pay_cast_life_tax(self, player: Player, obj: GameObject, targets: Optional[list[Any]]) -> bool:
        """Whether ``player`` can pay `_cast_life_tax` — RULE 119.4 lets a
        player pay life only up to their life total, and Yasharn forbids it."""
        tax = self._cast_life_tax(player, obj, targets)
        if not tax:
            return True
        if continuous.cost_restricted(self.state, "pay_life"):
            return False
        return player.life >= tax

    def _pay_cast_life_tax(self, player: Player, obj: GameObject, targets: Optional[list[Any]]) -> None:
        """Pay `_cast_life_tax` as part of casting (RULE 601.2h)."""
        tax = self._cast_life_tax(player, obj, targets)
        if tax:
            self.rules.lose_life(player, tax, cause="cost")

    def _keyword_cost_adjusted(
        self, cost: Optional["ManaCost"], keyword: str, player: Player, obj: Optional[GameObject] = None,
    ) -> Optional["ManaCost"]:
        """PAR-256: ``cost`` (the flashback / buyback / dash / unlock / ninjutsu cost ``player`` is paying) after
        "<keyword> costs [you pay] cost {N} less/more" statics (`continuous.keyword_cost_changes`). RULE 601.2f:
        increases first, then reductions; only generic mana shrinks and never below zero (RULE 118.7)."""
        if cost is None:
            return None
        increase, reduction = continuous.keyword_cost_changes(self.state, player.id, keyword, obj)
        if increase:
            cost = cost.increase_generic(increase)
        if reduction:
            cost = cost.reduce_generic(reduction)
        return cost

    @staticmethod
    def _buyback_cost(obj: GameObject) -> Optional["ManaCost"]:
        """RULE 702.27: ``obj``'s Buyback cost as a `ManaCost`, or ``None``
        if it carries no Buyback keyword (or one with no parsed cost)."""
        param = (getattr(obj, "parametric_keywords", None) or {}).get("buyback")
        if not param or not param.get("cost"):
            return None
        return keyword_costs.keyword_mana_cost(param["cost"])  # BUG-105: "Buyback--Sacrifice a land" owes no mana
    @staticmethod
    def _bestow_cost(obj: GameObject) -> Optional["ManaCost"]:
        """RULE 702.103: ``obj``'s Bestow cost as a `ManaCost`, or ``None``
        if it carries no Bestow keyword (or one with no parsed cost). Read
        off the ``bestow`` parametric keyword the parser already docks
        (`parser/oracle/catalogue/keywords.py`), the same shape as
        `_buyback_cost`/`_kicker_cost` — PAR-26 is purely engine work."""
        param = (getattr(obj, "parametric_keywords", None) or {}).get("bestow")
        if not param or not param.get("cost"):
            return None
        return ManaCost.parse(str(param["cost"]))
    def _kicker_cost(self, obj: GameObject) -> Optional["ManaCost"]:
        """RULE 702.33: ``obj``'s Kicker cost as a `ManaCost`, or ``None`` if
        it carries no Kicker/Multikicker keyword (or one with no parsed
        cost). Multikicker shares this same ``kicker`` param shape — see
        `effect_binder.attach_keyword` — distinguished only by its ``multi``
        flag, which callers check separately.
        """
        keywords = getattr(obj, "parametric_keywords", None) or {}
        param = keywords.get("kicker") or keywords.get("squad")
        if not param or not param.get("cost"):
            # RULE 702.175a Offspring is likewise an optional additional cost paid at most once, so it
            # shares Kicker's announcement (`kicked`) and its record (`GameObject.kicker_count`).
            param = keywords.get("offspring")
        if not param or not param.get("cost"):
            # …or a standing grant ("Creature spells you cast gain offspring {2} as you cast them.").
            return continuous.granted_offspring_cost_for(self.state, obj)
        return keyword_costs.keyword_mana_cost(param["cost"])  # BUG-105: the mana of "{2}{R}, Sacrifice a land"
    @staticmethod
    def _kicker_x_distinct_colors(obj: GameObject) -> bool:
        """PAR-7: whether ``obj``'s Kicker ``{X}`` carries the "spend only
        colored mana on X. No more than one mana of each color may be spent
        this way." restriction (Emblazoned Golem) — see
        `card_registry.kicker_x_mana_restriction`. Read off the printed
        card fresh each call rather than cached onto the object, the same
        "recomputed from raw text" treatment `entry_counters` gets."""
        return card_registry.kicker_x_mana_restriction(obj.card) == "distinct_colors"
    @staticmethod
    def _repeatable_extra_mana_cost(obj: GameObject) -> bool:
        keywords = obj.parametric_keywords
        return bool((keywords.get("kicker") or {}).get("multi") or (keywords.get("squad") or {}).get("cost"))

    def max_affordable_kicker(self, player: Player, obj: GameObject, alt_cost: bool = False) -> int:
        """The highest number of times ``player`` could pay Kicker and still
        cast ``obj`` (RULE 702.33) — 0 or 1 for a plain Kicker, 0..N for
        Multikicker. Mirrors `max_affordable_x`'s "scan down from an upper
        bound" shape, and the same MEC-13 mana-potential awareness (the
        bound and each candidate's payability go through `game/mana_
        potential.py` rather than the real pool alone). Doesn't itself
        account for an independently announced Kicker ``{X}``
        (`max_affordable_kicker_x`) — checked with ``kicker_x=0``, so a
        Kicker payable at all (any X, even 0) still reports 1 here; the two
        are meant to be read together.
        """
        kicker_cost = self._kicker_cost(obj)
        if kicker_cost is None:
            return 0
        potential_total = player.mana_pool.total() + mana_potential.max_potential_total(self, player)
        upper = potential_total if self._repeatable_extra_mana_cost(obj) else len(kicker_costs.kicker_cost_texts(obj)) or 1
        squad = obj.parametric_keywords.get("squad", {})
        if squad.get("exile"):
            upper = sum(card is not obj for card in player.graveyard) // squad["exile"]
        if squad.get("discard"):
            upper = min(upper, sum(card is not obj for card in player.hand) // squad["discard"])
        for kicked in range(upper, -1, -1):
            if alt_cost:
                # RULE 118.9d (BUG-110): an alternative-cost cast is only offered against the mana actually in the pool
                # (`_can_pay_alt_cast_cost`), so the real `can_cast` is the whole test.
                if self.can_cast(player, obj, kicked=kicked, alt_cost=True):
                    return kicked
                continue
            if not self.can_cast(player, obj, kicked=kicked, assume_mana_available=True):
                continue
            cost = self.effective_cast_cost(player, obj, kicked=kicked)
            if mana_potential.is_castable_via_potential(
                self, player, cost, require_source_kind=getattr(obj, "mana_source_kind_restriction", None)):
                return kicked
        return 0

    def affordable_kicker_combinations(self, player: Player, obj: GameObject) -> list[list[int]]:
        """RULE 702.33b/d (ENG-62): every combination of ``obj``'s two kicker costs ``player`` can
        afford with the rest of the spell, as ascending index lists (``[]`` = unkicked is always a
        choice and not listed). Empty for a card without two separate kicker costs. Affordability is
        checked per combination, not as a count: {1}{U} and {B} may be payable alone and not
        together."""
        total = len(kicker_costs.kicker_cost_texts(obj))
        if total < 2:
            return []
        options: list[list[int]] = []
        for size in range(1, total + 1):
            for combo in itertools.combinations(range(total), size):
                announced = list(combo)
                if not self.can_cast(player, obj, kicked=announced, assume_mana_available=True):
                    continue
                cost = self.effective_cast_cost(player, obj, kicked=announced)
                if mana_potential.is_castable_via_potential(
                    self, player, cost, require_source_kind=getattr(obj, "mana_source_kind_restriction", None)):
                    options.append(announced)
        return options
    def max_affordable_kicker_x(self, player: Player, obj: GameObject) -> int:
        """The highest X ``player`` could announce for Kicker's *own*
        ``{X}`` (RULE 702.33b, PAR-7 — Emblazoned Golem-shaped) and still
        cast ``obj`` kicked once. `max_affordable_x`'s sibling for an
        announced value living in Kicker's cost rather than the spell's own
        (same MEC-13 mana-potential awareness); 0 if ``obj``'s Kicker cost
        has no ``{X}`` at all.

        `_kicker_x_distinct_colors`'s own "no more than one mana of each
        colour spent on X" restriction (Emblazoned Golem) is a real-pool
        *shape* check `can_cast` only runs with ``assume_mana_available=
        False`` — `game/mana_potential.py`'s tap-plan search has no concept
        of it (auto-tapping doesn't know to diversify colours for one
        narrow restriction), so a card carrying it falls back to the
        original real-pool-only search rather than risk answering "yes"
        for an X that potential mana could reach in total but not in the
        colour spread this restriction actually demands.
        """
        kicker_cost = self._kicker_cost(obj)
        if kicker_cost is None or not kicker_cost.has_variable:
            return 0
        if self._kicker_x_distinct_colors(obj):
            bound = player.mana_pool.total()
            for kicker_x in range(bound, -1, -1):
                if self.can_cast(player, obj, kicked=1, kicker_x=kicker_x):
                    return kicker_x
            return 0
        bound = player.mana_pool.total() + mana_potential.max_potential_total(self, player)
        for kicker_x in range(bound, -1, -1):
            if not self.can_cast(player, obj, kicked=1, kicker_x=kicker_x, assume_mana_available=True):
                continue
            cost = self.effective_cast_cost(player, obj, kicked=1, kicker_x=kicker_x)
            if mana_potential.is_castable_via_potential(
                self, player, cost, require_source_kind=getattr(obj, "mana_source_kind_restriction", None)):
                return kicker_x
        return 0
    @splice.with_splice
    @replicate_mechanic.with_replicate
    def effective_cast_cost(
        self,
        player: Player,
        obj: GameObject,
        x: int = 0,
        face: str = "front",
        mode: Optional[Any] = None,
        kicked: int = 0,
        kicker_x: int = 0,
        buyback: bool = False,
        mutate: bool = False,
        entwine: bool = False,
        blitz: Optional[int] = None,
        evoke: bool = False,
        warp: bool = False,
        surge: bool = False,
        exile_discount: int = 0,
        targets: Optional[list[Any]] = None,
        help_pay: bool = False,
        pay_additional: bool = False,
        replicate: Optional[list[int]] = None,
        tap_choices: Optional[list[int]] = None,
        bargained: bool = False,
    ) -> "ManaCost":
        """``obj``'s mana cost after static cost adjustments (RULE 601.2f/903.8).

        Starts from the printed cost (with ``{X}`` resolved), applies the net
        generic reduction from "spells you cast cost {N} less/more" statics in
        play, then adds commander tax ({2} per previous cast of this commander
        from the command zone, RULE 903.8) when it's being cast from there.
        Generic-only and floored at zero — the common, safe case. ``face``
        previews a second castable face's own printed cost (see
        `_face_card`) without mutating ``obj``. ``kicked`` adds Kicker's own
        cost (RULE 702.33b) once per time paid, and ``buyback`` adds
        Buyback's own cost once (RULE 702.27), both via `ManaCost.add` — not
        subject to the generic-only reduction above, since each is a
        distinct additional cost, not part of the printed one. When Kicker's
        own cost is itself variable (PAR-7), ``kicker_x`` resolves it — unless
        `_kicker_x_distinct_colors` flags it as paid separately (Emblazoned
        Golem's "spend only colored mana on X" cap), in which case it's
        zeroed here so it isn't double-counted; `can_cast`/`cast_spell` check
        and pay that portion themselves via `ManaPool.can_pay_distinct_colors`/
        `pay_distinct_colors`.

        RULE 601.2b/702.34b: a card actually sitting in ``player``'s
        graveyard (only reachable at all via `_castable_from_graveyard`) is
        cast for its alternative Flashback/Escape cost *instead of* the
        printed one — a substitution, not an addition, applied before the
        reduction/tax below so those still apply on top of it as usual.

        ``targets``, when given, adds one copy of ``obj.strive_cost`` per
        target *beyond the first* (Strive, MEC-4 — RULE 601.2c precedes
        601.2f, so unlike `conditional_flash`'s pre-cast timing check this
        one reads the caster's actual, already-chosen targets) — omitted
        (``None``) at every offer-time preview caller, the same "no surcharge
        until the real cast supplies it" treatment `can_cast` gives it.

        ``mode``, when it's a chosen combination of modal indices, adds RULE
        702.172a Spree/RULE 702.120 Escalate's own surcharge for that
        combination (`_modal_extra_cost`, MEC-31) — ``None``/a bare
        int/``"both"`` add nothing, since neither mechanic's header is ever
        anything but "choose one or more".
        """
        assist_payment = getattr(obj, "_assist_payment", None)
        if assist_payment is not None:
            return assist_payment["cost"].reduce_generic(assist_payment["amount"])
        harmonize_reduction = 0
        card = self._face_card(obj, face) or obj.card

        def priced(alternative: "ManaCost") -> "ManaCost":
            """An alternative cost that replaces the mana cost (RULE 118.9): additions and tax, then the reductions."""
            total = self._added_cast_costs(
                alternative, player, obj, x=x, face=face, mode=mode, kicked=kicked, kicker_x=kicker_x, buyback=buyback,
                entwine=entwine, targets=targets, pay_additional=pay_additional,
            )
            adjusted = self._adjust_cost(
                total, player, obj, targets=targets, card=card, bargained=bargained, kicked=kicked,
            )
            return self._undaunted_cost(adjusted, player, obj, card)

        if face == "bestow":
            # RULE 702.103a: the Bestow cost replaces the printed mana cost
            # (an alternative cost, the same substitution shape Mutate/Evoke
            # use just below) — still subject to the generic reduction/tax
            # `_adjust_cost` applies afterward.
            bestow_cost = self._bestow_cost(obj)
            if bestow_cost is not None:
                return priced(bestow_cost)
        if mutate:
            # RULE 702.140b: the Mutate cost replaces the printed one — an
            # alternative cost, the same substitution shape Flashback/Escape
            # already use below (and, like those, still subject to the
            # reduction/tax applied afterwards).
            mutate_cost = self._mutate_cost(obj)
            if mutate_cost is not None:
                return priced(mutate_cost)
        if surge:
            # RULE 702.117a: the Surge cost is paid rather than the mana cost
            # (an alternative cost, RULE 118.9) — still subject to the
            # reduction/tax applied by `_adjust_cost`.
            surge_cost = self._surge_cost(obj)
            if surge_cost is not None:
                return priced(surge_cost)
        if evoke:
            # RULE 702.74b: likewise a substitution, not an addition — a
            # printed keyword cost, or one granted by another permanent
            # (Ashling, the Limitless-shaped, `continuous.granted_evoke_
            # cost_for`), since a grant has no keyword line of its own to
            # read.
            evoke_cost = self._evoke_cost(obj) or continuous.granted_evoke_cost_for(self.state, obj)
            if evoke_cost is not None:
                return priced(evoke_cost)
            if self._evoke_exile_hand_color(obj) is not None:
                # A non-mana alternative cost still receives commander tax
                # and ordinary cost adjustments (RULE 118.9).
                return priced(ManaCost.parse("{0}"))
        override = self.state.exile_cast_cost_override.get(obj.instance_id)
        if face == "overload":
            if not getattr(card, "overload_payment", None):
                raise ValueError("No modeled Overload cost")
            cost = ManaCost.parse(card.overload_payment)
        elif face == "cleave":
            if not getattr(card, "cleave_payment", None):
                raise ValueError("No modeled cleave cost")
            cost = ManaCost.parse(card.cleave_payment)  # RULE 702.148a: paid rather than the mana cost
        elif face == "disturb":
            cost = self._disturb_cost(obj)
            if cost is None:
                raise ValueError("No Disturb cost")
        elif face == more_than_meets_the_eye.CONVERTED_FACE:
            # RULE 702.162a: the More Than Meets the Eye cost is paid rather than the mana cost (RULE 118.9);
            # cost increases and reductions still apply on top (RULE 601.2f), as for any alternative cost.
            cost = more_than_meets_the_eye.cost_of(obj)
            if cost is None:
                raise ValueError("No More Than Meets the Eye cost")
        elif warp:
            cost = self._warp_cost(obj)
            if cost is None:
                raise ValueError("No Warp cost")
        elif blitz is not None:
            options = blitz_mechanic.costs_for(self.state, player, obj)
            if not 0 <= blitz < len(options):
                raise ValueError("invalid blitz cost")
            cost = options[blitz].payment.mana
        elif replicate_mechanic.has_added_cost(obj) and (
            getattr(obj, "_splice_free_mana", False) or getattr(obj, "_replicate_free_mana", False)
            or self.state.has_free_cast_permission(obj)
            or self._cast_pays_life(player, obj, card)
        ):
            cost = ManaCost()  # RULE 118.9d: waive the mana cost, not additional payments.
        elif self._has_resolution_play_permission(player, obj) and self.state.resolution_play_choice.get("free", True):
            # RULE 118.9d: replace only the mana cost; additional costs
            # and taxes below still apply to a cast during resolution.
            cost = ManaCost()
        elif self._has_plot_permission(player, obj):
            cost = ManaCost()  # RULE 702.170d: cast without paying its mana cost (additional costs still apply).
        elif self._can_cast_foretold(player, obj):
            cost = self._foretell_cost(obj) or self.rules.mana_cost_of(card)
        elif override is not None and getattr(obj, "zone", None) == Zone.EXILE:
            # RULE 701.65 (Airbend, PAR-29): "its owner may cast it for {2}
            # rather than its mana cost." — a *fixed* alternative cost
            # while the card sits in exile under an `exile_cast_condition`
            # grant, substituted (not added) before the reduction/tax
            # below, exactly like Flashback/Escape's own graveyard alt cost.
            cost = ManaCost.parse(override)
        elif obj in player.graveyard:
            keyword = self._graveyard_cast_keyword(obj)
            if keyword == "flashback":
                alt_cost = self._keyword_cost_adjusted(self._flashback_cost(obj), "flashback", player, obj)
            elif keyword == "mayhem":
                payment = obj.parametric_keywords.get("mayhem", {}).get("cost")
                alt_cost = ManaCost.parse(payment) if payment else None
            elif keyword == "escape":
                escape_cost = self._escape_cost(obj)
                alt_cost = escape_cost.mana if escape_cost is not None else None
            elif keyword == "harmonize":
                alt_cost = ManaCost.parse(obj.parametric_keywords["harmonize"]["cost"])
                creature = harmonize.selection(self, player, tap_choices)
                harmonize_reduction = max(0, creature.power or 0) if creature is not None else 0
            elif keyword == "beam_me_up":
                # RULE 702.196a: the beam me up cost is paid rather than the mana cost (RULE 118.9); the creature
                # return half is paid separately by `_pay_beam_me_up_return`.
                alt_cost = self._beam_me_up_cost(obj)
            else:
                alt_cost = None
            cost = alt_cost if alt_cost is not None else self.rules.mana_cost_of(card)
        else:
            cost = self.rules.mana_cost_of(card)
        if cost.has_variable:
            # "Spend only <color> mana on X." (Drain Life, MEC-43) —
            # RULE 605.3a scoped to just the {X} portion of the printed
            # cost, not the whole thing (unlike `mana_source_kind_
            # restriction` above/`ActivationCost.spend_only_chosen_color`).
            x_color = getattr(obj, "x_spend_color_restriction", None)
            cost = cost.with_x_colored(x, x_color) if x_color else cost.with_x(x)
        cost = self._added_cast_costs(
            cost, player, obj, x=x, face=face, mode=mode, kicked=kicked, kicker_x=kicker_x, buyback=buyback,
            entwine=entwine, targets=targets, pay_additional=pay_additional,
        )
        # RULE 601.2f: the total cost (mana cost or alternative cost, plus the additional costs and increases above) is
        # reduced once, and a cost floor comes last. Every reduction that is not a payment (statics, the spell's own
        # discounts, Henzie, the exile discount, Harmonize) therefore goes through the one `_adjust_cost`.
        extra_reduction = harmonize_reduction
        if blitz is not None:
            extra_reduction += blitz_mechanic.reduction_for(self.state, player)
        if exile_discount:
            # March of Swirling Mist (MEC-42): "you may exile any number of blue cards from your hand. This spell costs
            # {2} less to cast for each card exiled this way." -- RULE 601.2b announces it, 601.2f applies it.
            spec = continuous.exile_discount_spec_for(obj)
            if spec is not None:
                extra_reduction += int(spec.get("generic_per_card", 2)) * exile_discount
        cost = self._adjust_cost(
            cost, player, obj, targets=targets, extra_reduction=extra_reduction, card=card, bargained=bargained,
            kicked=kicked,
        )
        if help_pay and self._help_pay_keyword(obj) is not None:
            # RULE 702.51/702.66/702.126 (PAR-23): the offer-time upper
            # bound -- the *real* cast consumes only the minimum
            # (`_consume_cast_help`), but `can_cast`/the displayed cost want
            # the best case this help could reach.
            cost = self._cast_help_capacity(player, obj, cost)
        return self._undaunted_cost(cost, player, obj, card)

    def _add_kicker_and_buyback_mana(self, cost: "ManaCost", player: Player, obj: GameObject, *, kicked: Any,
                                     kicker_x: int, buyback: bool) -> "ManaCost":
        """RULE 702.33b / 702.27a: ``cost`` plus the mana of the Kicker and Buyback costs this cast pays (their other parts
        are the additional cost, `_keyword_additional_costs`). Owed by every cast, a free one (RULE 118.9) included."""
        if kicked:
            kicker_cost = self._kicker_cost(obj)
            if kicker_cost is not None:
                if kicker_cost.has_variable:
                    resolved_x = 0 if self._kicker_x_distinct_colors(obj) else kicker_x
                    kicker_cost = kicker_cost.with_x(resolved_x)
                paid = kicker_costs.paid_indices(obj, kicked)
                if paid:
                    # RULE 702.33b/d: two printed kicker costs add exactly the chosen ones.
                    for text in kicker_costs.paid_cost_texts(obj, paid):
                        cost = cost.add(ManaCost.parse(text))
                else:
                    for _ in range(kicker_costs.kicked_count(kicked)):
                        cost = cost.add(kicker_cost)
        if buyback:
            buyback_cost = self._keyword_cost_adjusted(self._buyback_cost(obj), "buyback", player, obj)
            if buyback_cost is not None:
                cost = cost.add(buyback_cost)
        return cost

    def _added_cast_costs(
        self, cost: "ManaCost", player: Player, obj: GameObject, *, x: int, face: str, mode: Optional[Any], kicked: int,
        kicker_x: int, buyback: bool, entwine: bool, targets: Optional[list[Any]], pay_additional: bool,
    ) -> "ManaCost":
        """RULE 601.2f: ``cost`` (the mana cost, or the alternative cost that replaces it) plus every mana addition to
        the cast -- the commander tax (RULE 903.8), kicker (702.33b), buyback (702.27), a flash surcharge, an additional
        mana cost, entwine (702.42a), a modal surcharge (spree, escalate), strive -- so that a reduction sees the total."""
        tax = self.commander_tax(player, obj)
        if tax:
            cost = cost.increase_generic(tax)
        cost = self._add_kicker_and_buyback_mana(cost, player, obj, kicked=kicked, kicker_x=kicker_x, buyback=buyback)
        flash_extra_cost = getattr(obj, "flash_extra_cost", None)
        normal_sorcery_window = (
            player is self.state.active_player and self._in_main_phase() and not self.state.stack
        )
        if flash_extra_cost and not normal_sorcery_window:
            cost = cost.add(ManaCost.parse(flash_extra_cost))
        # ENG-32 (RULE 601.2b/701.67): "as an additional cost to cast this
        # spell, waterbend {N}." — a {N}/{X} generic mana cost folded into
        # the spell's total here (not paid separately in
        # `_pay_additional_cast_cost`), so `can_cast`'s pool check and
        # `_auto_tap_for_cast_if_needed` both see it. Only the *mandatory*
        # form is folded unconditionally; the *optional* "you may waterbend
        # {N}" form (PAR-30, `additional_cast_cost_optional`) only when the
        # caller chose the `pay_additional` cast variant (`_offer_cast`).
        add_cost = getattr(obj, "additional_cast_cost", None)
        add_optional = getattr(obj, "additional_cast_cost_optional", False)
        if (
            add_cost is not None and add_cost.mana.symbols and face != "face_down"
            and ((getattr(add_cost, "sacrifice_or_mana", False) and not pay_additional)
                 or (not getattr(add_cost, "sacrifice_or_mana", False) and (not add_optional or pay_additional)))
        ):
            wb_mana = add_cost.mana.with_x(x) if add_cost.mana.has_variable else add_cost.mana
            cost = cost.add(wb_mana)
        if entwine:
            # RULE 702.42a: Entwine's cost is added on top of the printed
            # one, like Kicker/Buyback above — not substituted for it.
            entwine_cost = self._entwine_cost(obj)
            if entwine_cost is not None:
                cost = cost.add(entwine_cost)
        modal_extra_cost = self._modal_extra_cost(obj, mode)
        if modal_extra_cost is not None:
            # MEC-31: RULE 702.172a Spree / RULE 702.120 Escalate — likewise
            # additive, on top of everything above, never substituted.
            cost = cost.add(modal_extra_cost)
        strive_cost = getattr(obj, "strive_cost", None)
        if strive_cost is not None and targets:
            # "This spell costs <cost> more to cast for each target beyond
            # the first." — the *first* target is free, every additional one
            # adds a full copy (not just generic, unlike a battlefield
            # anthem's tax — Strive's own cost can carry colored pips, e.g.
            # Aerial Formation's "{2}{U} more").
            for _ in range(max(0, len(targets) - 1)):
                cost = cost.add(strive_cost)
        return cost

    def _undaunted_cost(self, cost, player, obj, card):
        from .. import undaunted
        reduction = undaunted.reduction(self.state, player.id, obj, card)
        if reduction:
            # RULE 601.2f/702.125: include additional costs and commander
            # tax, reduce only generic mana, then enforce a cost floor.
            cost = cost.reduce_generic(reduction)
            floor = continuous.cost_floor_for(self.state, player, obj)
            if floor > cost.resolved_value:
                cost = cost.increase_generic(floor - cost.resolved_value)
        return cost

    @staticmethod
    def commander_tax(player: Player, obj: GameObject) -> int:
        """Generic surcharge to cast ``obj`` from the command zone (RULE 903.8).

        {2} for each previous time this commander was cast from the command
        zone; 0 for a normal spell or a commander being cast from hand."""
        if obj.is_commander and obj in player.command:
            return 2 * player.commander_casts.get(obj.instance_id, 0)
        return 0
    @staticmethod
    def _spell_as(obj: GameObject, card: Card) -> GameObject:
        """A stand-in for ``obj`` as the spell it becomes when cast with the face ``card``: a second face has only its own
        characteristics (RULE 715.3a, 712.6b) and a face-down spell is a nameless 2/2 (RULE 708.4)."""
        spell = copy.copy(obj)
        spell.card = card
        spell.face_down = card.id == face_down.FACE_DOWN_CARD_ID
        spell.reset_derived()
        return spell

    def _adjust_cost(
        self, cost: "ManaCost", player: Player, obj: Optional[GameObject] = None,
        targets: Optional[list[Any]] = None,
        extra_reduction: int = 0,
        offering_reduction=(),
        card: Optional[Card] = None,
        bargained: bool = False,
        kicked: int = 0,
    ) -> "ManaCost":
        """Apply the net static generic adjustment (reduce or increase).

        ``obj``, when given, also folds in a Delve/Affinity-shaped reduction
        printed on the card itself (`continuous.self_cost_reduction_for`) —
        distinct from a battlefield permanent's "your spells cost less".
        ``targets`` (the caster's already-chosen targets, RULE 601.2c
        precedes 601.2f) lets a "costs {N} less if it targets a `<criteria>`"
        static resolve; ``None`` at every offer-time caller (best case).
        ``card`` is the face being cast when it isn't the one ``obj`` shows yet.
        """
        # RULE 702.47a / 702.56a / 601.2f: add Splice and Replicate before reductions/floors.
        for name in ("_splice_cost", "_replicate_cost"):
            added = getattr(obj, name, None)
            if added is not None:
                cost = cost.add(added)
        spell = obj if obj is None or card is None or card is obj.card else self._spell_as(obj, card)
        if spell is not None and kicked and not getattr(spell, "kicker_count", 0):
            # RULE 601.2b: kicker is announced before the total cost is determined (601.2f), so "kicked spell" reads the
            # announcement being priced, not the count the cast stamps afterwards.
            spell = copy.copy(spell)
            spell.kicker_count = kicker_costs.kicked_count(kicked)
        reduction, static_contributors = continuous.cost_reduction_for(self.state, player, spell, targets=targets)
        reduction += extra_reduction
        self_contributors: list = []
        if obj is not None:
            # RULE 601.2b: bargaining is chosen before the total cost is determined (601.2f), so "if it's bargained" reads
            # the choice being priced, not the flag the cast stamps afterwards.
            priced = copy.copy(obj) if bargained and not getattr(obj, "bargained", False) else obj
            if priced is not obj:
                priced.bargained = True
            self_reduction, self_contributors = continuous.self_cost_reduction_for(
                priced, self.state, caster_id=player.id, targets=targets,
            )
            reduction += self_reduction
        if reduction > 0:
            cost = cost.reduce_generic(reduction)
        elif reduction < 0:
            cost = cost.increase_generic(-reduction)
        # RULE 601.2f / 118.7: coloured discounts, from the spell itself and from battlefield statics.
        for contributor in (*static_contributors, *self_contributors):
            for color, amount in contributor.get("colored", {}).items():
                # RULE 118.7b/c: a coloured reduction takes the pips of that colour and spills the rest into the generic
                # part, unless the card says it "reduces only the amount of colored mana you pay" (Morophon).
                cost = cost.reduce_colored(color, amount) if contributor.get("colored_only") \
                    else cost.reduce_mana_of_type(color, amount)
            added = contributor.get("colored_increase")
            if added:
                cost = cost.add(ManaCost.parse("".join(f"{{{color}}}" * amount for color, amount in added.items())))
        if offering_reduction:
            from ..offering import reduce

            cost = reduce(cost, offering_reduction)
        announced = getattr(obj, "_cast_pip_life_payments", None)
        if announced is None:
            # Affordability probes may consider either payment; an actual cast fixes the choice.
            for pip_color, pips in continuous.pip_life_options_for(self.state, player, obj):
                cost = cost.with_phyrexian_pips(pip_color, pips)
        else:
            for pip_color, pips in announced.items():
                cost = cost.reduce_colored(pip_color, pips)
            undecided = getattr(obj, "_cast_pip_life_undecided", ())
            for pip_color, pips in continuous.pip_life_options_for(self.state, player, obj):
                if pip_color in undecided:
                    cost = cost.with_phyrexian_pips(pip_color, pips)
        floor = continuous.cost_floor_for(self.state, player, obj)
        if floor > cost.resolved_value:
            # RULE 601.2f's reminder text example is explicit: a {1}{B}
            # spell under a floor of 3 becomes {2}{B}, not {3}{B} — the
            # floor bounds the spell's *total* mana value, and only the
            # shortfall is added as generic, leaving colored pips alone.
            # RULE 107.3f: an announced {X} counts toward that total (`resolved_value`).
            cost = cost.increase_generic(floor - cost.resolved_value)
        return cost
    def max_affordable_x(self, player: Player, obj: GameObject, blitz: Optional[int] = None, warp: bool = False, face: str = "front") -> int:
        """The highest X ``player`` could announce and still pay for ``obj``.

        MEC-13: mana-potential-aware, not real-pool-only — a player with
        four untapped Mountains and an empty pool can still announce X=3
        for a `{X}{R}` spell (`GameEngine.auto_tap_for`/`_auto_tap_for_
        cast_if_needed` already handles the *execution* of any X the
        caller supplies correctly; this is the offer-time hint that used
        to undersell it). The search bound and each candidate's
        payability both go through `game/mana_potential.py`: the bound is
        real pool total plus `max_potential_total`'s colour-blind ceiling
        (safe here since X is always a generic cost, RULE 107.3c), and
        each candidate ``x`` is accepted once it's legal apart from mana
        (``assume_mana_available``) and its own effective cost is payable
        via `mana_potential.is_castable_via_potential`. Scans down to the
        first payable value, 0 if even X=0 doesn't work.
        """
        bound = player.mana_pool.total() + mana_potential.max_potential_total(self, player)
        # RULE 702.148a: a cleave cost may carry its own {X}; the printed cost is then not what announces it.
        printed = ManaCost.parse(obj.card.cleave_payment) if face == "cleave" else self.rules.mana_cost_of(obj.card)
        if printed.has_variable:
            # RULE 601.2f / 107.3f: reductions apply to the announced X too, so an X beyond the mana at hand can
            # be affordable. Probe the total at the mana bound: whatever it shed (best case) raises the bound.
            probe = self.effective_cast_cost(player, obj, bound, blitz=blitz, warp=warp, face=face)
            bound += max(0, printed.with_x(bound).resolved_value - probe.resolved_value)
        additional = getattr(obj, "additional_cast_cost", None)
        if additional is not None and additional.sacrifice_count and additional.sacrifice_count[0] == SACRIFICE_COUNT_X:
            bound = max(bound, len(self._sacrifice_count_pool(player, additional.sacrifice_count[1], obj)))
        if additional is not None and additional.discard == DISCARD_X:
            # RULE 601.2b: "discard X creature cards" -- X is bounded by the cards that can be discarded, not by mana.
            bound = max(bound, len(self._discard_cost_pool(player, exclude=obj, filter_word=additional.discard_filter)))
        if additional is not None and additional.sacrifice_count_mana_value_x:
            # RULE 601.2b: X is a sacrificed permanent's mana value, not something the mana pays for.
            bound = max([bound, *(int(o.mana_value or 0)
                                  for o in self._sacrifice_count_pool(player, additional.sacrifice_count[1], obj))])
        if additional is not None and additional.return_pick and additional.return_pick_count is None:
            bound = len(self._sacrifice_count_pool(player, additional.return_pick, obj))
        for x in range(bound, -1, -1):
            if not self.can_cast(player, obj, x, blitz=blitz, warp=warp, assume_mana_available=True, face=face):
                continue
            cost = self.effective_cast_cost(player, obj, x, blitz=blitz, warp=warp, face=face)
            if mana_potential.is_castable_via_potential(
                self, player, cost, require_source_kind=getattr(obj, "mana_source_kind_restriction", None)):
                return x
        return 0
    @assist.announce
    @harmonize.choose_payment
    @_stamp_cast_permission_cost
    @choose_additional_cost
    @choose_alt_cost_payment
    @physical_properties.preflight
    @_choose_cast_pip_life_payment
    @_choose_gain_life_opponents
    @splice.with_splice
    @replicate_mechanic.with_replicate
    @_announce_cost_object_count
    def cast_spell(
        self,
        player: Player,
        obj: GameObject,
        targets: Optional[list[Any]] = None,
        x: int = 0,
        face: str = "front",
        mode: Optional[Any] = None,
        kicked: int = 0,
        kicker_x: int = 0,
        buyback: bool = False,
        target_groups: Optional[list[list[Any]]] = None,
        damage_divisions: Optional[dict[str, list[int]]] = None,
        free: bool = False,
        alt_cost: bool = False,
        mutate: bool = False,
        mutate_under: bool = False,
        bargained: bool = False,
        entwine: bool = False,
        blitz: Optional[int] = None,
        evoke: bool = False,
        warp: bool = False,
        surge: bool = False,
        exile_discount: int = 0,
        sacrifice_choice: Optional[int] = None,
        sacrifice_choices: Optional[list[int]] = None,
        graveyard_sacrifice_choice: Optional[int] = None,
        graveyard_exile_choices: Optional[list[int]] = None,
        discard_choices: Optional[list[int]] = None,
        help_pay: bool = False,
        pay_additional: bool = False,
        teamwork: bool = False,
        teamwork_choices: Optional[list[int]] = None,
        gift_opponent_id: Optional[str] = None,
        pip_life_payments: Optional[dict[str, int]] = None,
        tap_choices: Optional[list[int]] = None,
        additional_cost_index: Optional[int] = None,
        splice_ids: Optional[list[int]] = None,
        replicate: Optional[list[int]] = None,
        alt_cost_choices: Optional[list[int]] = None,
        hand_card_choices: Optional[list[int]] = None,
        counter_choices: Optional[list[int]] = None,
        chosen_type: Optional[str] = None,
        gain_life_opponent_ids: Optional[list[str]] = None,
    ):
        """Cast a spell after validating timing, payability and targets (RULE 601).

        ``face="back"``/``"fuse"`` cast a second castable face instead (see
        `_face_card`) — a modal DFC's back (RULE 712.8b), a split card's
        other half or fused combination (RULE 709.3/709.4), or an
        Adventure's instant/sorcery half (RULE 716.2b): ``obj`` is rebound
        onto that face (`RulesEngine.switch_to_face`, the same "clear +
        rebind catalogue abilities" treatment `become_copy` uses) before the
        ordinary cast validation/commit runs — so any failure below leaves
        ``obj`` restored to its original face rather than silently stuck on
        the second one.

        ``mode`` chooses which of a modal spell's ("Choose one —", RULE
        700.2) printed options resolves: an index into ``obj.spell_modes``,
        or the literal ``"both"`` (RULE 700.2e, only when
        ``obj.spell_modes_or_both``; or RULE 702.42a with ``entwine=True``).
        Required — raises — for a spell that
        carries ``spell_modes``; ignored otherwise. See `_mode_effects_applied`.

        ``entwine`` pays Entwine's additional cost (RULE 702.42a) so that
        ``mode="both"`` resolves *every* mode of an ordinary "choose one"
        block — illegal for a spell with no entwine cost, and the only way
        to reach "both" on one.

        ``kicked`` is how many times to pay Kicker (RULE 702.33b) — see
        `can_cast`/`effective_cast_cost`; recorded on ``obj.kicker_count``
        once the cast succeeds. ``kicker_x`` (PAR-7) is the value announced
        for Kicker's own ``{X}`` when it's variable; recorded on
        ``obj.kicker_x_paid``. ``buyback`` is whether to pay Buyback's
        additional cost (RULE 702.27) — recorded on ``obj.buyback_paid``,
        consulted by `RulesEngine.resolve_top_of_stack` to route the spell
        back to hand instead of the graveyard.

        ``target_groups``, when given, partitions ``targets`` per targeting
        effect (`StackItem.target_groups`) — needed only when ``obj`` carries
        2+ *different* targeting effects; omitted (``None``), every effect
        reads ``targets`` directly, unchanged from before this existed.

        ``sacrifice_choice``/``discard_choices`` answer a spell's own "as an
        additional cost to cast this spell, sacrifice/discard …" clause
        (RULE 601.2b) — see `can_cast`; ``None`` falls back to an auto-pick,
        for non-interactive callers.

        ``alt_cost_choices`` (ENG-65, RULE 601.2b) are the permanents an alternative cost returns or sacrifices, in
        payment order (`cast_alt_cost_payment.alt_cost_slots`); omitted, a real choice opens a
        ``cast_alt_cost_object`` pending choice instead of the engine picking.

        ``splice_ids`` announces distinct matching hand cards in text order
        (RULE 702.47); their mana costs are added before reductions and their
        effects are copied onto this spell after its own text. They stay in hand.

        ``gain_life_opponent_ids`` (BUG-106, RULE 601.2b) names the opponent each "an opponent gains N life" cost of this
        cast (an alternative cost, a Splice cost) gives the life to, one per payment in payment order; omitted with several
        eligible opponents, a ``cast_life_gain_opponent`` choice asks the caster (`_choose_gain_life_opponents`).

        ``gift_opponent_id`` (MEC-106, RULE 702.174) promises the spell's gift to that
        opponent — the whole of Gift's additional cost, which is only a choice.
        """
        if gift_opponent_id is not None:
            self._require_legal_gift_choice(player, obj, gift_opponent_id)
        # RULE 702.174a/k: "As an additional cost to cast this spell, you may choose an
        # opponent" — choosing one *is* paying the gift cost, and declaring it makes the gift
        # promised. Stamped before anything else so the target requirements below already see
        # it (RULE 702.174m: a gift-only target is chosen only if the gift was promised).
        # Nothing is given yet: an instant/sorcery gives it as it begins to resolve
        # (`RulesEngine.give_gift`, RULE 702.174j), a permanent through its own ETB trigger
        # (RULE 702.174b, `binding.core._kw_gift`).
        if alt_cost and ({'emerge', 'offering'} & obj.parametric_keywords.keys()) and sacrifice_choices is not None:
            if len(sacrifice_choices) != 1 or (sacrifice_choice is not None and sacrifice_choice != sacrifice_choices[0]):
                raise ValueError('Choose exactly one creature for Emerge')
            sacrifice_choice = sacrifice_choices[0]
            sacrifice_choices = None
        obj.gift_promised = gift_opponent_id is not None
        obj.gift_recipient_id = gift_opponent_id
        if face == "face_down":
            # RULE 702.37c/702.168b: "turn it face down and announce that
            # you're using a morph ability … put it onto the stack (as a
            # face-down spell with the same characteristics), and pay {3}".
            # The face swap therefore happens *before* the ordinary cast
            # body runs — the same order (and the same rollback-on-failure
            # discipline) as the second-face branch below, so a rejected
            # cast never leaves the card stuck face down in hand.
            #
            # MEC-13: auto-tap for the flat {3} *before* the legality gate
            # below — `_cast_current_face` (reached only after the swap)
            # can't do this itself, since by then ``face`` is gone (it
            # reads whatever `obj.card` currently is), so a face-down cast
            # payable only by tapping untapped lands used to be rejected
            # here outright, `legal_actions` never even offering it (see
            # `_castable_now_or_via_potential`'s own docstring, since fixed
            # to use it here for face_down too).
            self._auto_tap_for_cast_if_needed(player, obj, x, face=face)
            if not self.can_cast(player, obj, x, face=face):
                raise ValueError(f"{player.id} cannot cast {obj.name} face down now")
            kind = face_down.cast_face_down_kind(obj)
            snapshot = self.rules.snapshot_face(obj)
            self.rules.turn_face_down(obj, kind)
            try:
                return self._cast_current_face(player, obj, None, 0)
            except Exception:
                obj.turn_face_up()
                self.rules.restore_face(obj, snapshot)
                raise
        if face == "disturb":
            self._auto_tap_for_cast_if_needed(player, obj, x, face=face, targets=targets)
            if not self.can_cast(player, obj, x, face=face, free=free, alt_cost=alt_cost,
                                 evoke=evoke, surge=surge, mutate=mutate, warp=warp, blitz=blitz):
                raise ValueError(f"{player.id} cannot cast {obj.name} with Disturb now")
            back = self._face_card(obj, face)
            snapshot = self.rules.snapshot_face(obj)
            obj._disturb_cast_cost = self._disturb_cost(obj).raw
            self.rules.switch_to_face(obj, back)
            obj.transformed = True
            try:
                return self._cast_current_face(player, obj, targets, x, target_groups=target_groups,
                                               transformed_cast_face=face)
            except Exception:
                obj.transformed = False
                self.rules.restore_face(obj, snapshot)
                raise
            finally:
                obj.__dict__.pop("_disturb_cast_cost", None)
        if face == more_than_meets_the_eye.CONVERTED_FACE:
            # RULE 702.162a / 712.6b: cast converted — the card goes on the stack with its back face up, paying the
            # More Than Meets the Eye cost. Same "reshape before the body, roll back on any failure" discipline as
            # the second-face and bestow branches, so a rejected cast never leaves the card converted in hand.
            self._auto_tap_for_cast_if_needed(player, obj, x, face=face, targets=targets)
            if not self.can_cast(player, obj, x, face=face):
                raise ValueError(f"{player.id} cannot cast {obj.name} converted now")
            back = self._face_card(obj, face)
            snapshot = self.rules.snapshot_face(obj)
            was_transformed = obj.transformed
            setattr(obj, more_than_meets_the_eye.CAST_COST_ATTR, str(more_than_meets_the_eye.cost_of(obj).raw))
            self.rules.switch_to_face(obj, back)
            obj.transformed = True
            try:
                return self._cast_current_face(
                    player, obj, targets, x, target_groups=target_groups, transformed_cast_face=face,
                    tap_choices=tap_choices,
                )
            except Exception:
                obj.transformed = was_transformed
                self.rules.restore_face(obj, snapshot)
                raise
            finally:
                if hasattr(obj, more_than_meets_the_eye.CAST_COST_ATTR):
                    delattr(obj, more_than_meets_the_eye.CAST_COST_ATTR)
        if face == "bestow":
            # RULE 702.103a/b: a creature card cast for its Bestow cost goes
            # on the stack as an Aura spell with "enchant creature"
            # (`_begin_bestow` reshapes ``obj`` first, so the ordinary Aura
            # target/attach machinery takes it from here) and pays the
            # bestow cost rather than its mana cost. Same "reshape before
            # the body, roll it back on any failure" discipline as the
            # face-down / second-face branches.
            if self._bestow_cost(obj) is None:
                raise ValueError(f"{obj.name} has no bestow cost")
            self._auto_tap_for_cast_if_needed(player, obj, x, face="bestow")
            if not self.can_cast(player, obj, x, face="bestow"):
                raise ValueError(f"{player.id} cannot cast {obj.name} bestowed now")
            self.rules._begin_bestow(obj)
            try:
                return self._cast_current_face(
                    player, obj, targets, x, target_groups=target_groups, bestow=True,
                )
            except Exception:
                self.rules._end_bestow(obj)
                raise
        if face in ("back", "fuse", "prototype", "overload", "cleave"):
            # RULE 601.2f: the offer includes potential mana for this face,
            # just like a front-face cast. Top it up before real-pool validation.
            self._auto_tap_for_cast_if_needed(
                player, obj, x, face=face, mode=mode, kicked=kicked, kicker_x=kicker_x,
                buyback=buyback, free=free, alt_cost=alt_cost, targets=targets,
                sacrifice_choice=sacrifice_choice, discard_choices=discard_choices,
            )
            if not self.can_cast(
                player, obj, x, face=face, kicked=kicked, buyback=buyback, free=free, alt_cost=alt_cost,
            ):
                raise ValueError(f"{player.id} cannot cast {obj.name} now")
            # RULE 716.2b: an Adventure spell half must be recognized while
            # ``obj.card`` is still the front (creature) face, before the
            # switch below — resolution needs to know to exile-and-restore
            # rather than send it to the graveyard.
            is_adventure_cast = face == "back" and obj.card.is_adventure
            alt = self._face_card(obj, face)
            snapshot = self.rules.snapshot_face(obj)
            self.rules.switch_to_face(obj, alt)
            obj.prototyped = face == "prototype"
            obj.overloaded = face == "overload"
            obj.cleaved = face == "cleave"
            try:
                result = self._cast_current_face(
                    player, obj, targets, x, mode=mode, kicked=kicked, kicker_x=kicker_x, buyback=buyback,
                    target_groups=target_groups, free=free, alt_cost=alt_cost, mutate=mutate,
                    transformed_cast_face=face if face in ("overload", "cleave") else None, mutate_under=mutate_under, bargained=bargained, entwine=entwine, blitz=blitz, evoke=evoke, warp=warp, surge=surge, exile_discount=exile_discount,
                    sacrifice_choice=sacrifice_choice, sacrifice_choices=sacrifice_choices, graveyard_sacrifice_choice=graveyard_sacrifice_choice, graveyard_exile_choices=graveyard_exile_choices, discard_choices=discard_choices, help_pay=help_pay,
                    pay_additional=pay_additional, teamwork=teamwork, teamwork_choices=teamwork_choices, tap_choices=tap_choices, hand_card_choices=hand_card_choices, counter_choices=counter_choices, chosen_type=chosen_type,
                )
            except Exception:
                obj.prototyped = False
                obj.overloaded = False
                obj.cleaved = False
                self.rules.restore_face(obj, snapshot)
                raise
            if is_adventure_cast:
                obj.adventure_snapshot = snapshot
            return result
        # The mode is chosen before costs are paid (RULE 601.2b), but a
        # conditional modal header can depend on the *announced* Kicker.
        # Keep that prospective value only for this validation/resolution
        # window; the successful cast later persists `kicker_count` normally.
        obj._announced_damage_divisions = damage_divisions
        obj._modal_announced_kicked = kicked
        obj._modal_announced_teamwork = teamwork
        # Snapshot non-cost conditional modal headers at the choice point.
        # In particular, "as you cast" reads the pre-cast battlefield, not
        # whatever it looks like when the spell eventually resolves.
        obj._modal_override_condition_met = self._modal_override_active(obj)
        try:
            result = self._cast_current_face(
                player, obj, targets, x, mode=mode, kicked=kicked, kicker_x=kicker_x, buyback=buyback,
                target_groups=target_groups, free=free, alt_cost=alt_cost, mutate=mutate,
                mutate_under=mutate_under, bargained=bargained, entwine=entwine, blitz=blitz, evoke=evoke, warp=warp, surge=surge, exile_discount=exile_discount,
                sacrifice_choice=sacrifice_choice, sacrifice_choices=sacrifice_choices, graveyard_sacrifice_choice=graveyard_sacrifice_choice, graveyard_exile_choices=graveyard_exile_choices, discard_choices=discard_choices, help_pay=help_pay,
                pay_additional=pay_additional, teamwork=teamwork, teamwork_choices=teamwork_choices, tap_choices=tap_choices, hand_card_choices=hand_card_choices, counter_choices=counter_choices, chosen_type=chosen_type,
            )
            # RULE 611.3a: a keyword the spell carries only on the stack (split second, lifelink) is read by the next
            # priority holder, so derive it as the cast completes rather than at some later pass.
            self.recompute_continuous_effects()
            return result
        finally:
            if hasattr(obj, "_announced_division_effects"):
                delattr(obj, "_announced_division_effects")
            delattr(obj, "_announced_damage_divisions")
            delattr(obj, "_modal_announced_kicked")
            delattr(obj, "_modal_announced_teamwork")
            delattr(obj, "_modal_override_condition_met")

    def _modal_override_active(self, obj: GameObject) -> bool:
        """Evaluate the closed conditional-modal vocabulary at choice time."""
        override = getattr(obj, "spell_modes_override", None) or {}
        condition = override.get("condition")
        if isinstance(condition, str):  # compatibility with pre-PAR-55 fixtures
            condition = {"kind": condition}
        if not isinstance(condition, dict):
            return False
        kind = condition.get("kind")
        if kind == "kicked":
            return bool(kicker_costs.kicked_count(getattr(obj, "_modal_announced_kicked", obj.kicker_count)))
        if kind == "additional_cost_paid":
            return bool(getattr(obj, "additional_cost_paid", False))
        if kind == "teamwork_paid":
            return bool(getattr(obj, "_modal_announced_teamwork", getattr(obj, "teamwork_paid", False)))
        if hasattr(obj, "_modal_override_condition_met"):
            return bool(obj._modal_override_condition_met)
        player = next((p for p in self.state.players if p.id == obj.controller_id), None)
        if player is None:
            return False
        if kind == "controls_subtype_as_cast":
            subtype = str(condition.get("subtype", "")).lower()
            return bool(subtype) and any(
                o.controller_id == player.id and o.has_subtype(subtype)
                for o in self.state.battlefield
            )
        if kind == "controls_commander_as_cast":
            return any(o.controller_id == player.id and o.is_commander for o in self.state.battlefield)
        if kind == "controls_card_types_as_cast":
            # RULE 700.2 + 601.2b: the modes are chosen as the spell is cast, so the board is read now. Each named
            # type needs a permanent of its own that this player controls (one permanent may carry both types).
            wanted = [str(t).lower() for t in condition.get("types", [])]
            mine = [continuous.card_types_of(o) for o in self.state.battlefield if o.controller_id == player.id]
            return bool(wanted) and all(any(t in types for types in mine) for t in wanted)
        if kind == "card_types_in_graveyard_at_least":
            types: set[str] = set()
            for card in player.graveyard:
                types |= continuous.card_types_of(card)  # RULE 205.2a: no supertypes
            return len(types) >= int(condition.get("amount", 0))
        if kind == "life_total_exactly":
            return player.life == int(condition.get("amount", -1))
        if kind == "descended_this_turn":
            return player.id in (getattr(self.state, "permanent_card_to_graveyard_this_turn", set()) or set())
        return False

    def _modal_choice_config(self, obj: GameObject) -> tuple[int, bool]:
        """Return the active exact/minimum count for a modal spell."""
        choose = int(getattr(obj, "spell_modes_choose", 1))
        at_least = bool(getattr(obj, "spell_modes_at_least", False))
        override = getattr(obj, "spell_modes_override", None) or {}
        if self._modal_override_active(obj):
            choose = int(override.get("choose", choose))
            at_least = bool(override.get("at_least", False))
        return choose, at_least
    def _effects_for_mode(self, obj: GameObject, mode: Any) -> list[Any]:
        """The `GameEffect`s a modal spell's chosen ``mode`` resolves with.

        ``mode`` is an index into ``obj.spell_modes`` (only when
        ``obj.spell_modes_choose == 1``), the literal ``"both"`` (RULE
        700.2e — both modes' effects, in printed order), or a list/tuple of
        distinct indices: exactly ``obj.spell_modes_choose`` of them (RULE
        700.2 "choose *N*", ``N>=2``), or at least that many when
        ``obj.spell_modes_at_least`` (RULE 700.2 "choose *N* or more —",
        ``N>=1``) — `_modal_cast_actions` offers one action per legal
        combination either way. Combined effects always run in *printed*
        order, not the order given in ``mode``. Raises for an out-of-range/
        wrong-length/duplicate index, or a "both" not actually offered
        (`obj` has no ``spell_modes`` at all, or isn't
        ``spell_modes_or_both``, or doesn't have exactly the two modes RULE
        700.2e's "or both" implies).
        """
        modes = list(getattr(obj, "spell_modes", None) or [])
        choose, at_least = self._modal_choice_config(obj)
        repeatable = getattr(obj, "spell_modes_repeatable", False)
        if mode == "both":
            # RULE 700.2e gives both modes away for free (and only ever on a
            # two-mode block); RULE 702.42a's Entwine sells "choose *all*"
            # for its own additional cost — whether that cost is actually
            # being paid is checked by `_cast_current_face`, not here.
            or_both = getattr(obj, "spell_modes_or_both", False) and len(modes) == 2
            if not or_both and self._entwine_cost(obj) is None:
                raise ValueError(f"{obj.name} has no 'choose both' mode")
            effects: list[Any] = []
            for entry in modes:
                effects.extend(entry["effects"])
            return effects
        if isinstance(mode, (list, tuple)):
            indices = list(mode)
            budget = getattr(obj, "spell_mode_budget", None)
            if budget is not None:
                # RULE 700.2i: any number of modes whose summed pawprints stay within the printed budget; RULE 700.2d
                # the same mode may repeat. At least one mode, or the spell would do nothing.
                count_ok = bool(indices) and self._pawprints_within_budget(obj, indices)
            else:
                count_ok = len(indices) >= choose if at_least else len(indices) == choose
            valid = (
                count_ok
                and (repeatable or len(set(indices)) == len(indices))
                and all(isinstance(i, int) and 0 <= i < len(modes) for i in indices)
            )
            if not valid:
                raise ValueError(f"{obj.name}: invalid mode combination {mode!r}")
            effects = []
            for i in sorted(indices):
                effects.extend(modes[i]["effects"])
            return effects
        if (choose != 1 or not isinstance(mode, int) or not (0 <= mode < len(modes))
                or getattr(obj, "spell_mode_budget", None) is not None):  # RULE 700.2i: a budget takes a list of picks
            raise ValueError(f"{obj.name}: invalid mode {mode!r}")
        return list(modes[mode]["effects"])
    @staticmethod
    def _pawprints_within_budget(obj: GameObject, indices: list[Any]) -> bool:
        """RULE 700.2i: whether the chosen modes' {P} counts sum to at most ``obj.spell_mode_budget``. An index outside
        the printed modes is simply not within budget (the caller's range check reports it)."""
        modes = list(getattr(obj, "spell_modes", None) or [])
        budget = getattr(obj, "spell_mode_budget", None)
        if budget is None or not all(isinstance(i, int) and 0 <= i < len(modes) for i in indices):
            return False
        return sum(int(modes[i].get("pawprints", 1)) for i in indices) <= budget

    def _mode_description(self, obj: GameObject, mode: Any) -> str:
        """A modal spell's chosen ``mode`` as UI label text."""
        modes = list(getattr(obj, "spell_modes", None) or [])
        if mode == "both":
            return " + ".join(entry.get("description", "") for entry in modes)
        if isinstance(mode, (list, tuple)):
            return " + ".join(
                modes[i].get("description", "") for i in sorted(mode) if 0 <= i < len(modes)
            )
        if isinstance(mode, int) and 0 <= mode < len(modes):
            return modes[mode].get("description", "")
        return ""
    @contextmanager
    def _mode_effects_applied(self, obj: GameObject, mode: Optional[Any], *, alt_cost: bool = False):
        """Temporarily point ``obj.spell_effects`` at a modal spell's chosen
        mode(s) (RULE 601.2b: the mode is chosen before targets/costs).

        `has_legal_targets`/`RulesEngine._effects_for_spell` both read
        ``obj.spell_effects`` — swapping it here (and restoring it on exit,
        success or failure) means neither needs to know modes exist at all,
        the same "no top-level change needed" trick `switch_to_face` uses
        for a second castable face. A no-op for a non-modal ``obj``
        (``spell_modes`` unset/empty).
        """
        modes = getattr(obj, "spell_modes", None)
        awaken = obj.parametric_keywords.get("awaken") if alt_cost else None
        if not modes and not awaken:
            yield
            return
        if modes and mode is None:
            raise ValueError(f"{obj.name} requires a mode choice (RULE 601.2b)")
        previous = list(getattr(obj, "spell_effects", None) or [])
        selected = self._effects_for_mode(obj, mode) if modes else list(previous)
        if awaken:
            from ..effects.awaken import AwakenEffect

            selected.append(AwakenEffect(count=awaken["n"], source=obj))
        obj.spell_effects = selected
        try:
            yield
        finally:
            obj.spell_effects = previous
    # -- RULE 702.51 Convoke / 702.66 Delve / 702.126 Improvise (PAR-23) ----
    #
    # Three keywords that let a spell's mana cost be paid with a
    # non-mana resource — a tapped creature you control (Convoke), a card
    # exiled from your graveyard (Delve), a tapped artifact you control
    # (Improvise). Modeled as a single opt-in ``help_pay`` cast flag (the
    # same "second offered action" shape `evoke` uses), not one flag each,
    # since no cached card carries two of them. Convoke pays generic or
    # matching colored pips; delve/improvise pay only generic. Auto-minimal
    # at the real cast (tap/exile only
    # what the pool still can't cover) — a per-resource "which creatures"
    # picker is a future UI refinement, not a rules gap.

    _HELP_PAY_KEYWORDS: tuple[str, ...] = ("convoke", "delve", "improvise")

    def _help_pay_keyword(self, obj: GameObject) -> Optional[str]:
        """Which of Convoke/Delve/Improvise ``obj`` has printed (or ``None``)."""
        for kw in self._HELP_PAY_KEYWORDS:
            if combat.has(obj, kw):
                return kw
        granted = continuous.granted_help_pay_keyword(self.state, obj)  # Inspiring Statuary
        if granted is None:  # RULE 702.126a: "the next spell you cast this turn has improvise" (one-shot, Archway of Innovation)
            for grant in self.state.next_spell_flash_grants:
                if grant.get("help_pay_keyword") and continuous.next_spell_flash_grant_matches(
                        self.state, grant, obj.controller_id, obj):
                    granted = grant["help_pay_keyword"]
                    break
        return granted if granted in self._HELP_PAY_KEYWORDS else None

    def _cast_help_pool(self, player: Player, obj: GameObject) -> list[GameObject]:
        """The resources available to help pay ``obj``'s generic cost, in the
        order they'd be spent: untapped creatures (Convoke) / untapped
        artifacts (Improvise) you control, or cards in your graveyard
        (Delve)."""
        kw = self._help_pay_keyword(obj)
        if kw == "convoke":
            return [
                o for o in self.state.battlefield
                if o.controller_id == player.id and o.is_creature
                and not o.tapped and o is not obj
            ]
        if kw == "improvise":
            return [
                o for o in self.state.battlefield
                if o.controller_id == player.id and combat._is_artifact(o) and not o.tapped
            ]
        if kw == "delve":
            return list(player.graveyard)
        return []

    @staticmethod
    def _generic_of(cost: "ManaCost") -> int:
        from ...models.mana.mana_cost import GENERIC, VARIABLE

        # RULE 107.3f / 601.2f: an announced {X} is generic mana of the total cost, so help pays it too.
        return sum(s.amount for s in cost.symbols if s.kind in (GENERIC, VARIABLE))

    def _consume_cast_help(
        self, player: Player, obj: GameObject, cost: "ManaCost"
    ) -> "ManaCost":
        """Spend the *minimum* number of help resources (RULE 702.51/702.66/
        702.126) needed for ``player``'s pool to be able to pay ``cost``,
        returning the reduced cost. Called from the real cast path only —
        `can_cast`/previews use `_cast_help_capacity` for the best case."""
        if self._help_pay_keyword(obj) == "convoke":
            remaining, helpers = self._convoke_payment_plan(player, obj, cost)
            for creature in helpers:
                self.rules.set_tapped(creature, True, tapper_id=player.id)
                obj.convoker_visits.append((creature.instance_id, creature.zone_incarnation))
                obj.convoker_creature_types |= set(continuous.derived_subtype_words(creature))  # RULE 608.2h snapshot
            return remaining
        pool = iter(self._cast_help_pool(player, obj))
        # RULE 601.2h / 603.2c: paying the cost is one action, so every card delve
        # exiles is one "cards are put into exile" event (Rakshasa Vizier's ruling).
        with self.state.simultaneous():
            while self._generic_of(cost) > 0 and not player.mana_pool.can_pay(cost):
                res = next(pool, None)
                if res is None:
                    break
                if res.zone == Zone.GRAVEYARD:
                    self.rules.exile(res)  # RULE 702.66: "Each card you exile … pays for {1}."
                    # RULE 607.2q: Delve's exiles belong to the spell's ensuing
                    # stack visit; resolving it transfers the link to the permanent.
                    self.state.track_exiled_with(obj, res, obj.zone_incarnation + 1)
                else:
                    self.rules.set_tapped(res, True)  # RULE 702.51c/702.126b
                cost = cost.reduce_generic(1)
        return cost

    def _cast_help_capacity(self, player: Player, obj: GameObject, cost: "ManaCost") -> "ManaCost":
        """``cost`` with its generic lowered by the *most* the available help
        resources could pay (the offer-time upper bound — `can_cast` and
        `_cast_action`'s displayed cost use this)."""
        if self._help_pay_keyword(obj) == "convoke":
            return self._convoke_payment_plan(player, obj, cost)[0]
        return cost.reduce_generic(min(self._generic_of(cost), len(self._cast_help_pool(player, obj))))

    def _convoke_payment_plan(self, player: Player, obj: GameObject, cost: "ManaCost"):
        from ..convoke_payment import plan_convoke

        # The remaining mana uses the same permissions as ordinary casting.
        wildcard = (self.state.mana_wildcard_permission.get(obj.instance_id)
                    or linked_exile.mana_wildcard(self.state, player, obj)
                    or continuous.standing_mana_wildcard(self.state, player, obj))
        def can_pay(remaining):
            return player.mana_pool.can_pay(
                remaining, life_available=player.life - getattr(obj, "_cast_pip_life_cost", 0),
                allows_restriction=restriction_predicate_for_cast(obj, has_x=cost.has_variable),
                wildcard=wildcard,
                require_source_kind=getattr(obj, "mana_source_kind_restriction", None),
                extra_life_color=continuous.life_for_mana_pip_color(self.state, player),
            )
        return plan_convoke(cost, self._cast_help_pool(player, obj), can_pay)

    def _auto_tap_for_cast_if_needed(
        self,
        player: Player,
        obj: GameObject,
        x: int,
        face: str = "front",
        mode: Optional[Any] = None,
        kicked: int = 0,
        kicker_x: int = 0,
        buyback: bool = False,
        free: bool = False,
        alt_cost: bool = False,
        mutate: bool = False,
        bargained: bool = False,
        entwine: bool = False,
        blitz: Optional[int] = None,
        evoke: bool = False,
        warp: bool = False,
        surge: bool = False,
        exile_discount: int = 0,
        sacrifice_choice: Optional[int] = None,
        graveyard_sacrifice_choice: Optional[int] = None,
        discard_choices: Optional[list[int]] = None,
        targets: Optional[list[Any]] = None,
        help_pay: bool = False,
        pay_additional: bool = False,
        teamwork: bool = False,
        teamwork_choices: Optional[list[int]] = None,
        tap_choices: Optional[list[int]] = None,
    ) -> None:
        """"Automatisches Tappen": best-effort, silent mana top-up right
        before a real cast attempt — only when ``obj`` would already be
        castable except for the real pool falling short (`can_cast`'s
        ``assume_mana_available`` probe both proves everything *else* about
        the cast is legal right now, and confirms this isn't already a
        no-mana alternative cost, before a single mana source is touched).
        Uses `auto_tap_for`/`game/mana_potential.py`'s `find_tap_plan`,
        which never spends a sacrifice- or hand-exile-cost source (a
        Treasure, a Spirit Guide) — only plain tap (± life) sources,
        exactly what a player would expect "just tap what's needed" to
        mean. A `ValueError` (no plan found even among those) is swallowed
        here — the real `can_cast` check right after this call then fails
        normally, with its usual error message, unchanged from before this
        existed.

        ``face`` (MEC-13) is threaded through to `can_cast`/`effective_
        cast_cost` so this also runs for a `face="face_down"` cast — RULE
        702.37a's flat {3} morph/disguise cost, which `effective_cast_cost`
        already resolves correctly via `_face_card` (it doesn't need
        ``obj`` to already be turned face down to compute it); the
        `cast_spell` `face_down` branch calls this *before* the actual
        face-down swap for exactly that reason.

        ``kicker_x`` (MEC-13, PAR-7 — Emblazoned Golem-shaped) was missing
        here entirely before this fix: `_cast_current_face` calls this with
        every *other* real cast parameter (``x``, ``kicked``, …) but had
        never threaded a caller-announced Kicker-{X} through, so a Kicker
        spell whose own cost is variable always auto-tapped for
        ``kicker_x=0`` regardless of what was actually announced —
        silently under-tapping (or auto-tapping just fine for a value that
        then failed the real, correctly-costed `can_cast` right after).
        Zeroed under `_kicker_x_distinct_colors` exactly as `effective_
        cast_cost` itself zeroes it, since that portion is paid separately
        (`ManaPool.pay_distinct_colors`), never through auto-tap.
        """
        if ((free or alt_cost) and not replicate_mechanic.has_added_cost(obj)) or self.can_cast(
            player, obj, x, face=face, mode=mode, kicked=kicked, kicker_x=kicker_x, buyback=buyback, free=free,
            alt_cost=alt_cost, mutate=mutate, bargained=bargained, entwine=entwine, blitz=blitz, evoke=evoke, warp=warp, surge=surge, exile_discount=exile_discount,
            sacrifice_choice=sacrifice_choice, graveyard_sacrifice_choice=graveyard_sacrifice_choice, discard_choices=discard_choices,
            targets=targets, help_pay=help_pay, pay_additional=pay_additional,
            teamwork=teamwork, teamwork_choices=teamwork_choices, tap_choices=tap_choices,
        ):
            return
        if not self.can_cast(
            player, obj, x, face=face, mode=mode, kicked=kicked, kicker_x=kicker_x, buyback=buyback, free=free,
            alt_cost=alt_cost, mutate=mutate, bargained=bargained, entwine=entwine, blitz=blitz, evoke=evoke, warp=warp, surge=surge, exile_discount=exile_discount,
            sacrifice_choice=sacrifice_choice, graveyard_sacrifice_choice=graveyard_sacrifice_choice, discard_choices=discard_choices,
            targets=targets, assume_mana_available=True, help_pay=help_pay, pay_additional=pay_additional,
            teamwork=teamwork, teamwork_choices=teamwork_choices, tap_choices=tap_choices,
        ):
            return  # illegal for a reason other than mana — never auto-tap
        cost = self.effective_cast_cost(
            player, obj, x, face=face, mode=mode, kicked=kicked, kicker_x=kicker_x, buyback=buyback, mutate=mutate,
            entwine=entwine, blitz=blitz, evoke=evoke, warp=warp, surge=surge, exile_discount=exile_discount, targets=targets, help_pay=help_pay,
            pay_additional=pay_additional, tap_choices=tap_choices, bargained=bargained,
        )
        reserved = []
        additional = getattr(obj, "additional_cast_cost", None)
        if pay_additional and additional and additional.tap_others and additional.tap_others[1] == "conspire":
            count, subtype = additional.tap_others
            chosen = self._resolve_tap_others(player, obj, count, subtype, tap_choices) or []
            reserved = [creature.instance_id for creature in chosen]
        if obj in player.graveyard and self._graveyard_cast_keyword(obj) == "harmonize":
            creature = harmonize.selection(self, player, tap_choices)
            if creature is not None:
                reserved.append(creature.instance_id)
        try:
            self.auto_tap_for(player, cost=cost, reserved_ids=reserved,
                              require_source_kind=getattr(obj, "mana_source_kind_restriction", None))
        except ValueError:
            pass
    def _cast_current_face(
        self,
        player: Player,
        obj: GameObject,
        targets: Optional[list[Any]],
        x: int,
        mode: Optional[Any] = None,
        kicked: int = 0,
        kicker_x: int = 0,
        buyback: bool = False,
        target_groups: Optional[list[list[Any]]] = None,
        free: bool = False,
        alt_cost: bool = False,
        mutate: bool = False,
        mutate_under: bool = False,
        bargained: bool = False,
        entwine: bool = False,
        blitz: Optional[int] = None,
        evoke: bool = False,
        warp: bool = False,
        surge: bool = False,
        exile_discount: int = 0,
        sacrifice_choice: Optional[int] = None,
        sacrifice_choices: Optional[list[int]] = None,
        graveyard_sacrifice_choice: Optional[int] = None,
        graveyard_exile_choices: Optional[list[int]] = None,
        discard_choices: Optional[list[int]] = None,
        help_pay: bool = False,
        bestow: bool = False,
        pay_additional: bool = False,
        teamwork: bool = False,
        teamwork_choices: Optional[list[int]] = None,
        tap_choices: Optional[list[int]] = None,
        transformed_cast_face: Optional[str] = None,
        hand_card_choices: Optional[list[int]] = None,
        counter_choices: Optional[list[int]] = None,
        chosen_type: Optional[str] = None,
    ):
        """The common cast body, reading whatever `obj.card` currently is.

        ``free=True`` (RULE 601.2f-adjacent condition-gated free-cast
        alternative cost — see `can_cast`) skips mana payment entirely via
        `RulesEngine.cast_without_paying`, instead of the ordinary
        `RulesEngine.cast_spell` mana-cost path. ``alt_cost=True`` (RULE
        118.9, MEC-15) does the same, then pays `GameObject.alt_cast_cost`
        (`_pay_alt_cast_cost`) instead of nothing. ``bestow=True`` (RULE
        702.103) pays the Bestow cost (`_bestow_cost`) instead of the mana
        cost — an ordinary paid cast with a substituted cost; ``obj`` is
        already reshaped to a bestowed Aura spell by the `cast_spell`
        branch that got here (`RulesEngine._begin_bestow`).
        """
        if mode == "both" and not getattr(obj, "spell_modes_or_both", False):
            # RULE 702.42a: on an ordinary "choose one" block, "choose all"
            # exists only as Entwine's paid upgrade — never for free. (A
            # RULE 700.2e ``or_both`` block hands it over unpriced, hence
            # the guard only on the other branch.)
            if not entwine or self._entwine_cost(obj) is None:
                raise ValueError(f"{obj.name}: 'both' requires paying the entwine cost")
        with self._mode_effects_applied(obj, mode, alt_cost=alt_cost):
            escalate_count = self._escalate_tap_count(obj, mode)
            additional = getattr(obj, "additional_cast_cost", None)
            bargain_pick = None
            if bargained and sacrifice_choices is not None and additional is None:
                # RULE 702.166a/b, 601.2b: the single permanent a bargained cast sacrifices is the caster's pick.
                if len(sacrifice_choices) != 1 or self._bargain_candidate(player, sacrifice_choices[0]) is None:
                    raise ValueError("Choose one artifact, enchantment or token you control to sacrifice for Bargain")
                bargain_pick, sacrifice_choices = sacrifice_choices[0], None
            keyword_extras = self._keyword_additional_costs(obj, kicked, buyback, entwine)
            for extra in keyword_extras:
                # BUG-105 / RULE 601.2b: the non-mana part of a paid kicker or buyback is part of this cast's additional
                # cost, so its picks are validated and paid with the printed one.
                additional = keyword_costs.add_additional_costs(additional, extra)
            pay_additional = pay_additional or bool(keyword_extras)
            reveal_cost = additional.either_alt if additional and additional.either_alt and pay_additional else additional
            reveal_pick = None
            jump_start_pick = None
            if obj in player.graveyard and self._graveyard_cast_keyword(obj) == "jump_start":
                printed_count = additional.discard if additional and additional.discard > 0 else 0
                selected = self._resolve_discard_cost(player, printed_count + 1, discard_choices)
                if selected is None:
                    raise ValueError("Choose a card to discard for jump-start")
                jump_start_pick = selected[-1]
                discard_choices = [card.instance_id for card in selected[:-1]] or None
            if reveal_cost and reveal_cost.reveal_from_hand and (pay_additional or not getattr(obj, "additional_cast_cost_optional", False)):
                options = self._cast_reveal_candidates(player, obj, reveal_cost.reveal_from_hand)
                if hand_card_choices is None:
                    reveal_pick = next(iter(options), None)
                elif len(hand_card_choices) == 1:
                    reveal_pick = next((card for card in options if card.instance_id == hand_card_choices[0]), None)
                if reveal_pick is None:
                    raise ValueError("Choose one eligible card in hand to reveal")
            elif hand_card_choices is not None and not (
                    additional is not None
                    and (additional.put_opponent_exile_to_graveyard or additional.exile_hand_cards == SACRIFICE_COUNT_ANY
                         or additional.behold_count)
                    and (pay_additional or not getattr(obj, "additional_cast_cost_optional", False))):
                raise ValueError("This cast does not require revealing a card")
            escalate_choices = (None if not escalate_count and additional is not None
                                and additional.tap_others else tap_choices)
            harmonizing = obj in player.graveyard and self._graveyard_cast_keyword(obj) == "harmonize"
            harmonize_pick = harmonize.selection(self, player, tap_choices) if harmonizing else None
            if harmonizing:
                escalate_choices = None
            escalate_victims = self._resolve_pool_cost(
                self._escalate_tap_candidates(player), escalate_count, escalate_choices,
            )
            if escalate_victims is None:
                raise ValueError("Choose distinct untapped creatures for the Escalate cost")
            paying = additional is not None and (not getattr(obj, "additional_cast_cost_optional", False) or pay_additional)
            # RULE 702.196a: a beam me up cast returns one creature as part of its cost. The caller's pick rides
            # ``sacrifice_choices`` (the shared one-permanent cost picker) unless the spell's own additional cost
            # already consumes that list, in which case the beam return is auto-picked.
            beaming = blitz is None and obj in player.graveyard and self._graveyard_cast_keyword(obj) == "beam_me_up"
            own_picks = paying and bool(additional.sacrifice_count or additional.return_pick or additional.exile_creature
                                         or additional.sacrifice_filter)
            if (paying and additional.sacrifice and not own_picks and not beaming and sacrifice_choice is None
                    and sacrifice_choices is not None and additional.sacrifice not in (SACRIFICE_SELF, SACRIFICE_ENCHANTED)
                    and not additional.sacrifice_also and additional.either_alt is None):
                # RULE 601.2b: a plain "sacrifice a <type>" additional cost has one permanent to pick; a cast offer
                # lists the pool as `sacrifice_count_cost`, so its single answer arrives as ``sacrifice_choices``.
                if len(sacrifice_choices) != 1:
                    raise ValueError("Choose exactly one permanent to sacrifice for the additional cost")
                sacrifice_choice, sacrifice_choices = sacrifice_choices[0], None
            beam_choices = sacrifice_choices if beaming and not own_picks else None
            beam_return = self._beam_me_up_return_selection(player, obj, beam_choices) if beaming else None
            if beaming and beam_return is None:
                raise ValueError("Choose a legal creature to return for the beam me up cost")
            if paying and additional.exile_creature and self._cast_exile_creature_selection(
                    player, sacrifice_choices) is None:
                raise ValueError("Choose a creature you control to exile for the additional cost")
            if paying and additional.tap_others and additional.tap_others[0] == SACRIFICE_COUNT_ANY and self._any_number_pick(
                    self._tap_others_pool(player, obj, additional.tap_others[1]), tap_choices) is None:
                raise ValueError("Choose distinct untapped permanents you control to tap for the additional cost")
            if paying and additional.exile_hand_cards == SACRIFICE_COUNT_ANY and self._any_number_pick(
                    self._cast_hand_exile_pool(player, obj, additional), hand_card_choices) is None:
                raise ValueError("Choose distinct cards in hand to exile for the additional cost")
            if paying and additional.remove_counters and additional.remove_counters[1] == REMOVE_COUNTERS_ANY and not (
                    self._cast_counter_removal_valid(player, additional, counter_choices)):
                raise ValueError("Choose counters on permanents you control to remove for the additional cost")
            if counter_choices is not None and not (paying and additional.remove_counters):
                raise ValueError("No counter removal cost applies to this cast")
            if paying and additional.put_opponent_exile_to_graveyard and self._resolve_pool_cost(
                    self._opponent_exile_pool(player), 1, hand_card_choices) is None:
                raise ValueError("Choose a card an opponent owns in exile for the additional cost")
            if paying and additional.behold_count and self._cast_behold_selection(
                    player, obj, additional.behold_count, hand_card_choices) is None:
                raise ValueError("Choose distinct objects of the required type to behold for the additional cost")
            if paying and additional.sacrifice_filter and self._resolve_pool_cost(
                    self._cast_sacrifice_filter_pool(player, additional), 1, sacrifice_choices) is None:
                raise ValueError("Choose a permanent that fits the sacrifice cost")
            if chosen_type is not None and not (paying and additional.choose_creature_type):
                raise ValueError("No creature type is chosen for this cast")
            if paying and additional.choose_creature_type:
                self._announced_creature_type(player, chosen_type)  # RULE 601.2b: refuse an unknown type before paying
            if sacrifice_choices is not None and not (beaming and not own_picks) and (
                not paying or not (additional.sacrifice_count or additional.return_pick or additional.exile_creature
                                   or additional.sacrifice_filter)
            ):
                raise ValueError("No multiple-sacrifice cost applies to this cast")
            if paying and additional.return_pick and self._cast_return_selection(
                    player, obj, additional, sacrifice_choices, x=x) is None:
                raise ValueError("Choose a legal permanent to return for the additional cost")
            if paying and additional.sacrifice_count and self._cast_sacrifice_selection(
                    player, obj, additional, x, sacrifice_choices) is None:
                raise ValueError("Choose the required number of distinct creatures to sacrifice")
            obj.sacrificed_cost_count = 0
            exile_sources = self._cast_exile_cost_sources(player, obj, additional, paying, pay_additional, blitz, x, alt_cost=alt_cost)
            squad = obj.parametric_keywords.get("squad", {})
            squad_count = kicker_costs.kicked_count(kicked)
            squad_discard = squad_count * squad.get("discard", 0)
            squad_discards = []
            if squad_discard:
                squad_discards = self._resolve_discard_cost(player, squad_discard, discard_choices, exclude=obj)
                if squad_discards is None:
                    raise ValueError("Choose distinct cards to discard for Squad")
                discard_choices = None
            if squad_count and squad.get("exile"):
                exile_sources.insert(0, ("squad", squad_count * squad["exile"], None))
            if graveyard_exile_choices is not None and not exile_sources:
                raise ValueError("No graveyard exile cost applies to this cast")
            graveyard_exile_paid: dict[str, list] = {}
            forage_paid = None
            exile_picks = self.rules._split_exile_picks(player, exile_sources, graveyard_exile_choices)
            for index, (kind, count, filter_word) in enumerate(exile_sources):
                claimed = [v for earlier in graveyard_exile_paid.values() for v in earlier]
                if kind in EVIDENCE_EXILE_SOURCES:
                    # RULE 701.59a, 601.2h: any number of other graveyard cards with total mana value ``count`` or more;
                    # the spell being cast is never one of them, nor a card an earlier exile cost claimed.
                    victims = self.rules._evidence_selection(player, count, exile_picks[index], exclude=obj, claimed=claimed)
                    if victims is None:
                        raise ValueError(f"Choose other cards from your graveyard with a total mana value of at least {count}")
                elif kind == FORAGE_EXILE_SOURCE:
                    # RULE 701.61a, 601.2h: one Food to sacrifice or three other graveyard cards; the spell never pays.
                    pick = exile_picks[index]
                    if pick is None:
                        forage_paid, victims = (None, None), []
                    else:
                        forage_paid = self.rules._forage_selection(
                            player, pick[0] if len(pick) == 1 else None, pick if len(pick) != 1 else None,
                            exclude=obj, claimed=claimed)
                        if forage_paid is None:
                            raise ValueError("Choose a Food to sacrifice or three other cards from your graveyard to forage")
                        victims = list(forage_paid[1])
                else:
                    victims = self._resolve_graveyard_cast_exile(
                        player, obj, count, exile_picks[index], filter_word, exclude=claimed,
                    )
                    if victims is None:
                        raise ValueError("Choose distinct other cards from your graveyard to pay the exile cost")
                graveyard_exile_paid[kind] = victims
            graveyard_exile_victims = graveyard_exile_paid.get("grant", [])
            obj.alt_evidence_victims = graveyard_exile_paid.get(ALT_EVIDENCE_EXILE_SOURCE)  # read by `_pay_alt_cast_cost`
            # RULE 601.2c/601.2b ordering: X is announced *before* targets
            # are chosen, so a target requirement whose own bound reads {X}
            # ("target permanent with mana value X or less" — March of
            # Otherworldly Light, MEC-43; "up to X target creatures" —
            # March of Swirling Mist, MEC-42) needs it stamped here already,
            # not only after `cast_spell` commits for real below (`targeting.
            # legal_targets`'s own ``"x"``/``"-x"`` sentinel resolution reads
            # this same field). Harmless to stamp early: the real cast path
            # re-stamps the identical value once resolved.
            obj.x_paid = x
            # RULE 702.103: a bestowed cast reads its cost off ``face=
            # "bestow"`` in `can_cast`/`effective_cast_cost` (``obj`` has no
            # ``face`` param of its own to carry down here) — every other
            # cast keeps the default "front".
            bestow_face = "bestow" if bestow else transformed_cast_face or "front"
            self._auto_tap_for_cast_if_needed(
                player, obj, x, face=bestow_face, mode=mode, kicked=kicked, kicker_x=kicker_x, buyback=buyback, free=free,
                alt_cost=alt_cost, mutate=mutate, bargained=bargained, entwine=entwine, blitz=blitz, evoke=evoke, warp=warp, surge=surge, exile_discount=exile_discount,
                sacrifice_choice=sacrifice_choice, graveyard_sacrifice_choice=graveyard_sacrifice_choice, discard_choices=discard_choices,
                targets=targets, help_pay=help_pay, pay_additional=pay_additional,
                teamwork=teamwork, teamwork_choices=teamwork_choices, tap_choices=tap_choices,
            )
            if not self.can_cast(
                player, obj, x, face=bestow_face, mode=mode, kicked=kicked, kicker_x=kicker_x, buyback=buyback, free=free,
                alt_cost=alt_cost, mutate=mutate, bargained=bargained, entwine=entwine, blitz=blitz, evoke=evoke, warp=warp, surge=surge, exile_discount=exile_discount,
                sacrifice_choice=sacrifice_choice, graveyard_sacrifice_choice=graveyard_sacrifice_choice, discard_choices=discard_choices,
                targets=targets, help_pay=help_pay, pay_additional=pay_additional,
                teamwork=teamwork, teamwork_choices=teamwork_choices, tap_choices=tap_choices,
            ):
                raise ValueError(f"{player.id} cannot cast {obj.name} now")
            # RULE 601.2c: a spell that requires a target can't be cast unless
            # a legal target is available — the same check that locks the offer.
            if not self.has_legal_targets(player, obj):
                raise ValueError(f"{obj.name} has no legal target")
            # RULE 115.1: a spell announcing 2+ requirements needs its flat,
            # in-printed-order picks split per targeting effect, or every
            # effect would read the same first target ("target creature you
            # control gets +1/+2 …. It fights target creature you don't
            # control." would pump and fight the same creature). A caller
            # that can *decline* an optional requirement must still send
            # explicit groups — `partition_targets` returns None rather than
            # guess which slot was skipped.
            # PAR-130: a "for each opponent, … target `<X>` that player
            # controls" requirement was offered as one round per player;
            # validate those picks and merge them back per requirement.
            # MEC-118: an empty slot per "of an opponent's choice" requirement; the opponent fills it once the spell
            # is on the stack (`RulesEngine._begin_opponent_targets`).
            target_groups = with_chooser_slots(spell_target_specs(obj), targets, target_groups)
            target_groups = per_player_groups(self.state, player.id, obj, targets, target_groups)
            if target_groups is None:
                target_groups = partition_targets(spell_target_specs(obj), targets)
            validate_that_player_groups(spell_target_specs(obj), target_groups, obj.name)
            # RULE 115.3 / 109.5: a requirement worded "other"/"another" (``distinct_from_others``) never repeats a pick
            # of an earlier requirement of the same spell (Arm the Cathars' "up to one other target creature").
            _announced_specs = spell_target_specs(obj)
            if target_groups and len(target_groups) == len(_announced_specs):
                _taken: set[Any] = set()
                for _spec, _picks in zip(_announced_specs, target_groups):
                    _ids = {getattr(p, "instance_id", getattr(p, "id", getattr(p, "stack_id", None))) for p in _picks}
                    if _spec.distinct_from_others and _ids & _taken:
                        raise ValueError("an \"other\" target repeats an earlier target of the spell")
                    _taken |= _ids
            if (getattr(self.state, "_physical_cast_validation", False)
                    or self.state.resolution_play_choice is not None
                    or (additional is not None and additional.sacrifice_count)
                    or any(spec.same_graveyard or spec.any_number or spec.group_relation or spec.shared_creature_type
                           or spec.total_power_max is not None
                           or spec.total_mana_value_max is not None
                           or (spec.frame is not None and (spec.frame.names_activated_abilities()
                                                           or spec.frame.names_triggered_abilities()))
                           # PAR-284 milestone 22 / RULE 601.2c: a structured announce-time count bounds the picks.
                           or isinstance(spec.count_selector, dict)
                           for spec in spell_target_specs(obj))):
                # Announced choices use the ordinary modal target specs
                # after the selected mode has been applied, not a targetless
                # cast_without_paying shortcut (RULE 601.2c).
                specs = spell_target_specs(obj)
                groups = target_groups or ([targets or []] if len(specs) == 1 else [])
                if len(groups) != len(specs):
                    raise ValueError("the spell's target requirements must be answered")
                for spec, picks in zip(specs, groups):
                    if spec.chooser:
                        if picks or not chooser_requirement_satisfiable(self.state, player.id, spec, obj):
                            raise ValueError("illegal targets for the spell")
                        continue
                    minimum = 0 if spec.optional else resolved_count(spec, self.state, player.id, obj)
                    maximum = spec.count_max if spec.count_max is not None else resolved_count(spec, self.state, player.id, obj)
                    options = legal_targets(self.state, player.id, spec, source=obj)
                    if spec.any_number:
                        maximum = len(options)
                    if not target_group_within_budget(spec, picks):
                        raise ValueError("targets exceed the single graveyard limit" if spec.same_graveyard else
                                         "the targets do not satisfy their required relation"
                                         if spec.group_relation or spec.shared_creature_type else
                                         "target creatures exceed the total power limit" if spec.total_power_max is not None
                                         else "target cards exceed the total mana value limit")
                    # RULE 601.2c: ability targets use stack identities, not card identities.
                    legal_ids = {option.get("instance_id", option.get("player_id", option.get("stack_id"))) for option in options}
                    picked_ids = [getattr(pick, "instance_id", getattr(pick, "id", getattr(pick, "stack_id", None))) for pick in picks]
                    if not minimum <= len(picks) <= maximum or len(set(picked_ids)) != len(picked_ids) or any(pid not in legal_ids for pid in picked_ids):
                        raise ValueError("illegal targets for the spell")
            from ..damage_division import prepare as prepare_damage_divisions
            obj._announced_division_effects = prepare_damage_divisions(
                list(getattr(obj, "spell_effects", [])), targets, target_groups,
                getattr(obj, "_announced_damage_divisions", None), self.state,
            )
            # RULE 903.8: record this command-zone cast so the next one is
            # taxed {2} more. Read *before* the cast moves the card off the
            # command zone.
            milled_group = self.state.temp_graveyard_cast_permission_groups.get(obj.instance_id, frozenset())
            from_command = obj.is_commander and obj in player.command
            # RULE 702.34a: likewise read *before* the cast moves the card
            # off the graveyard — only a Flashback cast is exiled instead of
            # going to the graveyard on resolution (Escape has no such
            # after-resolving clause).
            graveyard_keyword = (
                self._graveyard_cast_keyword(obj) if obj in player.graveyard and blitz is None else None
            )
            # Lurrus-shaped standing permission, read *before* the cast for
            # the same "off the object's current zone" reason as above — only
            # relevant when no closed-vocabulary keyword already covers it.
            targeted_graveyard_exile = (
                has_targeted_graveyard_permission(player, self.state, obj)
                and obj.owner_id == player.id
                and self.state.temp_graveyard_cast_permission_visits.get(obj.instance_id, (None, False))[1]
            )
            graveyard_grant = self._standing_graveyard_grant(player, obj)
            # RULE 122.1h: the entry-counter rider of the permission this cast uses ("if you do, it enters with a finality
            # counter on it"), read before ``obj`` leaves its zone.
            own_permission = (
                self._self_cast_permission_effect(obj, player)
                if (obj in player.graveyard or obj in player.exile) and graveyard_keyword is None
                and graveyard_grant is None and not self._other_cast_permission_applies(player, obj) else None
            )
            # RULE 601.2b: the permission's own additional cost is `GameObject.cast_permission_cost`, stamped on entry
            # (`_stamp_own_permission_cost`) and kept while the spell is on the stack.
            cast_entry_counter = (
                graveyard_grant.enters_with_counter if graveyard_grant is not None
                else own_permission.enters_with_counter if own_permission is not None else None
            )
            graveyard_payment = (
                self._graveyard_sacrifice_payment(
                    player, obj, graveyard_grant, graveyard_sacrifice_choice, sacrifice_choice, pay_additional,
                ) if graveyard_grant is not None and graveyard_grant.sacrifice_type else None
            )
            graveyard_victim = None
            # Kotis-shaped: the other graveyard cards exiled as this permission's additional cost (RULE 601.2h),
            # taken before the spell itself leaves the graveyard.

            if graveyard_payment is not None:
                printed_victim, graveyard_victim = graveyard_payment
                if printed_victim is not None:
                    sacrifice_choice = printed_victim.instance_id
            # PAR-105: a "once each turn" top-of-library grant is spent by this cast — read while the card
            # is still the top card.
            top_library_victim = None
            if bool(player.library) and obj is player.library[-1]:
                required, _ = self._top_library_sacrifice_victim(player, obj, None, graveyard_sacrifice_choice)
                if required:
                    payment = self._permission_sacrifice_payment(
                        player, obj, top_library_sacrifice_type(player, self.state, obj.card),
                        graveyard_sacrifice_choice, sacrifice_choice, pay_additional,
                        x=x, sacrifice_choices=sacrifice_choices,
                    )
                    if payment is None:
                        raise ValueError("Choose distinct permanents for each sacrifice cost")
                    printed_victim, top_library_victim = payment
                    if printed_victim is not None:
                        sacrifice_choice = printed_victim.instance_id
                    if paying and additional.sacrifice_count and sacrifice_choices is None:
                        picks = self._cast_sacrifice_selection(player, obj, additional, x, None)
                        if top_library_victim in picks:
                            available = [o.instance_id for o in self._sacrifice_count_pool(player, additional.sacrifice_count[1], obj)
                                         if o is not top_library_victim and not o.cant_be_sacrificed_this_turn]
                            sacrifice_choices = available[:len(picks)]
                record_top_library_use(player, self.state, obj.card)
            # MEC-44: RULE 601.3a — remembered once, here, since whether a
            # sorcery could have been cast depends on the board at THIS
            # moment (own main phase, empty stack, own turn), not whatever
            # it is by the time a later effect reads it ("if you cast it
            # any time a sorcery couldn't have been cast, `<downside>`.",
            # Necromancy-shaped) — legal only via some flash grant when
            # this is true, never RULE 601.3a's own default window.
            obj.cast_outside_sorcery_speed = not (
                player is self.state.active_player and self._in_main_phase() and not self.state.stack
            )
            obj.cast_during_your_main_phase = (
                player is self.state.active_player and self._in_main_phase()
            )
            # RULE 601.2h/702.194a: Teamwork's tap cost is paid here, ahead
            # of every cast-path branch below (rather than alongside the
            # other additional-cost bookkeeping further down, after `self.
            # rules.cast_spell`/`cast_without_paying` has already fired
            # `SPELL_CAST`) — PAR-68's "whenever you cast a spell using
            # teamwork" trigger (Virtual Assistant) reads `GameObject.
            # teamwork_paid` straight off that very event's own spell, so
            # the flag must already be true by the time it fires. Every
            # other additional-cost flag (kicker_count, buyback_paid,
            # bargained, …) stays where it is — nothing reads *those*
            # before resolution, so there's no ordering bug to fix there.
            # RULE 702.120: Escalate—"Tap an untapped creature you control" for each mode beyond the first (Collective Effort).
            # **Simplification:** the creatures are chosen automatically (lowest power first).
            for creature in escalate_victims:
                self.rules.set_tapped(creature, True, reason="escalate", tapper_id=player.id)
            obj.teamwork_paid = False
            if teamwork:
                selected = self._teamwork_selection(player, obj, teamwork_choices)
                if selected is None:
                    raise ValueError(f"{obj.name}: illegal Teamwork payment")
                for creature in selected:
                    # PAR-68: tag this tap so a "becomes tapped to pay a
                    # teamwork cost" trigger (Agent Maria Hill) can tell it
                    # apart from an ordinary attack/tap-ability transition.
                    self.rules.set_tapped(creature, True, reason="teamwork", tapper_id=player.id)
                obj.teamwork_paid = True
            # RULE 702.47a: reveal the announced cards without moving them from hand.
            for spliced_card in getattr(obj, "_splice_cards", []):
                self.state.reveal_card(spliced_card, player.id)
            blitz_payment = blitz_mechanic.costs_for(self.state, player, obj)[blitz].payment if blitz is not None else None
            obj.blitz_cost_paid = blitz is not None
            if free:
                if getattr(obj, "free_cast_condition", None) is None and not self.state.has_free_cast_permission(obj):
                    # A standing "once during each of your turns" free-cast grant is spent by this cast.
                    continuous.note_free_cast_permission_used(self.state, player, obj.card, obj)
                owed = self._free_cast_cost(player, obj, kicked=kicked, kicker_x=kicker_x, buyback=buyback,
                                        x=x, pay_additional=pay_additional)
                if owed is not None:
                    life_spent = player.mana_pool.pay(owed, life_available=player.life)
                    if life_spent:
                        self.rules.lose_life(player, life_spent, cause="cost")
                splice_payment = None
                if replicate_mechanic.has_added_cost(obj):
                    splice_payment = splice.pay_added_mana(self.rules, player, obj,
                        self.effective_cast_cost(player, obj, x, targets=targets))
                result = self.rules.cast_without_paying(player, obj, targets, target_groups, defer_cast_event=True)
                if splice_payment is not None:
                    splice.record_payment(result, splice_payment)
            elif transformed_cast_face:
                # RULE 702.146a / 702.162a: pay the transformed cast's alternative mana cost.
                cost = self.effective_cast_cost(player, obj, x, face=transformed_cast_face)
                result = self.rules.cast_spell(
                    player, obj, targets, x, cost=cost, target_groups=target_groups, defer_cast_event=True,
                )
            elif bestow:
                # RULE 702.103a: pay the Bestow cost in place of the mana
                # cost — otherwise an ordinary paid cast (`rules.cast_spell`
                # with an explicit ``cost``), unlike the no-mana free/
                # alt-cost paths above.
                cost = self.effective_cast_cost(player, obj, x, face="bestow")
                result = self.rules.cast_spell(
                    player, obj, targets, x, cost=cost, target_groups=target_groups, defer_cast_event=True,
                )
            elif alt_cost:
                # RULE 118.9 (MEC-15): no mana leaves the pool at all — the
                # spell goes on the stack for free, then its controller
                # pays the alternative cost instead, the same "free push,
                # pay something else after" order the RULE 118-life-payment
                # branch just below uses.
                sacrifice_payment = (
                    self._offering_payment(player, obj, sacrifice_choice) if "offering" in obj.parametric_keywords
                    else self._emerge_payment(player, obj, sacrifice_choice)
                )
                announced_alt_cost = sacrifice_payment[0] if sacrifice_payment is not None else (
                    getattr(obj, "alt_cast_cost", None)
                    or continuous.granted_alt_cast_cost_for(self.state, player, obj.card, obj))
                alt_tax = self.commander_tax(player, obj)  # read before the card leaves the command zone
                result = self.rules.cast_without_paying(player, obj, targets, target_groups, defer_cast_event=True)
                self._alt_cast_announced_x = None
                splice_payment = self._pay_alt_cast_cost(player, obj, announced_alt_cost, alt_tax, self._alt_cast_additions(
                    player, obj, kicked=kicked, kicker_x=kicker_x, buyback=buyback, x=x, pay_additional=pay_additional))
                if self._alt_cast_announced_x is not None:
                    result.x = self._alt_cast_announced_x
                    self._alt_cast_announced_x = None
                if splice_payment is not None:
                    splice.record_payment(result, splice_payment)
                if sacrifice_payment is not None:
                    victim = sacrifice_payment[1]
                    self.rules.note_sacrificed(obj, victim)
                    self.rules.put_into_graveyard(victim)
                if getattr(obj, "dash", False):
                    # RULE 702.109c/d (PAR-26): a creature cast for its dash
                    # cost gains haste and is bounced at the next end step —
                    # consumed at resolution, next to `cast_via_evoke`.
                    obj.cast_via_dash = True
            elif self._cast_pays_life(player, obj):
                # Bolas's Citadel-shaped: no mana leaves the pool — the
                # spell goes on the stack for free, then its controller
                # pays life equal to its mana value as the cost instead
                # (RULE 118), mirroring `RulesEngine.cast_spell`'s own
                # "lose_life *after* the card leaves its current zone" order.
                splice_total = (self.effective_cast_cost(player, obj, x, targets=targets)
                                if replicate_mechanic.has_added_cost(obj) else None)
                result = self.rules.cast_without_paying(player, obj, targets, target_groups, defer_cast_event=True)
                self.rules.lose_life(player, obj.mana_value, cause="cost")
                if splice_total is not None:
                    splice.record_payment(result, splice.pay_added_mana(self.rules, player, obj, splice_total))
            else:
                cost = self.effective_cast_cost(
                    player, obj, x, mode=mode, kicked=kicked, kicker_x=kicker_x, buyback=buyback, mutate=mutate,
                    entwine=entwine, blitz=blitz, evoke=evoke, warp=warp, surge=surge, exile_discount=exile_discount, targets=targets,
                    pay_additional=pay_additional,
                    tap_choices=tap_choices, bargained=bargained,
                )
                if help_pay and self._help_pay_keyword(obj) is not None:
                    # RULE 702.51/702.66/702.126 (PAR-23): spend the minimum
                    # help resources the pool still can't cover, *after*
                    # `_auto_tap` has already put in what lands it could —
                    # then pay the (further-reduced) mana cost as normal.
                    cost = self._consume_cast_help(player, obj, cost)
                result = self.rules.cast_spell(player, obj, targets, x, cost=cost, target_groups=target_groups, defer_cast_event=True)
                # RULE 702.74b's Incarnation-cycle Evoke cost is paid while
                # casting, just like the Force-of-Will-style hand-exile
                # alternative cost it reuses.  The spell has already left
                # hand, so the selector can never pay by exiling itself.
                if evoke:
                    evoke_exile_color = self._evoke_exile_hand_color(obj)
                    if evoke_exile_color:
                        victim = self._exile_hand_card_candidate(player, evoke_exile_color)
                        if victim is not None:
                            self.rules.exile(victim)
                if kicked and kicker_x > 0 and self._kicker_x_distinct_colors(obj):
                    # PAR-7: Kicker's own distinct-color-capped {X} was
                    # excluded from ``cost`` above (`effective_cast_cost`) and
                    # is paid here instead, against whatever `cost` left in
                    # the pool — `can_cast` already verified this sequence is
                    # payable.
                    player.mana_pool.pay_distinct_colors(kicker_x)
                    by_subtype = obj.mana_spent_to_cast_by_source_subtype
                    for subtype, amount in player.mana_pool.last_payment_by_source_subtype.items():
                        by_subtype[subtype] = by_subtype.get(subtype, 0) + amount
                if exile_discount:
                    # March of Swirling Mist (MEC-42): the additional cost
                    # itself, paid *after* the (already-discounted) mana
                    # cost — RULE 601.2b, same "cost as part of casting"
                    # ordering as the sacrifice/discard additional costs
                    # right below. Auto-picked, the same "no chooser for an
                    # equally-valid pick" idiom this engine's other untargeted
                    # picks already use, since which matching-color card is
                    # exiled has no further mechanical consequence.
                    spec = continuous.exile_discount_spec_for(obj)
                    color = str((spec or {}).get("color", "U"))
                    for _ in range(exile_discount):
                        victim = self._exile_hand_card_candidate(player, color, exclude=obj)
                        if victim is not None:
                            self.rules.exile(victim)
            # RULE 601.2b/601.2h: an additional cost is paid as part of
            # casting, not resolving — so it stays paid even if the spell is
            # later countered. Paid *after* the mana cost (just above) so a
            # Phyrexian-mana payment reads the player's life before any
            # "pay N life" additional cost reduces it.
            with self.state.simultaneous():  # RULE 601.2h: one payment, one event (603.2c)
                self._pay_cast_life_tax(player, obj, targets)
                self._pay_additional_cast_cost(
                    player, obj, self._additional_cost_with_escalate(
                        obj, mode, x, getattr(obj, "additional_cast_cost", None), pay_additional,
                        kicked=kicked, buyback=buyback, entwine=entwine), x,
                    sacrifice_choice=sacrifice_choice, sacrifice_choices=sacrifice_choices, discard_choices=discard_choices,
                    pay_additional=(pay_additional or bool(self._escalate_discard_count(obj, mode))
                                    or bool(self._keyword_additional_costs(obj, kicked, buyback, entwine))),
                    graveyard_exile_victims=graveyard_exile_paid.get("additional"),
                    evidence_victims=graveyard_exile_paid.get(EVIDENCE_EXILE_SOURCE),
                    forage_victims=forage_paid,
                    reveal_pick=reveal_pick,
                    tap_choices=tap_choices,
                    hand_card_choices=None if reveal_pick is not None else hand_card_choices,
                    counter_choices=counter_choices,
                    chosen_type=chosen_type,
                )
                if graveyard_victim is not None:
                    # RULE 601.2h: this mandatory permission cost is independent
                    # of the spell's own optional/mandatory additional costs.
                    self.rules.put_into_graveyard(graveyard_victim)
                if top_library_victim is not None:
                    # Into the Pit: the same independence for a top-of-library permission's sacrifice.
                    self.rules.put_into_graveyard(top_library_victim)
                for exiled_card in graveyard_exile_victims:
                    self.rules.exile(exiled_card)
                for exiled_card in graveyard_exile_paid.get("squad", ()):
                    self.rules.exile(exiled_card)
                for discarded in squad_discards:
                    self.rules.discard_specific(discarded, cause=obj)
            # RULE 601.2b (PAR-30): record whether the additional cost was
            # paid — a *mandatory* one always (it was), an *optional* "you
            # may <…>" one only when the caller chose the `pay_additional`
            # cast variant (`_offer_cast`). Read by a following
            # `ConditionalEffect(condition={"additional_cost_paid": …})`.
            _add_cost = getattr(obj, "additional_cast_cost", None)
            obj.additional_cost_paid = _add_cost is not None and (
                not getattr(obj, "additional_cast_cost_optional", False) or pay_additional
            )
            # RULE 701.67c: "an ability that triggers whenever a player
            # waterbends triggers whenever that player pays a waterbend
            # cost" — the waterbend additional cast cost has just been paid
            # (it is folded into the mana total in `effective_cast_cost`, so
            # there is no earlier discrete moment). Fires EventType.BENT for
            # Avatar Aang's "whenever you … waterbend" trigger. ``amount``
            # left 0 — the bending verb, not its {N}, is what any trigger
            # reads.
            if (
                obj.additional_cost_paid
                and getattr(_add_cost, "help_pay_kind", None) == "waterbend"
            ):
                self.rules.record_bend(player, "waterbend", source=obj)
            # RULE 702.33b: record how many times Kicker was paid, so a
            # resolve-time effect that reads "if this spell was kicked" (a
            # follow-up, not yet parsed) has something to consult.
            pays_squad = "squad" in obj.parametric_keywords and "kicker" not in obj.parametric_keywords
            obj.squad_count = kicker_costs.kicked_count(kicked) if pays_squad else 0
            obj.kicker_count = 0 if pays_squad else kicker_costs.kicked_count(kicked)
            obj.kicker_costs_paid = kicker_costs.paid_indices(obj, kicked) or ()
            if kicked and not pays_squad and "offspring" not in obj.parametric_keywords:
                # RULE 702.175a: Offspring granted by a standing static ("Creature spells you cast gain
                # offspring {2} as you cast them.") has no printed keyword to have bound its ETB trigger, so
                # bind it onto the spell now that its offspring cost was paid.
                if continuous.granted_offspring_cost_for(self.state, obj) is not None:
                    from ..binding.core import parametric_keyword_triggered_abilities

                    obj.triggered_abilities.extend(parametric_keyword_triggered_abilities(obj, "offspring", None))
            # RULE 702.33b/PAR-7: record Kicker's own announced {X}, when it
            # has one — consulted by `_apply_entry_counters`'s
            # ``kicked_x_scale`` shape (Emblazoned Golem's "it enters with X
            # +1/+1 counters on it").
            obj.kicker_x_paid = kicker_x if kicked else 0
            # RULE 702.27a: record whether Buyback was paid — consulted by
            # `RulesEngine.resolve_top_of_stack` to route the spell back to
            # hand instead of the graveyard.
            # RULE 702.196a: a beam-me-up spell is exiled "instead of putting it anywhere else" when it leaves the
            # stack, so a paid Buyback can't return it to hand (the cost is still paid, only the return is replaced).
            obj.buyback_paid = buyback and graveyard_keyword != "beam_me_up"
            if mutate:
                # RULE 702.140a/601.2c: the host must be a legal mutate
                # target — checked here rather than by the ordinary
                # targeting machinery, since a mutate creature spell carries
                # no targeting *effect* for that machinery to read.
                host = next((t for t in (targets or []) if isinstance(t, GameObject)), None)
                if host is None or host not in self.legal_mutate_hosts(player, obj):
                    raise ValueError(f"{obj.name}: illegal mutate host")
            # RULE 702.140b: record a Mutate cast — consulted by
            # `RulesEngine._resolve_permanent_spell`, which merges the spell
            # onto its target instead of letting it enter as its own
            # permanent.
            obj.cast_via_mutate = mutate
            # RULE 702.140b: "over **or** under" is chosen as the spell is
            # cast, not as it resolves.
            obj.mutate_under = mutate and mutate_under
            # RULE 701.x Bargain: the optional "sacrifice an artifact,
            # enchantment, or token as you cast this spell" cost, charged
            # here alongside every other additional cost and recorded so an
            # "if this spell was bargained" condition can read it.
            obj.bargained = False
            if bargained:
                victim = self._bargain_candidate(player, bargain_pick)
                if victim is not None:
                    self.rules.put_into_graveyard(victim)
                    obj.bargained = True
            # RULE 702.34a: record a Flashback cast — consulted by
            # `RulesEngine.resolve_top_of_stack` to exile the spell instead
            # of returning it to the graveyard on resolution.
            obj.cast_via_flashback = graveyard_keyword in {"flashback", "jump_start"}
            # RULE 702.138 (PAR-60, Woe Strider's "~ escapes with two +1/+1
            # counters on it"): record an Escape cast so a hand-authored ETB
            # can gate an enters-with-counters rider on it. Reassigned every
            # cast (like ``cast_via_flashback``), so a later normal recast
            # this same turn clears it.
            obj.cast_via_escape = graveyard_keyword == "escape"
            self.state.temp_graveyard_cast_permissions.pop(obj.instance_id, None)
            self.state.temp_graveyard_cast_permission_visits.pop(obj.instance_id, None)
            for iid in milled_group:
                self.state.temp_graveyard_cast_permissions.pop(iid, None)
                self.state.temp_graveyard_cast_permission_visits.pop(iid, None)
                self.state.temp_graveyard_cast_permission_groups.pop(iid, None)
            if obj.instance_id in self.state.cast_lock_instance_ids:
                # "If you do, you can't cast additional spells this turn." (Conduit of Worlds)
                self.state.cast_lock_instance_ids.discard(obj.instance_id)
                self.state.no_more_spells_this_turn.add(player.id)
            # RULE 702.74a: record an Evoke cast — consulted right after
            # `_resolve_permanent_spell` adds the object to the battlefield
            # to sacrifice it (a *consequence* of entering, not a
            # replacement of it, so its own ETB trigger still fires first).
            if blitz_payment is not None:
                self._pay_additional_cast_cost(
                    player, obj, blitz_payment, x, sacrifice_choice=sacrifice_choice,
                    discard_choices=discard_choices, pay_additional=True,
                )
            obj.cast_via_warp = warp
            if result.pending_cast_event is not None:
                result.pending_cast_event.data["warped"] = warp
                # RULE 702.33: how often the kicker was paid, so "the first kicked spell you cast each turn" can tell an
                # earlier kicked cast from an unkicked one (`spell_class._as_cast`).
                result.pending_cast_event.data["kicker_count"] = obj.kicker_count
            obj.cast_via_evoke = evoke
            # RULE 702.117: "if its surge cost was paid" — reassigned every
            # cast like ``cast_via_evoke``, so a later plain recast clears it.
            obj.surge_cost_paid = surge
            obj.impending_cost_paid = bool(alt_cost and "impending" in obj.parametric_keywords)
            obj.prowl_cost_paid = bool(alt_cost and (getattr(obj, "alt_cast_condition", None) or {}).get("prowl"))
            obj.emerge_cost_paid = bool(alt_cost and 'emerge' in (obj.parametric_keywords or {}))
            obj.alternative_cost_paid = bool(alt_cost)  # RULE 118.9: any alternative cost, not one keyword's
            # Lurrus-shaped: record the casting turn so `_move_to_graveyard`
            # can honor the permission source's own "if a spell cast this
            # way would be put into a graveyard this turn, exile it
            # instead" clause — reassigned every cast (like the flag just
            # above), so a later normal recast this same turn clears it.
            obj.cast_via_graveyard_cast_permission_until_turn = (
                self.state.internal_turn.number
                if graveyard_grant is not None and graveyard_grant.exile_if_would_be_put_into_graveyard
                else None
            )
            # RULE 702.196a: "If the beam me up cost was paid, exile this card instead of putting it anywhere else any
            # time it would leave the stack" -- the same per-visit stack-to-graveyard exile replacement as above.
            obj.cast_graveyard_exile_replacement = bool(targeted_graveyard_exile) or graveyard_keyword == "beam_me_up"
            obj.cast_exile_instead_of_leaving_stack = (
                graveyard_keyword in {"beam_me_up", "harmonize"} or obj.card.has_aftermath
            )
            if harmonize_pick is not None:
                self.rules.set_tapped(harmonize_pick, True, tapper_id=player.id)
            # Edgar: "that artifact enters tapped" — reassigned every cast, like the flag above.
            obj.enters_tapped_from_cast_grant = bool(graveyard_grant is not None and graveyard_grant.enters_tapped)
            obj.cast_entry_counter = cast_entry_counter
            # RULE 702.138b: Escape's own "exile N other cards from your
            # graveyard" cost, paid as part of casting (like any other
            # additional cost) now that ``obj`` itself has left the
            # graveyard (so it can't accidentally exile itself).
            if graveyard_keyword == "escape":
                # Resolved (and validated) before ``obj`` left the graveyard: a granted Escape's cost can no
                # longer be read from the spell once it is on the stack.
                self._pay_escape_graveyard_cost(player, victims=graveyard_exile_paid.get("escape", []), source=obj)
            # RULE 702.81a: Retrace's "discard a land card" additional cost,
            # paid now that ``obj`` itself has left the graveyard (MEC-53).
            if graveyard_keyword == "retrace":
                self._pay_retrace_discard(player, cause=obj)
            if jump_start_pick is not None:
                self.rules.discard_specific(jump_start_pick, cause=obj)
            if graveyard_keyword == "beam_me_up":
                # RULE 702.196a / 601.2h: returning the chosen creature is the second half of the beam me up cost,
                # picked (and validated) before anything was paid.
                for creature in beam_return or []:
                    self.rules.return_to_hand(creature)
            # RULE 500.4-adjacent: record this use of a Lurrus-shaped
            # "once during each of your turns" standing permission against
            # its *granting* permanent, not the cast card — untapped again
            # by `_step_untap` alongside `activated_loyalty_this_turn`.
            if graveyard_grant is not None and graveyard_grant.source is not None:
                graveyard_grant.source.graveyard_casts_this_turn += 1
                if graveyard_grant.outside_game:
                    graveyard_grant.source.cross_zone_play_used_turn = self.state.internal_turn.number
                if graveyard_grant.per_permanent_type:
                    from ..graveyard_cast import permanent_types
                    used = getattr(graveyard_grant.source, "graveyard_cast_types_this_turn", set())
                    available = permanent_types(obj.card) - used
                    if available:
                        graveyard_grant.source.graveyard_cast_types_this_turn = used | {sorted(available)[0]}
        if from_command:
            player.commander_casts[obj.instance_id] = (
                player.commander_casts.get(obj.instance_id, 0) + 1
            )
        if getattr(obj, "spell_modes", None) and mode is not None:
            # RULE 700.17 / 601.2b: choosing the spell's modes is facing a dilemma, once however many were chosen.
            self.rules._face_dilemma(
                player, "spell", obj, mode_count=len(mode) if isinstance(mode, (list, tuple)) else 1,
            )
        # RULE 117.3c: taking an action reclaims priority for its taker.
        assist.pay_contribution(self, obj, result)
        self.rules._finish_cast_announcement(result)
        self.give_priority(player)
        return result

    def _cast_sacrifice_selection(self, player, spell, cost, x, choices=None):
        count, kind = cost.sacrifice_count
        if count == SACRIFICE_COUNT_HALF:
            from ..effect_amounts import pool_fraction
            count = pool_fraction(len(self.state.permanents_controlled_by(player.id)) if kind == "permanent" else
                                  sum(1 for o in self.state.permanents_controlled_by(player.id) if o.is_land),
                                  2, cost.sacrifice_fraction_round_up)
        # RULE 107.1c / 601.2b: "any number of" is the caster's announcement, zero allowed; a caller that named no picks
        # (an affordability probe, a non-interactive caster) sacrifices none.
        count = (len(choices) if choices is not None else 0) if count == SACRIFICE_COUNT_ANY else x if count == SACRIFICE_COUNT_X else count
        if count < 0:
            return None
        if count and kind != "land" and continuous.cost_restricted(self.state, "sacrifice_nonland_permanent"):
            return None
        if cost.sacrifice_count_mana_value_x:
            # RULE 601.2b / 107.3 (Nahiri's Sacrifice): the sacrificed permanent's mana value is the announced X.
            pool = [o for o in self._sacrifice_count_pool(player, kind, spell) if int(o.mana_value or 0) == x]
            return self._resolve_pool_cost(pool, count, choices)
        return self._resolve_sacrifice_count(player, count, kind, choices, source=spell)

    def _beam_me_up_return_selection(
        self, player: Player, spell: GameObject, choices: Optional[list[int]],
    ) -> Optional[list[GameObject]]:
        """RULE 702.196a / 601.2h: the one creature the beam me up cost returns -- the caster's pick (``choices``,
        validated against `beam_me_up_return_pool`), else the first legal one for a non-interactive caller. ``None``
        when nothing can be returned or the pick is illegal."""
        return self._resolve_pool_cost(self.beam_me_up_return_pool(player, spell), 1, choices)

    def _cast_return_selection(
        self, player: Player, spell: GameObject, cost: "ActivationCost", choices: Optional[list[int]],
        *, x: int = 0,
    ) -> Optional[list[GameObject]]:
        """RULE 601.2b / 601.2h: the one controlled permanent a "return a `<type>` you control to its owner's hand"
        additional cost returns -- the caster's own pick (``choices``, validated against the pool), else the first
        legal one for a non-interactive caller. ``None`` when nothing legal can be returned or the pick is illegal."""
        count = x if cost.return_pick_count is None else cost.return_pick_count
        return self._resolve_pool_cost(self._sacrifice_count_pool(player, cost.return_pick, spell), count, choices)

    def _cast_behold_pool(self, player: Player, spell: GameObject, creature_type: str) -> list[GameObject]:
        """RULE 701.4a: the objects a caster may behold for ``creature_type`` -- a permanent they control of the type (chosen)
        or a card of it in their hand (revealed), never the spell itself."""
        return [*(o for o in self.state.permanents_controlled_by(player.id) if continuous.has_subtype(o, creature_type)),
                *(c for c in player.hand if c is not spell and continuous.has_subtype(c, creature_type))]

    def _cast_behold_selection(
        self, player: Player, spell: GameObject, behold: tuple[int, str], choices: Optional[list[int]],
    ) -> Optional[list[GameObject]]:
        """RULE 701.4a / 601.2b: the ``count`` distinct objects an "N <type>s" behold cost names -- the caster's own picks
        (``choices``, validated against the pool; an object cannot be beheld twice), else the first legal ones for a
        non-interactive caller. ``None`` when too few exist or a pick is illegal."""
        count, creature_type = behold
        return self._resolve_pool_cost(self._cast_behold_pool(player, spell, creature_type), count, choices)

    @staticmethod
    def _any_number_pick(pool: list[GameObject], choices: Optional[list[int]]) -> Optional[list[GameObject]]:
        """RULE 107.1c / 601.2b: the objects a caster announced for an "any number of" cost -- distinct members of ``pool``,
        none when no pick was named (an affordability probe, a non-interactive caster). ``None`` when a pick is illegal."""
        if not choices:
            return []
        by_id = {o.instance_id: o for o in pool}
        if len(set(choices)) != len(choices) or any(i not in by_id for i in choices):
            return None
        return [by_id[i] for i in choices]

    def _cast_hand_exile_pool(self, player: Player, spell: GameObject, cost: "ActivationCost") -> list[GameObject]:
        """The cards in hand that may pay an "exile <quality> cards from your hand" additional cost: any card but the
        spell itself that has the quality (RULE 105.1 colours, RULE 205.2 types)."""
        return [c for c in player.hand if c is not spell
                and (not cost.exile_hand_filter or continuous.matches_permanent_word(c, cost.exile_hand_filter))]

    def _cast_counter_removal_valid(self, player: Player, cost: "ActivationCost", choices: Optional[list[int]]) -> bool:
        """RULE 601.2b: every counter an "any number of" removal names comes off a permanent the caster controls that has
        enough of that kind (one entry per counter, so a holder named twice gives up two)."""
        kind = cost.remove_counters[0]
        holders = {o.instance_id: o for o in self.state.permanents_controlled_by(player.id)
                   if continuous.matches_permanent_word(o, cost.remove_counters_from)}
        named: dict[int, int] = {}
        for holder_id in choices or []:
            named[holder_id] = named.get(holder_id, 0) + 1
        return all(holder_id in holders and holders[holder_id].counters.get(kind, 0) >= n for holder_id, n in named.items())

    def _cast_sacrifice_filter_pool(self, player: Player, cost: "ActivationCost") -> list[GameObject]:
        """The permanents ``player`` controls that fit a "sacrifice a <qualified> permanent" cost's `object_filter` (RULE
        601.2b), e.g. a creature that dealt damage this turn; read against the game state so damage history counts."""
        return [o for o in self.state.permanents_controlled_by(player.id)
                if not o.cant_be_sacrificed_this_turn
                and combat.matches_object_filter(o, cost.sacrifice_filter, state=self.state, controller_id=player.id)]

    def _announced_creature_type(self, player: Player, chosen: Optional[str]) -> str:
        """RULE 601.2b / 205.3m: the creature type announced for a "choose a creature type" cost (lowercase, as
        `chosen_type` is everywhere): the caster's own pick if it names a real creature type, else -- a non-interactive
        caster -- the type most common among the creatures they control, then the first type in the vocabulary."""
        from ...models.cards.creature_types import CREATURE_SUBTYPES

        known = {t.lower(): t for t in CREATURE_SUBTYPES}
        if chosen is not None:
            if chosen.lower() not in known:
                raise ValueError(f"{chosen!r} is not a creature type")
            return chosen.lower()
        counts: dict[str, int] = {}
        for permanent in self.state.permanents_controlled_by(player.id):
            for word in continuous.derived_subtype_words(permanent):
                if word.lower() in known:
                    counts[word.lower()] = counts.get(word.lower(), 0) + 1
        return max(counts, key=counts.__getitem__) if counts else sorted(known)[0]

    def _cast_exile_creature_selection(
        self, player: Player, choices: Optional[list[int]],
    ) -> Optional[GameObject]:
        """RULE 601.2b / 601.2h: the one creature an "exile a creature you control" additional cost exiles -- the caster's
        pick (``choices``, validated against the creatures they control), else the first one for a non-interactive
        caller. ``None`` when there is no creature or the pick is illegal."""
        if choices is None:
            return self._exile_creature_candidate(player)
        if len(choices) != 1:
            return None
        return self._exile_creature_candidate(player, choices[0])

    def _cast_reveal_candidates(self, player, obj, quality):
        from ...models.cards.card_colors import effective_colors

        return [
            candidate for candidate in player.hand if candidate is not obj
            and (candidate.is_creature and not effective_colors(candidate) if quality == "colorless creature"
                 else candidate.is_creature if quality == "creature"
                 else continuous.COST_COLOR_WORDS[quality] in effective_colors(candidate) if quality in continuous.COST_COLOR_WORDS
                 else continuous.has_subtype(candidate, quality))
        ]

    def _can_pay_additional_cast_cost(
        self,
        player: Player,
        obj: GameObject,
        cost: Optional["ActivationCost"],
        x: int,
        sacrifice_choice: Optional[int] = None,
        discard_choices: Optional[list[int]] = None,
        pay_additional: bool = False,
        tap_choices: Optional[list[int]] = None,
    ) -> bool:
        """RULE 601.2b: whether ``player`` can pay a spell's "as an
        additional cost to cast this spell, …" clause right now.

        A narrow subset of `_can_pay_activation_cost` — only the three
        shapes the oracle-text parser recognizes for it (sacrifice/discard/
        pay life); there's no mana or {T}/{Q} portion to an additional cost.
        A ``pay_life`` of `costs.PAY_LIFE_X` checks the spell's own
        announced ``x`` rather than a fixed amount (RULE 601.2b: "pay X
        life" is tied to *this* spell's X, chosen in the same announcement).
        ``obj`` — the spell itself, still sitting in hand at legality-check
        time — is excluded from its own "discard a card" count: it isn't a
        legal discard candidate for its own cost.

        ``sacrifice_choice``/``discard_choices`` are the same RULE 602.1 cost
        *choices* `can_activate`'s own ``sacrifice_choice``/``tap_choices``
        are — the caster's own pick, validated against the legal candidates;
        ``None`` falls back to an auto-pick (non-interactive callers, and
        existence-only checks like `legal_actions` before a choice has been
        made yet).
        """
        if cost is None:
            return True
        if cost.additional_cost_unpayable:
            return False  # an imposed cost the printed one cannot share a slot with (`merge_imposed_cast_cost`)
        if cost.sacrifices_a_group:
            return False  # PAR-232: a multi-permanent sacrifice is an activated ability's cost only
        if cost.cast_alternatives:
            return any(self._can_pay_additional_cast_cost(
                player, obj, branch, x=x, pay_additional=pay_additional,
                sacrifice_choice=sacrifice_choice, discard_choices=discard_choices, tap_choices=tap_choices,
            ) for branch in cost.cast_alternatives)
        if pay_additional and cost.either_alt is not None:
            cost = cost.either_alt  # RULE 601.2b: the caster took branch B of "<A> or <B>"
        if getattr(cost, "sacrifice_or_mana", False) and not pay_additional:
            return True
        # An optional "you may <…>" cost the caster declined is not paid, so it can't make the cast illegal
        # (`_pay_additional_cast_cost` skips it the same way).
        if getattr(obj, "additional_cast_cost_optional", False) and not pay_additional:
            return True
        from ..land_drop_costs import can_pay_land_drops
        if cost.pay_land_drops and not can_pay_land_drops(self.state, player, cost.pay_land_drops):
            return False
        # Yasharn, Implacable Earth: nonland sacrifices and life payments
        # must also respect standing cost prohibitions.
        if cost.sacrifice and cost.sacrifice != "land" and continuous.cost_restricted(
            self.state, "sacrifice_nonland_permanent"
        ):
            return False
        if cost.sacrifice_count and self._cast_sacrifice_selection(player, obj, cost, x) is None:
            return False
        # RULE 601.2b: "return a <type> you control" is a mandatory cost; with nothing to return the spell cannot be cast.
        if cost.return_pick and self._cast_return_selection(player, obj, cost, None, x=x) is None:
            return False
        if cost.pay_life and continuous.cost_restricted(self.state, "pay_life"):
            return False
        if cost.sacrifice and self._sacrifice_candidate(
            player, obj, cost.sacrifice, chosen_id=sacrifice_choice
        ) is None:
            return False
        discard_count = x if cost.discard == DISCARD_X else cost.discard
        if discard_count and cost.discard != DISCARD_HAND:
            if self._resolve_discard_cost(
                player, discard_count, discard_choices, exclude=obj, filter_word=cost.discard_filter
            ) is None:
                return False
        if (pay_additional and cost.behold and not cost.sacrifice_or_mana
                and self._behold_exile_candidate(player, obj, cost.behold) is None):
            # RULE 701.4a / 601.2b: an optional "you may behold" (no "or pay" branch) is offered only to a caster who
            # controls a matching permanent or holds a matching card, so declining is the only way out otherwise.
            return False
        if cost.sacrifice_filter and not self._cast_sacrifice_filter_pool(player, cost):
            return False  # RULE 601.2b: nothing the caster controls fits the sacrifice
        if cost.sacrifice_all_permanents and any(
                o.cant_be_sacrificed_this_turn for o in self.state.permanents_controlled_by(player.id)):
            return False  # RULE 701.17: a permanent that cannot be sacrificed makes "sacrifice all" unpayable
        if cost.exile_creature and self._exile_creature_candidate(player) is None:
            return False  # RULE 601.2b: no creature to exile, so the spell cannot be cast
        if cost.put_opponent_exile_to_graveyard and not self._opponent_exile_pool(player):
            return False  # RULE 406: nothing an opponent owns in exile to pay it with
        if cost.blight_required and not any(o.is_creature for o in self.state.permanents_controlled_by(player.id)):
            return False  # RULE 701.68: the -1/-1 counter needs a creature you control
        if cost.blight and not self.rules._blight_choice_valid(player):
            return False  # RULE 601.2b: the announced creature must be one the caster controls
        if cost.pay_life:
            amount = x if cost.pay_life == PAY_LIFE_X else cost.pay_life
            if player.life - getattr(obj, "_cast_pip_life_cost", 0) < amount:
                return False
        if cost.tap_others and cost.tap_others[0] != SACRIFICE_COUNT_ANY:  # "any number of" is announced, zero allowed
            count, subtype = cost.tap_others
            if self._resolve_tap_others(player, obj, count, subtype, tap_choices) is None:
                return False
        # RULE 701.59: "you may collect evidence N" as an additional cost (Behind the Mask) needs graveyard
        # cards of total mana value N or more.
        if cost.collect_evidence and not self.rules.collect_evidence_possible(player, cost.collect_evidence, exclude=obj):
            return False
        # RULE 701.61a: forage needs a Food to sacrifice or three other graveyard cards ("forage or pay {B}" only reaches
        # this check in the forage branch, the mana branch returned above).
        if cost.forage and not self.rules.forage_possible(player, exclude=obj):
            return False
        # "reveal a `<type>` card from your hand or pay {N}" (Daring Buccaneer): the revealing branch needs such a
        # card in hand besides the spell itself; the mana branch never reaches this check.
        if cost.reveal_from_hand and not self._cast_reveal_candidates(player, obj, cost.reveal_from_hand):
            return False
        # RULE 701.4a / 701.68 (PAR-29): a `behold` or `blight` additional
        # cost never blocks casting — the "or pay {N}" alternative (the
        # documented-dropped half) means a player who can't behold / has no
        # creature to blight still gets to cast. `_pay_additional_cast_cost`
        # does the reveal / -1/-1 counters if able.
        # RULE 601.2b (PAR-30): "behold a `<type>` **and exile it**" (the
        # Lorwyn "Champion" cycle) has *no* alternative — unlike `behold`, it
        # blocks casting when the caster controls no matching permanent and
        # holds no matching card.
        if cost.behold_exile and self._behold_exile_candidate(
            player, obj, cost.behold_exile
        ) is None:
            return False
        # RULE 601.2b (PAR-41): "exile N [<type>] cards from your graveyard"
        # (Cobbled Lancer / Abhorrent Oculus) — a hard gate, no alternative:
        # the caster's graveyard must hold at least N matching cards. The
        # spell itself is still in hand at check time, so it's never one of
        # them anyway.
        exile_count = x if cost.exile_from_graveyard == EXILE_FROM_GRAVEYARD_X else cost.exile_from_graveyard
        if exile_count and len(
            self._graveyard_exile_cost_candidates(
                player, exile_count, cost.exile_from_graveyard_filter, exclude=obj
            )
        ) < exile_count:
            return False
        # RULE 107.14 / 601.2b (MEC-187): "Replicate--Pay {E}{E}{E}" -- the energy is paid with the cast, so it must be there.
        if cost.pay_energy and player.counters.get("energy", 0) < cost.pay_energy:
            return False
        # RULE 118.3 (MEC-187): "Splice onto Arcane--An opponent gains 5 life" needs an opponent who can gain it.
        if cost.others_gain_life and not self._others_gain_life_pool(player, cost.others_gain_life[0]):
            return False
        # RULE 701.4a (MEC-187): "Behold three Elementals" is mandatory, so it needs that many objects to behold.
        if cost.behold_count and self._cast_behold_selection(player, obj, cost.behold_count, None) is None:
            return False
        # RULE 701.4a (PAR-30, Celestial Reunion): "you may choose a creature
        # type and behold two creatures of that type." — an *optional*
        # additional cost. Only its `pay_additional` cast variant needs the
        # payability check (the plain cast never touches it); when nothing
        # qualifies, `_offer_cast` must not offer that variant.
        if pay_additional and cost.behold_two_shared_type and self._behold_two_shared_type(
            player, obj
        ) is None:
            return False
        return True
    def _behold_two_shared_type(
        self, player: Player, obj: GameObject
    ) -> Optional[str]:
        """A creature type ``player`` has at least two of, counting permanents
        they control and creature cards in hand (`RulesEngine.behold`'s own
        two zones), to pay Celestial Reunion's "choose a creature type and
        behold two creatures of that type" optional additional cost — or
        ``None`` if no such type exists. ``obj`` (the spell itself) is kept
        out of the hand pool. Auto-picks the first qualifying type (the
        "no chooser in this MVP" idiom); type lists come off the printed
        type line, sufficient at cost-payment time.
        """
        from collections import Counter

        def _subs(card: "GameObject") -> list[str]:
            line = (getattr(card.card, "type_line", "") or "")
            if "creature" not in line.lower() or "—" not in line:
                return []
            return [w.lower() for w in line.split("—", 1)[1].split()]

        counts: "Counter[str]" = Counter()
        for perm in self.state.permanents_controlled_by(player.id):
            if getattr(perm, "is_creature", False):
                counts.update(set(_subs(perm)))
        for card in player.hand:
            if card is obj:
                continue
            counts.update(set(_subs(card)))
        for kind, n in counts.items():
            if n >= 2:
                return kind
        return None
    def _behold_exile_candidate(
        self, player: Player, obj: GameObject, quality: str
    ) -> Optional[GameObject]:
        """A permanent ``player`` controls with subtype ``quality``, or a
        card of that subtype in their hand, eligible to pay a ``behold_exile``
        additional cast cost (RULE 701.4a — "behold a `<type>` and exile
        it"). ``obj`` (the spell itself, still in hand at legality-check
        time) is kept out of its own hand pool.

        **Documented simplification:** an auto-pick, not an interactive one —
        the same "no chooser in this MVP" idiom `behold` / the other
        additional-cost payers use. Battlefield first (matching
        `RulesEngine.behold`'s own scan order and the reminder text), lowest
        mana value within each zone, so the least is spent for a card that
        comes back to hand later anyway.
        """
        on_bf = sorted(
            (
                o
                for o in self.state.permanents_controlled_by(player.id)
                if continuous.has_subtype(o, quality)
            ),
            key=lambda o: o.mana_value,
        )
        if on_bf:
            return on_bf[0]
        in_hand = sorted(
            (
                c
                for c in player.hand
                if c is not obj and continuous.has_subtype(c, quality)
            ),
            key=lambda c: c.mana_value,
        )
        return in_hand[0] if in_hand else None
    def _pay_additional_cast_cost(
        self,
        player: Player,
        obj: GameObject,
        cost: Optional["ActivationCost"],
        x: int,
        sacrifice_choice: Optional[int] = None,
        sacrifice_choices: Optional[list[int]] = None,
        discard_choices: Optional[list[int]] = None,
        pay_additional: bool = False,
        graveyard_exile_victims: Optional[list[GameObject]] = None,
        evidence_victims: Optional[list[GameObject]] = None,
        forage_victims: Optional[tuple[Optional[GameObject], Optional[list[GameObject]]]] = None,
        reveal_pick: Optional[GameObject] = None,
        tap_choices: Optional[list[int]] = None,
        hand_card_choices: Optional[list[int]] = None,
        counter_choices: Optional[list[int]] = None,
        chosen_type: Optional[str] = None,
    ) -> None:
        """Pay a spell's additional cast cost (RULE 601.2b), assumed already
        checked payable by `_can_pay_additional_cast_cost`/`can_cast` (with
        the same ``sacrifice_choice``/``discard_choices``, if any).

        A real RULE 602.1 cost choice (ENG-3), the same
        ``sacrifice_choice``/``tap_choices``-as-an-action-parameter shape
        `activate_ability` already uses for an activated ability's cost —
        cost payment is one synchronous call inside `cast_spell`, so it
        can't pause for a `_request_choose_objects` chooser the way an
        *effect* resolving can (see `RulesEngine.sacrifice`, ENG-2's
        upgrade); the choice has to already be known when this runs.
        ``obj`` — the spell itself — is never a valid sacrifice candidate at
        this point (it's a spell on the stack, not a permanent), so passing
        it as the sacrifice ability's "self" source is only ever a no-op
        fallback.
        """
        if cost is None:
            return
        if pay_additional and cost.either_alt is not None:
            cost = cost.either_alt  # RULE 601.2b: the caster took branch B of "<A> or <B>"
        # RULE 601.2b (PAR-30): an *optional* "you may <…>." additional cost
        # the caster declined (no `pay_additional`) is paid nothing at all —
        # its mana portion is already gated out of `effective_cast_cost`, and
        # its non-mana portion (sacrifice/discard/…) must not fire here.
        if getattr(obj, "additional_cast_cost_optional", False) and not pay_additional:
            return
        if cost.pay_land_drops:
            player.land_drops_given_up_this_turn += cost.pay_land_drops
        obj.sacrificed_cost_mana_value = None
        obj.sacrificed_cost_power = None
        obj.sacrificed_cost_toughness = None
        cost_referents.reset_referents(obj)  # MEC-145: a fresh payment forgets what an earlier one moved
        if reveal_pick is not None:
            # RULE 601.2h / 701.20: reveal without moving the card; fix its characteristics now.
            cost_referents.store_referents(obj, "revealed", [cost_referents.referent_record(reveal_pick)])
            self.state.reveal_card(reveal_pick, player.id)
        if cost.sacrifice:
            victim = self._sacrifice_candidate(
                player, obj, cost.sacrifice, chosen_id=sacrifice_choice
            )
            if victim is not None:
                # RULE 601.2b: stash what was sacrificed *before* it leaves,
                # so a resolving effect can still read "the sacrificed
                # creature's mana value" (Eldritch Evolution/Neoform) —
                # `StackItem.x` only ever threads an announced {X}.
                self.rules.note_sacrificed(obj, victim)  # mana value, power, toughness
                cost_referents.store_referents(obj, "sacrificed", [cost_referents.referent_record(victim)])  # RULE 608.2h
                # RULE 701.16c: sacrifice isn't destruction — regeneration
                # can't save it — so this bypasses `destroy` and its
                # regeneration-shield check.
                self.rules.put_into_graveyard(victim)
        if cost.sacrifice_count:
            chosen = self._cast_sacrifice_selection(player, obj, cost, x, sacrifice_choices)
            if chosen is None:
                raise ValueError("Invalid sacrifice cost")
            obj.sacrificed_cost_count = len(chosen)
            # RULE 608.2h / 701.17a: the chosen permanents leave together, so each one's last-known characteristics are
            # taken before any of them moves ("+2/+2 for each creature sacrificed this way", Vicious Betrayal).
            cost_referents.store_referents(obj, "sacrificed", cost_referents.snapshot_referents(chosen))
            for victim in chosen:
                self.rules.put_into_graveyard(victim)
        if cost.return_pick:
            # RULE 601.2h: returning the chosen permanent is part of paying the cost, before the spell is cast.
            returned = self._cast_return_selection(player, obj, cost, sacrifice_choices, x=x)
            if returned is None:
                raise ValueError("Invalid return cost")
            for permanent in returned:
                self.rules.return_to_hand(permanent)
        discard_count = x if cost.discard == DISCARD_X else cost.discard
        if discard_count:
            if cost.discard == DISCARD_HAND:
                self.rules.discard(player, len(player.hand), cause=obj)
            else:
                if cost.discard_random:
                    import random
                    pool = [c for c in player.hand if c is not obj]
                    chosen = random.sample(pool, min(discard_count, len(pool)))
                else:
                    chosen = self._resolve_discard_cost(
                        player, discard_count, discard_choices, exclude=obj, filter_word=cost.discard_filter
                    )
                # "If the discarded card wasn't a land card" (Grab the Prize): remember what was discarded before it moves.
                obj.discarded_cost_card_types = sorted({t for card in chosen or [] for t in continuous.card_types_of(card)})
                obj.discarded_cost_words = sorted({w for card in chosen or [] for w in continuous.last_known_words(card)})
                cost_referents.store_referents(obj, "discarded", cost_referents.snapshot_referents(chosen or []))  # RULE 608.2h
                with self.state.simultaneous():  # RULE 603.2c: one cost, one event
                    for card in chosen or []:
                        self.rules.discard_specific(card, cause=obj)
        if cost.tap_others:
            # "tap an untapped artifact you control" (Disruption Protocol's "… or pay {1}") — `_can_pay_additional_cast_cost`
            # validates the explicit picks; omitted picks retain the non-interactive fallback.
            count, subtype = cost.tap_others
            if count == SACRIFICE_COUNT_ANY:  # RULE 107.1c: the caster's announced picks, none when no pick was named
                tapped = self._any_number_pick(self._tap_others_pool(player, obj, subtype), tap_choices) or []
            else:
                tapped = self._resolve_tap_others(player, obj, count, subtype, tap_choices) or []
            cost_referents.store_referents(obj, "tapped", cost_referents.snapshot_referents(tapped))  # RULE 608.2h
            for victim in tapped:
                self.rules.set_tapped(victim, True, tapper_id=player.id)
        if cost.exile_hand_cards:
            # RULE 601.2b / 107.1c: "exile any number of <quality> cards from your hand" -- the caster's announced picks.
            exiled = self._any_number_pick(self._cast_hand_exile_pool(player, obj, cost), hand_card_choices) or []
            cost_referents.store_referents(obj, "exiled", cost_referents.snapshot_referents(exiled))  # RULE 608.2h
            for card in exiled:
                self.rules.exile(card)
        if cost.remove_counters and cost.remove_counters[1] == REMOVE_COUNTERS_ANY:
            # RULE 601.2b / 122.1: one counter off each named holder, so a holder named twice loses two.
            kind = cost.remove_counters[0]
            for holder_id in counter_choices or []:
                holder = self.state.find_object(holder_id)
                self.rules.add_counters(holder, -1, kind)
        if cost.sacrifice_filter:
            # RULE 601.2b / 701.17: the caster's pick among the permanents that fit the printed qualifier.
            pool = self._cast_sacrifice_filter_pool(player, cost)
            picked = self._resolve_pool_cost(pool, 1, sacrifice_choices)
            if picked is None:
                raise ValueError("Invalid sacrifice cost")
            obj.sacrificed_cost_count = 1
            cost_referents.store_referents(obj, "sacrificed", cost_referents.snapshot_referents(picked))  # RULE 608.2h
            self.rules.put_into_graveyard(picked[0])
        if cost.sacrifice_all_permanents:
            # RULE 701.17a / 601.2h: all at once, no choice and nothing to respond to.
            everything = list(self.state.permanents_controlled_by(player.id))
            obj.sacrificed_cost_count = len(everything)
            cost_referents.store_referents(obj, "sacrificed", cost_referents.snapshot_referents(everything))
            with self.state.simultaneous():
                for permanent in everything:
                    self.rules.put_into_graveyard(permanent)
        if cost.choose_creature_type:
            # RULE 601.2b: the type is announced as the spell is cast and stays on it (Caller of the Hunt's permanent).
            obj.chosen_type = self._announced_creature_type(player, chosen_type)
        if cost.exile_creature:
            # RULE 601.2b / 601.2h: the caster's own pick (the one-element ``sacrifice_choices``), else the first creature.
            picked = self._cast_exile_creature_selection(player, sacrifice_choices)
            if picked is None:
                raise ValueError("Invalid exile cost")
            cost_referents.store_referents(obj, "exiled", cost_referents.snapshot_referents([picked]))  # RULE 608.2h
            self.rules.exile(picked)
        if cost.put_opponent_exile_to_graveyard:
            # RULE 406 / 400.3: the card goes to its owner's graveyard; no stack, no response (RULE 601.2h).
            moved = self._resolve_pool_cost(self._opponent_exile_pool(player), 1, hand_card_choices)
            if moved is None:
                raise ValueError("Invalid opponent exile cost")
            self.rules._move_to_graveyard(moved[0])
        if cost.pay_life:
            amount = x if cost.pay_life == PAY_LIFE_X else cost.pay_life
            self.rules.lose_life(player, amount, cause="cost")
        if cost.pay_energy:
            self.rules.add_player_counters(player, -cost.pay_energy, "energy")  # RULE 107.14: energy is a player counter
        if cost.others_gain_life:
            self._pay_others_gain_life(player, obj, cost.others_gain_life, ADDITIONAL_GAIN_LIFE_SLOT)
        if cost.behold_count:
            # RULE 701.4a: choose the permanents, reveal the hand cards; the revealed card stays revealed while the spell is
            # on the stack (the same record `reveal_pick` makes).
            beheld = self._cast_behold_selection(player, obj, cost.behold_count, hand_card_choices)
            if beheld is None:
                raise ValueError("Invalid behold cost")
            for item in beheld:
                if item.zone == Zone.HAND:
                    self.state.reveal_card(item, player.id)
                self.state.fire_event(GameEvent(
                    EventType.BEHELD, player_id=player.id, controller_id=player.id,
                    instance_id=item.instance_id, quality=cost.behold_count[1]))
        if cost.collect_evidence:
            # RULE 701.59 / 601.2b: an additional cost that exiles graveyard cards (Behind the Mask's optional one), the
            # caster's validated pick (`_evidence_selection`).
            self.rules.collect_evidence(player, cost.collect_evidence, chosen=evidence_victims)
        if cost.forage:
            # RULE 701.61a / 601.2b: the caster's validated Food or three graveyard cards (`_forage_selection`).
            food, cards = forage_victims if forage_victims is not None else (None, None)
            self.rules.forage(player, food=food, graveyard=cards or None)
        exile_count = x if cost.exile_from_graveyard == EXILE_FROM_GRAVEYARD_X else cost.exile_from_graveyard
        if exile_count:
            # RULE 601.2b (PAR-41): `_can_pay_additional_cast_cost` already
            # confirmed enough matching cards are there.
            # BUG-54 (RULE 601.2h): the caster's validated picks when `_cast_current_face` resolved them.
            for victim in (graveyard_exile_victims if graveyard_exile_victims is not None
                           else self._graveyard_exile_cost_candidates(
                               player, exile_count, cost.exile_from_graveyard_filter)):
                cost_referents.store_referents(obj, "exiled", [cost_referents.referent_record(victim)])  # RULE 608.2h
                self.rules.exile(victim)
                self.state.track_exiled_with(obj, victim)  # RULE 607.2a: "a card exiled with it" (Redemptor Dreadnought)
        if cost.behold:
            # RULE 701.4a (PAR-29): reveal a matching permanent/hand card if
            # one exists. Non-blocking — `_can_pay_additional_cast_cost`
            # never rejects a behold cost (the "or pay {N}" alternative is
            # the documented-dropped half), so this is a best-effort reveal:
            # a `behold` returning False just means nothing was revealed.
            self.rules.behold(player, cost.behold, source=obj)
        if cost.blight:
            # RULE 701.68 (PAR-29): "blight N or pay {M}" as an additional
            # cast cost (Bogslither's Embrace/Wild Unraveling). Same
            # non-blocking, "or pay {M}"-dropped treatment as `behold`:
            # `_can_pay_additional_cast_cost` never rejects it, so this is
            # best-effort — auto-picking the least-harmful creature since
            # payment can't pause for a chooser. A player with no creature
            # simply pays nothing (the {M} they'd owe isn't modeled).
            self.rules.blight(player, cost.blight, source=obj, interactive=False)
        if cost.behold_exile:
            # RULE 701.4a (PAR-30): "behold a `<type>` and exile it." (the
            # Lorwyn "Champion" cycle). `_can_pay_additional_cast_cost`
            # already refused the cast if nothing matched, so a candidate
            # exists here. Exile it and stamp its id onto the spell — which
            # is the same `GameObject` once it enters the battlefield
            # (`casting_mixin._resolve_permanent_spell` adds ``obj`` itself),
            # so the card's own `LEAVES_BATTLEFIELD` `return_linked_exile`
            # trigger can hand it back (RULE 400.7: new object on return).
            victim = self._behold_exile_candidate(player, obj, cost.behold_exile)
            if victim is not None:
                self.state.fire_event(GameEvent(
                    EventType.BEHELD,
                    player_id=player.id, controller_id=player.id,
                    instance_id=victim.instance_id, quality=cost.behold_exile,
                ))
                self.rules.exile(victim)
                obj.linked_exile_id = victim.instance_id
                self.state.track_exiled_with(obj, victim)
        if cost.behold_two_shared_type:
            # RULE 701.4a (PAR-30, Celestial Reunion): "choose a creature type
            # and behold two creatures of that type." Optional — only reached
            # here when `pay_additional` (the guard at the top of this method
            # returned early otherwise). Stamp the chosen type so the
            # resolving search can put the found creature onto the
            # battlefield if it matches (RULE 700.6-adjacent, `chosen_type`,
            # the field the RULE 601.2b enter-time creature-type choice
            # already uses).
            chosen = self._behold_two_shared_type(player, obj)
            if chosen is not None:
                obj.chosen_type = chosen
                self.state.fire_event(GameEvent(
                    EventType.BEHELD,
                    player_id=player.id, controller_id=player.id,
                    quality=chosen,
                ))
    def _exile_hand_card_candidate(
        self, player: Player, color: str, exclude: Optional[GameObject] = None
    ) -> Optional[GameObject]:
        """A hand card of ``color`` (WUBRG letter) to pay a RULE 118.9
        "exile a `<color>` card from your hand" alternative cost (Force of
        Will/Negation/Vigor, MEC-15) — an auto-choice, the same non-
        interactive first-match convention `_return_to_hand_candidate`/
        `_sacrifice_candidate` use. ``exclude`` keeps the spell's own hand
        copy of itself out of its own pool, mirroring `_discard_cost_pool`'s
        identical reasoning: its alt cost can't be paid by exiling itself.
        """
        for card_obj in player.hand:
            if card_obj is exclude:
                continue
            if color in card_obj.colors:
                return card_obj
        return None
    def _exile_hand_card_color_count_candidates(
        self, player: Player, count: int, color: str, exclude: Optional[GameObject] = None
    ) -> Optional[list[GameObject]]:
        """PAR-19: ``count`` hand cards of ``color`` to pay a "exile N
        `<color>` cards from your hand rather than pay this spell's mana
        cost" alt-cast cost (Soul Spike/Sunscour/Allosaurus Rider-shaped) —
        the counted sibling of `_exile_hand_card_candidate`, same auto-pick-
        the-first-matches convention `cast_alt_cost_payment.picked_objects`
        uses for its own counted alt-cast cost. ``None`` (not payable) if
        fewer than ``count`` are eligible.
        """
        pool = [
            card_obj for card_obj in player.hand
            if card_obj is not exclude and color in card_obj.colors
        ]
        return pool[:count] if len(pool) >= count else None
    def _discard_land_type_candidate(
        self, player: Player, land_type: str, exclude: Optional[GameObject] = None
    ) -> Optional[GameObject]:
        """PAR-19: a hand card of the named basic land type to pay a
        "discard a `<land type>` card rather than pay this spell's mana
        cost" alt-cast cost (Abolish/Flameshot/Outbreak/Snag) — the
        discard-zone sibling of `_exile_hand_card_candidate`, matched by
        land subtype the same way `continuous.has_subtype` would (checked
        directly against the type line here rather than through that
        battlefield-only helper, since a hand card never goes through
        `continuous.recompute`).
        """
        word = land_type.strip().capitalize()
        for card_obj in player.hand:
            if card_obj is exclude:
                continue
            if card_obj.card.is_land and word in card_obj.card.type_line:
                return card_obj
        return None
    def _dash_cost_adjusted(self, player: Player, obj: GameObject, cost: "ActivationCost") -> "ActivationCost":
        """PAR-256: RULE 702.109 -- ``obj``'s own Dash cost (its ``alt_cast_cost``) after "dash costs you pay cost {N}
        less" statics; any other alternative cost passes through untouched."""
        if not getattr(obj, "dash", False) or cost is not getattr(obj, "alt_cast_cost", None):
            return cost
        return dataclasses.replace(cost, mana=self._keyword_cost_adjusted(cost.mana, "dash", player, obj))

    def _printed_alternative_cast_applies(self, player, obj, card) -> bool:
        """Whether ``obj`` is cast from its graveyard/exile only through a keyword that is itself an alternative cost
        (flashback, escape, foretell, plot), so a granted alternative cost cannot be added (RULE 118.9a)."""
        if obj in player.graveyard:
            return (self._graveyard_cast_keyword(obj) is not None
                    and not self._graveyard_cast_permission(player, obj, card))
        if obj in player.exile:
            return self._can_cast_foretold(player, obj) or self._has_plot_permission(player, obj)
        return False

    def _granted_alt_cost_adjusted(self, player, obj, cost, printed=False, tax=None):
        """RULE 601.2f / 118.9d: an alternative cost is still raised and lowered by cost modifiers (commander tax,
        "spells cost {1} more"). Applies to a *granted* alternative cost (`continuous.granted_alt_cast_cost_for`) and,
        with ``printed=True``, to ``obj``'s own printed one (Force of Will, a Trap, Fireblast: BUG-90). Payments that
        already folded the modifiers in (Emerge, Offering, Splice/Replicate) are passed through untouched."""
        if not (getattr(cost, "granted", False) or printed):
            return cost
        # RULE 903.8: the commander tax is an additional cost whatever the cost basis, added once here as the ordinary path does.
        # RULE 601.2f: the tax is part of the total the reductions then lower.
        mana = self._adjust_cost(
            cost.mana.increase_generic(self.commander_tax(player, obj) if tax is None else tax), player, obj)
        adjusted = dataclasses.replace(cost, mana=mana)
        for carried in ("grant_key", "granted"):  # dynamic attributes `dataclasses.replace` does not copy
            if hasattr(cost, carried):
                setattr(adjusted, carried, getattr(cost, carried))
        return adjusted

    def _printed_alt_cost_pre_adjusted(self, obj, cost) -> bool:
        """Whether ``cost`` is ``obj``'s own printed `alt_cast_cost` that no earlier step has already adjusted."""
        return (cost is getattr(obj, "alt_cast_cost", None)
                and not getattr(obj, "_splice_alternative", False)
                and not getattr(obj, "_replicate_alternative", False))

    def _free_cast_cost(self, player: Player, obj: GameObject, kicked: Any = 0, kicker_x: int = 0,
                        buyback: bool = False, x: int = 0, pay_additional: bool = False) -> Optional["ManaCost"]:
        """RULE 118.9d / 601.2f: what a cast "without paying its mana cost" still costs after cost increases (Thalia's
        {1}) and the optional additional costs it pays (RULE 118.9: Kicker 702.33a, Buyback 702.27a); ``None`` when nothing
        is owed. Reductions cannot push a zero cost below zero (RULE 118.7)."""
        if replicate_mechanic.has_added_cost(obj):
            return None  # its added cost is priced and paid by the replicate branch
        base = self._cast_additions_mana(
            ManaCost.parse("{0}").increase_generic(self.commander_tax(player, obj)), player, obj,
            kicked=kicked, kicker_x=kicker_x, buyback=buyback, x=x, pay_additional=pay_additional)
        cost = self._adjust_cost(base, player, obj)
        return cost if cost.symbols else None

    def _cast_additions_mana(self, base: "ManaCost", player: Player, obj: GameObject, *, kicked: Any, kicker_x: int,
                             buyback: bool, x: int, pay_additional: bool) -> "ManaCost":
        """``base`` plus the mana of the additional costs this cast pays: Kicker and Buyback (RULE 702.33a, 702.27a) and the
        spell's own additional mana ("pay {B}" of "forage or pay {B}", a waterbend; RULE 601.2b)."""
        base = self._add_kicker_and_buyback_mana(base, player, obj, kicked=kicked, kicker_x=kicker_x, buyback=buyback)
        add_cost = getattr(obj, "additional_cast_cost", None)
        if add_cost is not None and add_cost.mana.symbols:
            optional = getattr(obj, "additional_cast_cost_optional", False)
            if (add_cost.sacrifice_or_mana and not pay_additional) or (
                    not add_cost.sacrifice_or_mana and (not optional or pay_additional)):
                base = base.add(add_cost.mana.with_x(x) if add_cost.mana.has_variable else add_cost.mana)
        return base

    @staticmethod
    def _with_extra_mana(cost: "ActivationCost", extra: "ManaCost") -> "ActivationCost":
        """``cost`` with ``extra`` mana added, keeping the dynamic grant attributes `dataclasses.replace` drops."""
        added = dataclasses.replace(cost, mana=cost.mana.add(extra))
        for carried in ("grant_key", "granted"):
            if hasattr(cost, carried):
                setattr(added, carried, getattr(cost, carried))
        return added

    def _alt_cast_additions(self, player: Player, obj: GameObject, kicked: Any = 0, kicker_x: int = 0,
                            buyback: bool = False, x: int = 0, pay_additional: bool = False) -> Optional["ManaCost"]:
        """RULE 118.9d (BUG-110): an alternative cost replaces only the mana cost, so the mana of Kicker, Buyback and the
        spell's own additional cost is owed on top of it; ``None`` when there is none. The commander tax and the cost
        modifiers are already in the alternative cost's own adjustment (`_granted_alt_cost_adjusted`)."""
        if getattr(obj, "_splice_alternative", False) or getattr(obj, "_replicate_alternative", False):
            return None  # the splice / replicate alternative already carries its added mana
        extra = self._cast_additions_mana(ManaCost(), player, obj, kicked=kicked, kicker_x=kicker_x,
                                          buyback=buyback, x=x, pay_additional=pay_additional)
        return extra if extra.symbols else None

    def _can_pay_alt_cast_cost(
        self, player: Player, obj: GameObject, cost: Optional["ActivationCost"], extra: Optional["ManaCost"] = None,
    ) -> bool:
        """RULE 118.9: whether ``player`` can pay ``obj``'s own
        `GameObject.alt_cast_cost` right now — the payment half of
        `can_cast`'s ``alt_cost=True`` branch. The *gate* half
        (`GameObject.alt_cast_condition`, Force of Negation/Vigor's own "if
        it's not your turn") is checked separately by the caller, via
        `condition_query.free_cast_condition_holds`.
        """
        if cost is None or cost.sacrifices_a_group:
            return False
        printed = self._printed_alt_cost_pre_adjusted(obj, cost)
        cost = self._granted_alt_cost_adjusted(player, obj, self._dash_cost_adjusted(player, obj, cost), printed)
        splice_alternative = (getattr(obj, "_splice_alternative", False)
                              or getattr(obj, "_replicate_alternative", False))
        if splice_alternative:
            cost = dataclasses.replace(cost, mana=self._adjust_cost(cost.mana, player, obj))
        if extra is not None:
            cost = self._with_extra_mana(cost, extra)  # RULE 118.9d: Kicker etc. on top of the alternative cost
        if cost.mana.symbols and not player.mana_pool.can_pay(
            cost.mana, **(splice.payment_options(self.state, player, obj, cost.mana) if splice_alternative
                          else {"life_available": player.life, "require_source_kind": cost.mana_source_kind}),
        ):
            # "You may pay {R}{G} rather than pay this spell's mana cost."
            # (the Bringer cycle/Admiral's Order-shaped RULE 118.9 family) —
            # a genuinely *different* fixed mana cost, not "no mana cost"
            # (`free=True`'s own branch, which is why `cast_without_paying`
            # can't be reused unconditionally for every `alt_cost=True`
            # spell — see `_pay_alt_cast_cost`'s matching check below).
            return False
        if cost.pay_life and player.life < cost.pay_life:
            return False
        # RULE 122: "pay eight {E} rather than pay the mana cost" (Nissa, Worldsoul Speaker).
        if cost.pay_energy and player.counters.get("energy", 0) < cost.pay_energy:
            return False
        if cost.others_gain_life and not self._others_gain_life_pool(player, cost.others_gain_life[0]):
            return False
        if cost.return_to_hand and self._return_to_hand_candidate(player, cost.return_to_hand) is None:
            return False
        if cost.sacrifice and self._sacrifice_candidate(player, obj, cost.sacrifice) is None:
            return False
        # ENG-65: every counted/filtered slot must be fillable from distinct permanents.
        if alt_payment.plan_picks(self, player, obj, cost, [])[1] == []:
            return False
        if cost.exile_hand_card_color and self._exile_hand_card_candidate(
            player, cost.exile_hand_card_color, exclude=obj
        ) is None:
            return False
        if cost.exile_hand_card_color_count:
            count, color = cost.exile_hand_card_color_count
            if self._exile_hand_card_color_count_candidates(player, count, color, exclude=obj) is None:
                return False
        if cost.discard_land_type and self._discard_land_type_candidate(
            player, cost.discard_land_type, exclude=obj
        ) is None:
            return False
        if cost.tap_others:
            count, subtype = cost.tap_others
            if count == TAP_OTHERS_X:
                # ENG-69: an alternative cast announces only fixed tap counts (`cast_alt_cost_payment.alt_cost_slots`);
                # an X count would be paid by nothing, so refuse it rather than cast for free.
                return False
            if self._resolve_tap_others(player, obj, count, subtype, None) is None:
                return False
        # PAR-30: "collect evidence N rather than pay the mana cost"
        # (Conspiracy Unraveler's board-wide grant — `continuous.
        # granted_alt_cast_cost_for`).
        if cost.collect_evidence and not self.rules.collect_evidence_possible(
            player, cost.collect_evidence
        ):
            return False
        return True
    def _others_gain_life_pool(self, player: Player, scope: str) -> list[Player]:
        """PAR-299 (Invigorate cycle, RULE 118.9 / 118.3): the players an alternative or splice cost "have an opponent /
        each other player gain N life" could make gain life; ``[]`` when it can't be paid. A player who "can't gain life"
        (a standing static, or a this-turn prevention) can't be made to (Invigorate ruling); a replaced gain can. For
        "an opponent" that is every living opponent able to gain it (the caster picks one, BUG-106); "each other player"
        needs every one of them able to, and then is all of them."""
        others = [p for p in self.state.living_players() if p.id != player.id]
        able = [p for p in others if not continuous.life_gain_prohibited_for(self.state, p)
                and not any(getattr(e, "life_gain_prevention_shield", False) for e in p.player_effects)]
        if scope == keyword_costs.OPPONENT_SCOPE:
            return able
        return able if others and len(able) == len(others) else []

    def _others_gain_life_recipients(self, player: Player, scope: str, chosen_id: Optional[str] = None) -> list[Player]:
        """The players one "gain N life" payment gives life to. "An opponent" is the caster's announced ``chosen_id``
        (RULE 601.2b, BUG-106); only a single eligible opponent needs no announcement. With several eligible and none
        named the engine does not pick for the caster: it refuses."""
        pool = self._others_gain_life_pool(player, scope)
        if scope != keyword_costs.OPPONENT_SCOPE:
            return pool
        if chosen_id is None and len(pool) == 1:
            return pool
        picked = [p for p in pool if p.id == chosen_id]
        if not picked:
            raise ValueError("Choose which opponent gains the life")
        return picked

    def _pay_others_gain_life(self, player: Player, obj: GameObject, owed: tuple[str, int], slot: str) -> None:
        """RULE 118.3 / 601.2b: pay "an opponent / each other player gains N life". The opponents were announced with the
        cast (`_choose_gain_life_opponents`), one per payment of this ``slot``, so two spliced costs may name different
        opponents; a payer reached without an announcement falls back to the sole eligible opponent."""
        scope, amount = owed
        announced = (getattr(obj, GAIN_LIFE_OPPONENTS_ATTRIBUTE, None) or {}).get(slot)
        if scope == keyword_costs.OPPONENT_SCOPE and announced:
            payments = announced
        else:
            payments = [(None, amount)]
        for chosen_id, gain in payments:
            for recipient in self._others_gain_life_recipients(player, scope, chosen_id):
                self.rules.gain_life(recipient, gain)  # RULE 118.3: a replaced gain (Sulfuric Vortex) still pays the cost

    @splice.with_splice
    @replicate_mechanic.with_replicate
    def _owed_gain_life_payments(
        self, player: Player, obj: GameObject, face: str = "front", free: bool = False, alt_cost: bool = False,
        kicked: Any = 0, buyback: bool = False, entwine: bool = False, pay_additional: bool = False,
        splice_ids: Optional[list[int]] = None, replicate: Optional[list[int]] = None,  # announced by the wrappers above
    ) -> list[tuple[str, int]]:
        """BUG-106 / RULE 118.9, 601.2b: every "an opponent gains N life" payment this cast owes, in payment order, as
        ``(slot, amount)``: the alternative cost's, then the printed additional cost's, then each Kicker / Buyback / Entwine /
        Splice / Replicate payment's own. Each is a separate cost, so each names its own opponent (a free cast still owes the
        additional ones, RULE 118.9)."""
        opponent = keyword_costs.OPPONENT_SCOPE
        owed: list[tuple[str, int]] = []
        alt = alt_payment.announced_alt_cost(self, player, obj, {"alt_cost": alt_cost})
        if alt is not None and alt.others_gain_life and alt.others_gain_life[0] == opponent:
            owed.append((ALT_GAIN_LIFE_SLOT, alt.others_gain_life[1]))
        printed = getattr(obj, "additional_cast_cost", None)
        paying_printed = pay_additional or not getattr(obj, "additional_cast_cost_optional", False)
        if printed is not None and paying_printed and printed.others_gain_life and printed.others_gain_life[0] == opponent:
            owed.append((ADDITIONAL_GAIN_LIFE_SLOT, printed.others_gain_life[1]))
        for extra in self._keyword_additional_costs(obj, kicked, buyback, entwine):
            if extra.others_gain_life and extra.others_gain_life[0] == opponent:
                owed.append((ADDITIONAL_GAIN_LIFE_SLOT, extra.others_gain_life[1]))
        return owed

    def _offer_cast_life_gain_opponent(self) -> None:
        pending = self.state.pending_cast_payment
        player = self.state.player_by_id(pending["player_id"])
        obj = self.state.find_object(pending["instance_id"])
        pool = self._others_gain_life_pool(player, keyword_costs.OPPONENT_SCOPE)
        if not pool:
            self.state.pending_cast_payment = None
            raise ValueError(f"{player.id} cannot pay for {obj.name}")
        self.rules._offer_cast_life_gain_opponent(pool, pending["amounts"][len(pending["chosen"])], obj.name)

    def _resume_cast_payment(self, choice_kind: str) -> None:
        """Continue the suspended cast (`GameState.pending_cast_payment`) after the answer to ``choice_kind``."""
        if choice_kind == "cast_life_gain_opponent":
            self._resume_cast_life_gain_opponent()  # BUG-106
        else:
            self._resume_cast_pip_life_payment()

    def _resume_cast_life_gain_opponent(self) -> None:
        """Ask for the next opponent, or (the last one named) cast with every announced opponent."""
        pending = self.state.pending_cast_payment
        if len(pending["chosen"]) < len(pending["amounts"]):
            self._offer_cast_life_gain_opponent()
            return
        self.state.pending_cast_payment = None
        cast = self.cast_spell
        if pending.get("resolution_play"):
            self.rules.open_choice(pending["resolution_play"])
            cast = self.play_resolution_card
        cast(self.state.player_by_id(pending["player_id"]), self.state.find_object(pending["instance_id"]),
             gain_life_opponent_ids=list(pending["chosen"]), **pending["kwargs"])

    def _pay_alt_cast_cost(
        self, player: Player, obj: GameObject, cost: Optional["ActivationCost"], tax: Optional[int] = None,
        extra: Optional["ManaCost"] = None,
    ) -> Optional[dict]:
        """Pay ``obj``'s RULE 118.9 alternative cost, assumed already
        checked payable by `_can_pay_alt_cast_cost`. ``tax`` is the commander tax read before the spell left the
        command zone (RULE 903.8); ``None`` reads it live."""
        if cost is None:
            return
        printed = self._printed_alt_cost_pre_adjusted(obj, cost)
        cost = self._granted_alt_cost_adjusted(player, obj, self._dash_cost_adjusted(player, obj, cost), printed, tax)
        splice_alternative = (getattr(obj, "_splice_alternative", False)
                              or getattr(obj, "_replicate_alternative", False))
        if splice_alternative:
            cost = dataclasses.replace(cost, mana=self._adjust_cost(cost.mana, player, obj))
        if extra is not None:
            cost = self._with_extra_mana(cost, extra)  # RULE 118.9d: Kicker etc. on top of the alternative cost
        splice_payment = None
        if splice_alternative:
            splice_payment = splice.pay_added_mana(self.rules, player, obj, cost.mana)
        elif cost.mana.symbols:
            life_spent = player.mana_pool.pay(
                cost.mana, life_available=player.life, require_source_kind=cost.mana_source_kind,
            )
            if life_spent:
                self.rules.lose_life(player, life_spent, cause="cost")
        if cost.pay_life:
            self.rules.lose_life(player, cost.pay_life, cause="cost")
        if cost.pay_energy:
            self.rules.add_player_counters(player, -cost.pay_energy, "energy")
        if cost.others_gain_life:
            self._pay_others_gain_life(player, obj, cost.others_gain_life, ALT_GAIN_LIFE_SLOT)
        grant_key = getattr(cost, "grant_key", None)
        if grant_key is not None:  # a "once during each of your turns" granted alternative cost is spent
            self.state.once_per_turn_grants_used[grant_key] = self.state.internal_turn.number
        # ENG-65 / RULE 601.2b-h: the permanents come from the caster's announced picks
        # (`cast_alt_cost_payment`); only a non-interactive caller (no picks) falls back to the first eligible.
        paid = alt_payment.picked_objects(self, player, obj, cost, getattr(obj, alt_payment.PICKS_ATTRIBUTE, None))
        for bounced in paid[alt_payment.RETURN] + paid[alt_payment.RETURN_COUNT]:
            if cost.return_to_hand == "sneak_attacker":
                obj.cast_via_sneak = True
                obj.sneak_defender = dict(bounced.combat_defender) if bounced.combat_defender else None
            self.rules.return_to_hand(bounced)
        if cost.sacrifice and cost.sacrifice in (SACRIFICE_SELF, SACRIFICE_ENCHANTED):
            victim = self._sacrifice_candidate(player, obj, cost.sacrifice)  # a fixed permanent, never a choice
            if victim is not None:
                self.rules.put_into_graveyard(victim)
        for victim in paid[alt_payment.SACRIFICE] + paid[alt_payment.SACRIFICE_COUNT] + paid[alt_payment.SACRIFICE_FILTER]:
            self.rules.put_into_graveyard(victim)
        # ENG-69: the pitched / discarded cards and the tapped permanents are the caster's announced picks too.
        for victim in paid[alt_payment.EXILE_HAND] + paid[alt_payment.EXILE_HAND_COUNT]:
            if cost.exile_hand_card_mana_value_x:
                # RULE 107.3 (the Shoal cycle): the exiled card's mana value is the spell's X, announced with the cost.
                self._alt_cast_announced_x = victim.mana_value
            self.rules.exile(victim)  # RULE 118.9: the pitched card is exiled (public there)
        for victim in paid[alt_payment.DISCARD_LAND]:
            self.rules.discard_specific(victim, cause=obj)
        for tapped in paid[alt_payment.TAP_OTHERS]:
            self.rules.set_tapped(tapped, True, tapper_id=player.id)
        if cost.collect_evidence:
            # PAR-30 (Conspiracy Unraveler's granted alt cost): the cards the caster announced (BUG-108); a caller with
            # nobody to ask gets the highest mana values first.
            self.rules.collect_evidence(player, cost.collect_evidence, chosen=getattr(obj, "alt_evidence_victims", None))
        return splice_payment
    def _return_to_hand_count_pool(self, player: Player, subtype: str) -> list[GameObject]:
        """Every permanent ``player`` controls that can be named for a counted "return N `<Type>`s" alt-cast cost
        (ENG-65: the caster picks from this pool). ``"basic land"`` is RULE 205.4a's supertype qualifier, matched by
        ``is_land`` plus the printed "Basic" word rather than a subtype."""
        if subtype == "basic land":
            return [o for o in self.state.permanents_controlled_by(player.id)
                    if o.card.is_land and o.has_supertype("basic")]
        return [o for o in self.state.permanents_controlled_by(player.id) if continuous.has_subtype(o, subtype)]
    @staticmethod
    def _graveyard_card_matches_word(card_obj: GameObject, word: str, type_line: str) -> bool:
        """Whether a graveyard card fits one word of an "exile N <word> cards from your graveyard" cost: a colour (RULE 105.1),
        a creature type (RULE 702.73a: Changeling counts) or a card type."""
        if word == "colorless":
            return not card_obj.colors
        if word in continuous.COST_COLOR_WORDS:
            return continuous.COST_COLOR_WORDS[word] in (card_obj.colors or ())
        if word in continuous.CREATURE_SUBTYPES:
            return continuous.has_subtype(card_obj, word)
        return word in type_line

    def _graveyard_exile_cost_candidates(
        self, player: Player, count: int, filter_word: Optional[str], exclude: Optional[GameObject] = None,
    ) -> list[GameObject]:
        """Up to ``count`` cards from ``player``'s graveyard eligible to pay
        a RULE 601.2b "exile N [<type>] cards from your graveyard" cost
        (PAR-41). ``filter_word`` ("creature") narrows by main type; ``None``
        accepts any card. Returns the first matches: this is the eligible
        pool and the non-interactive fallback; a caster's own pick is
        validated against it by `_resolve_graveyard_cast_exile` (BUG-54).
        """
        out: list[GameObject] = []
        # ENG-51: an either-type filter ("instant_or_sorcery") — any half.
        words = filter_word.split("_or_") if filter_word else []
        for card_obj in player.graveyard:
            if card_obj is exclude:
                continue  # RULE 601.2b: a graveyard cast cannot exile the spell it is casting ("another")
            type_line = card_obj.card.type_line.lower()
            # RULE 702.73a: creature types include Changeling in graveyards,
            # as well as any current outside-battlefield subtype changes.
            # RULE 105.1: a colour word ("exile X blue cards from your graveyard") names the card's colours.
            if words and not any(self._graveyard_card_matches_word(card_obj, word, type_line) for word in words):
                continue
            out.append(card_obj)
            if len(out) >= count:
                break
        return out

    def _pay_retrace_discard(self, player: Player, cause: Optional[GameObject] = None) -> None:
        """RULE 702.81a: discard one land card from ``player``'s hand as an
        additional cost of casting via Retrace. Auto-picks the first land
        card — the same non-interactive MVP simplification
        `_pay_escape_graveyard_cost` and the additional-cost payers make.
        """
        victim = next((c for c in player.hand if getattr(c, "is_land", False)), None)
        if victim is not None:
            self.rules.discard_specific(victim, cause=cause)

    def _pay_escape_graveyard_cost(self, player: Player, victims: list[GameObject], source: Optional[GameObject] = None) -> None:
        """RULE 702.138b: exile other cards from ``player``'s
        graveyard as part of casting via Escape. ``victims`` are the caster's
        validated picks (BUG-54; `_resolve_graveyard_cast_exile` falls back to
        the first cards when none were named) and never include the escaping
        card itself.
        """
        with self.state.simultaneous():
            for victim in victims:
                self.rules.exile(victim)
                if source is not None:
                    self.state.track_exiled_with(source, victim)
