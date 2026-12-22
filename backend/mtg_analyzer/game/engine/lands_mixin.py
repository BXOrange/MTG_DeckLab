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

from .. import linked_exile

import itertools
from copy import copy
from contextlib import contextmanager
from typing import Any, Optional

from ...models.cards.card import Card
from ...models.game.events import EventType, GameEvent
from ...models.game.game_object import GameObject, Zone
from ...models.game.game_state import GameState, StackItem
from ...models.mana.mana_cost import ManaCost
from ...models.game.player import Player
from .. import combat, condition_query, continuous, durations, face_down, static_conditions, variants
from ...models.decks import formats as game_format
from ...models.decks.formats import GameFormat, get_format
from ..costs import (
    DISCARD_HAND,
    PAY_LIFE_X,
    REMOVE_COUNTERS_ANY,
    REMOVE_COUNTERS_X,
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
from ..targeting import (
    TargetSpec,
    ability_target_specs,
    all_requirements_satisfiable,
    legal_targets,
    partition_targets,
    requirements_with_targets,
    resolved_count,
    spell_target_specs,
)
from ..graveyard_cast import has_targeted_graveyard_permission, graveyard_cast_grant_for, graveyard_land_play_grant_for, has_temporary_graveyard_play_permission
from ..top_library import (
    may_cast_flash_from_top_of_library,
    may_cast_spell_from_top_of_library,
    may_play_land_from_top_of_library,
    record_top_library_use,
    top_library_life_payment_required,
    top_library_sacrifice_type,
)

#: Maximum hand size enforced at cleanup (RULE 402.2 / 514.1).


class LandsMixin:
    """Playing lands and casting from a non-hand zone (exile/graveyard/library)."""

    def can_play_land(self, player: Player, obj: GameObject, face: str = "front") -> bool:
        card = self._face_card(obj, face)
        if continuous.land_play_prohibited(self.state, player, card):
            return False  # RULE 305.1 / 101.2: a prohibition beats every permission to play a land.
        from ..sideboard import outside_play_grant_for
        resolution = self.state.resolution_play_choice
        if (self._has_resolution_play_permission(player, obj) and resolution
                and (resolution.get("only_spells") or resolution.get("allowed_spell_types"))):
            return False  # RULE 608.2g: permission to cast a spell does not permit a land play.
        # RULE 505.5b: from hand, always — or from the top of the library
        # (Oracle of Mul Daya-shaped) when some permanent grants that.
        in_playable_zone = (
            obj in player.hand
            or outside_play_grant_for(self.state, player, obj, card) is not None
            or self._has_resolution_play_permission(player, obj)
            or (obj.zone in (Zone.EXILE, Zone.GRAVEYARD, Zone.LIBRARY)
                and obj.instance_id not in self.state.temp_play_spells_only
                and self._has_temp_play_permission(obj, player, face=face))
            or (
                bool(player.library)
                and obj is player.library[-1]
                and may_play_land_from_top_of_library(player, self.state, card)
            )
            or (
                obj.zone == Zone.EXILE
                and obj.instance_id not in self.state.temp_play_spells_only
                and (
                    self._has_temp_play_permission(obj, player, face=face)
                    or self._has_conditional_exile_permission(obj, player, face=face, land=True)
                )
            )
            or (
                obj.zone == Zone.GRAVEYARD
                and obj in player.graveyard
                and (self._mayhem_land_permission(obj)
                     or has_temporary_graveyard_play_permission(player, self.state)
                     or graveyard_land_play_grant_for(player, self.state, card) is not None)
            )
        )
        return (
            card is not None
            and player is self.state.active_player
            and (self._has_resolution_play_permission(player, obj)
                 or (self._in_main_phase() and not self.state.stack))
            and player.lands_played_this_turn + player.land_drops_given_up_this_turn < (
                player.max_lands_per_turn
                + continuous.extra_land_plays_for(self.state, player)
                + player.extra_land_plays_this_turn
            )
            and in_playable_zone
            and card.is_land
        )
    def play_land(self, player: Player, obj: GameObject, face: str = "front") -> GameObject:
        """Play a land from hand (RULE 505.5b — a special action, no stack).

        ``face="back"`` plays a modal DFC's back face instead (RULE 712.9) —
        legal only when that face is itself a land; the front/back choice is
        made once, here, by rebinding ``obj`` onto the back `Card` before the
        rest of this method (which then reads ``obj.card`` exactly as for any
        other land) runs unchanged.

        RULE 601.2b's "as this land enters, choose a creature type/color"
        (Cavern of Souls/Unclaimed Territory-shaped) must be resolved
        *before* the land actually joins the battlefield — the same
        ordering `RulesEngine._resolve_permanent_spell` already gives a
        cast creature/artifact's own `enter_choice_effects`. A land never
        goes through that method at all (RULE 505.5b is a special action,
        not a cast spell going on the stack), so `_offer_enter_choices` is
        called directly here; ``_finish`` is its continuation, mirroring
        `_resolve_permanent_spell`'s own split between "things that don't
        need the choice answered yet" (already done above) and "things
        that do" (deferred into here).
        """
        if not self.can_play_land(player, obj, face=face):
            raise ValueError(f"{player.id} cannot play {obj.name} now")
        chosen_card = self._face_card(obj, face)
        graveyard_grant = (
            graveyard_land_play_grant_for(player, self.state, chosen_card)
            if obj.zone == Zone.GRAVEYARD else None
        )
        if obj.zone is None:
            from ..sideboard import outside_play_grant_for
            graveyard_grant = outside_play_grant_for(self.state, player, obj, chosen_card)
        # Zone-agnostic (not just hand) so a land can be played from the top
        # of the library (Oracle of Mul Daya-shaped, `can_play_land` above) —
        # ``obj.zone`` is always accurate (set on creation/every zone move),
        # the same "read the object's own zone" idiom
        # `RulesEngine._remove_from_current_zone` uses for casting.
        from_zone = obj.zone.value if obj.zone is not None else 'outside_game'
        if from_zone == "library":
            record_top_library_use(player, self.state, chosen_card, land=True)
        self.rules._remove_from_current_zone(self.state.player_by_id(obj.owner_id), obj)
        obj.reset_as_new_object()
        if face == "back":
            self.rules.switch_to_face(obj, chosen_card)
        obj.controller_id = player.id
        obj.face_down_in_exile = False

        self.state.pending_land_entry = {
            "obj": obj, "player_id": player.id, "from_zone": from_zone, "grant": graveyard_grant,
        }
        def _after_copy_choice() -> None:
            self.rules._offer_enter_choices(obj, lambda: self.rules._finish_land_entry(self.state.pending_land_entry))

        if obj.enter_as_copy_effects:
            # RULE 614.1c / 707.9: "you may have this land enter [tapped] as a copy of any land" (Vesuva) is answered
            # first, like the spell path -- a copy takes the copied land's text, so its own "as ~ enters" choices are
            # the ones to offer afterwards.
            self.rules._offer_enter_as_copy(obj, _after_copy_choice)
        else:
            _after_copy_choice()
        return obj
    @staticmethod
    def _castable_from_exile(obj: GameObject) -> bool:
        """Whether an object sitting in exile is castable from there.

        Two independent cases: an Adventure creature exiled by its own
        spell half (RULE 716.3d, flagged `adventure_castable`), or a
        prepared copy (RULE 723.3c) — the copy's mere presence in exile
        already proves it's still valid, since `RulesEngine.
        _remove_stranded_tokens` reaps it the instant its source stops
        being prepared/on the battlefield, so no extra freshness check is
        needed here beyond the `prepared_source_id` link existing.
        """
        return obj.adventure_castable or obj.prepared_source_id is not None

    def _mayhem_land_permission(self, obj: GameObject) -> bool:
        from ..mayhem import permits_land
        return permits_land(self.state, obj)
    def _has_temp_play_permission(self, obj: GameObject, player: Player, face: Optional[str] = None) -> bool:
        """RULE 601.3: a temporary "you may play this card" permission
        for its recorded zone visit, including graveyard and library
        (Light Up the Stage-shaped impulsive draw,
        `RulesEngine.exile_with_play_permission`,
        `GameState.temp_play_permissions`) — swept once its "until the end
        of your next turn" (or, Ragavan/Mnemonic Betrayal-shaped, "until
        end of turn") window lapses (`_step_cleanup`), so mere presence
        here means "still valid" without re-checking the turn number.

        Also checks `GameState.temp_play_permission_player`: the permission
        belongs to a *specific* player, not to whoever's zone the card
        happens to sit in (Ragavan exiles from the player it damaged, but
        only its own controller may cast the result) — an absent entry
        (an older snapshot predating that dict, or a caller that never set
        it) defaults to "anyone may", matching every pre-existing single-
        player grant's behaviour.
        """
        if obj.instance_id not in self.state.temp_play_permissions:
            return False
        clock = self.state.temp_play_permission_clocks.get(obj.instance_id)
        if clock:
            from ..durations import play_clock_expired
            if play_clock_expired(self.state, obj, clock):
                self.state.temp_play_permission_clocks.pop(obj.instance_id, None)
                self.state.temp_play_permissions.pop(obj.instance_id, None)
                return False
            if clock.get("next_turn_only") and not (
                self.state.active_player.id == clock["duration_data"]["player_id"]
                and self.state.internal_turn.number > clock["duration_data"]["turn"]
            ):
                return False
        visit = self.state.temp_play_permission_visits.get(obj.instance_id)
        if visit is not None and obj.zone_incarnation != visit:
            return False
        filt = self.state.temp_play_permission_filters.get(obj.instance_id)
        if filt and face is not None:
            card = self._face_card(obj, face)
            if card is None:
                return False
            selected = copy(obj)
            selected.card = card
            selected.reset_derived()
            if not combat.matches_object_filter(selected, filt, state=self.state):
                return False
        holder_id = self.state.temp_play_permission_player.get(obj.instance_id)
        return holder_id is None or holder_id == player.id
    def _has_conditional_exile_permission(self, obj: GameObject, player: Player,
                                          face: Optional[str] = None, land: Optional[bool] = None) -> bool:
        """"You may cast this card from exile as long as `<condition>`."
        (Lukka, Coppercoat Outcast) — `GameState.exile_cast_condition`'s
        standing, never-turn-swept sibling of `_has_temp_play_permission`;
        see that field's own docstring for why the two are kept apart.
        """
        card = self._face_card(obj, face) if face is not None else obj.card
        if linked_exile.play_grant(self.state, player, obj, card=card,
                                   land=card.is_land if land is None else land) is not None:
            return True
        entry = self.state.exile_cast_condition.get(obj.instance_id)
        if entry is None:
            return False
        holder_id, condition = entry
        if holder_id != player.id:
            return False
        source = obj
        if "linked_source_id" in condition:
            source = self.state.find_object(condition["linked_source_id"])
            if (source is None or source.zone != Zone.BATTLEFIELD
                    or source.controller_id != player.id or source.loses_all_abilities
                    or not any(obj is card for card in linked_exile.linked_cards(self.state, source))):
                return False
        return static_conditions.condition_holds(condition, self.state, source, player.id)
    def _graveyard_cast_keyword(self, obj: GameObject) -> Optional[str]:
        """Which alt-cost-from-graveyard keyword ``obj`` carries — ``"flashback"``
        (RULE 702.34) or ``"escape"`` (RULE 702.138) — or ``None``. The two
        share the same "cast from the graveyard for an alternative cost"
        zone gate; only what that cost is (and whether the card is exiled
        after resolving, Flashback only) differs.

        Escape may also be *granted* rather than printed — "Each nonland card
        in your graveyard has escape." (Underworld Breach), a layer-6
        ability grant that no printed keyword scan would ever see, so the
        board is consulted too (`continuous.granted_escape_for`).

        Flashback may likewise be *granted* to one specific graveyard card
        (MEC-24 — "target instant or sorcery card in your graveyard gains
        flashback until end of turn.", Recoup/Snapcaster Mage-shaped) —
        `GameState.temp_flashback_grants`, a resolve-time, turn-scoped,
        per-object marker rather than a continuously-rederived static (the
        granting permanent may leave play or change before the graveyard
        card is ever cast, unlike Underworld Breach's own live grant).
        """
        choice = self.state.resolution_play_choice
        if choice is not None and obj.instance_id in choice["instance_ids"]:
            return None  # This cast uses the resolving effect's permission, not a graveyard keyword's cost.
        params = getattr(obj, "parametric_keywords", None) or {}
        from ..mayhem import available as mayhem_available
        # RULE 613.1f / 113.6: a card that lost all abilities in the graveyard (Yixlid Jailer) has no flashback, escape,
        # retrace, jump-start, harmonize or beam me up of its own; only a grant another effect makes still lets it be cast.
        printed_lost = obj.loses_all_abilities
        if mayhem_available(self.state, obj):
            return "mayhem"
        if "flashback" in params and not printed_lost:
            return "flashback"
        if "escape" in params and not printed_lost:
            return "escape"
        if obj.instance_id in self.state.temp_flashback_grants:
            return "flashback"
        if continuous.granted_escape_for(self.state, obj) is not None:
            return "escape"
        # RULE 702.81: Retrace — a plain (parameterless) keyword, so it
        # sits in `Card.keywords` rather than `parametric_keywords`; also
        # grantable to graveyard cards ("Merfolk and Druid cards in your
        # graveyard have retrace." — Deeproot Historian, `grant_retrace`).
        # Unlike Flashback/Escape it pays the card's *normal* mana cost
        # (`effective_cast_cost`'s default `alt_cost=None` branch) plus a
        # fixed "discard a land card" additional cost, and is not exiled on
        # resolution (MEC-53).
        if obj.is_instant or obj.is_sorcery:
            if (("jump_start" in obj.intrinsic_keywords and not printed_lost)
                    or continuous.zone_keyword_cost(self.state, obj, "jump_start") is not None):
                return "jump_start"
        if "Retrace" in (getattr(obj.card, "keywords", None) or []) and not printed_lost:
            return "retrace"
        if continuous.granted_retrace_for(self.state, obj) is not None:
            return "retrace"
        # RULE 702.196a: Beam me up (printed, or granted to graveyard cards by Scotty, Miracle Worker). Only an instant or
        # sorcery card may be cast this way ("if the resulting spell is an instant or sorcery spell"). It has the lowest
        # precedence: a card that also has Flashback/Escape/Retrace keeps that cost (one alternative cost per cast,
        # RULE 118.9a, and no UI to choose between two graveyard keywords yet).
        if (obj.parametric_keywords.get("harmonize") or {}).get("cost") and not printed_lost:
            return "harmonize"
        if self._beam_me_up_source(obj) is not None:
            return "beam_me_up"
        return None
    #: RULE 702.196a: the two card types a beam me up cast may be (it is cast "if the resulting spell is an instant or sorcery").
    _BEAM_ME_UP_TYPES = frozenset({"instant", "sorcery"})

    def _beam_me_up_source(self, obj: GameObject) -> Optional[object]:
        """Where the beam me up ``obj`` is cast with comes from (RULE 702.196a): ``obj`` itself for its printed one, the
        granting `StaticAbility` for a granted one (Scotty), or ``None`` when it has none (or isn't an instant/sorcery).

        A card with both may be cast either way (RULE 118.9: one alternative cost per cast, the caster's choice). The
        granted one is taken first, since it is the cheaper (the card's own mana cost) -- unless Scotty's exclusion
        leaves no creature to return, when the printed one is the only payable way."""
        if not self._BEAM_ME_UP_TYPES & {t.lower() for t in continuous.card_types_of(obj)}:
            return None
        printed = (obj if "beam_me_up" in (getattr(obj, "parametric_keywords", None) or {})
                   and not obj.loses_all_abilities else None)
        granted = continuous.granted_beam_me_up_for(self.state, obj)
        if granted is not None and (printed is None or self._beam_me_up_pool(obj.owner_id, granted)):
            return granted
        return printed

    def _beam_me_up_cost(self, obj: GameObject) -> Optional["ManaCost"]:
        """RULE 702.196a: the mana part of ``obj``'s beam me up cost -- its printed one, or (granted, Scotty) the
        card's own mana cost. ``None`` when the printed keyword carries no parsed cost (never cast for free)."""
        if self._beam_me_up_source(obj) is not obj:
            return ManaCost.parse(obj.card.mana_cost_string or "{0}")
        param = obj.parametric_keywords["beam_me_up"]
        return ManaCost.parse(str(param["cost"])) if param.get("cost") else None

    def _beam_me_up_pool(self, player_id: str, source: object) -> list[GameObject]:
        """RULE 702.196a/b: the creatures ``player_id`` controls that may be returned to pay a beam me up cost whose
        origin is ``source`` -- all but one that "can't be beamed up" (702.196b, Marooned's host) and, for a granted
        beam me up, the granting permanent when it says so (Scotty "can't be beamed up to cast a spell this way")."""
        params = getattr(source, "params", None)
        excluded = getattr(source, "source", None) if params and params.get("source_cant_be_beamed_up") else None
        return [
            c for c in self.state.battlefield
            if c.controller_id == player_id and c.is_creature and c is not excluded
            and not combat.has(c, continuous.CANT_BE_BEAMED_UP_FLAG)
        ]

    def beam_me_up_return_pool(self, player: Player, obj: GameObject) -> list[GameObject]:
        """The creatures ``player`` may return to pay ``obj``'s beam me up cost (RULE 702.196a), none when ``obj``
        has no beam me up."""
        source = self._beam_me_up_source(obj)
        return [] if source is None else self._beam_me_up_pool(player.id, source)

    def _castable_from_graveyard(self, obj: GameObject) -> bool:
        """Whether an object sitting in a graveyard is castable from there
        (RULE 702.34/702.138) — unlike `_castable_from_exile`, this needs no
        extra per-object flag: the keyword's mere presence is enough, since
        Flashback/Escape are always-available alternative costs, not a
        one-shot grant from some other effect.
        """
        return self._graveyard_cast_keyword(obj) is not None
    def _graveyard_cast_permission(self, player: Player, obj: GameObject, card=None) -> bool:
        """Whether ``obj`` — sitting in ``player``'s own graveyard — is
        castable from there via a standing permission some other permanent
        grants (Lurrus of the Dream-Den-shaped, `game/graveyard_cast.py`) —
        the open-ended sibling of `_castable_from_graveyard`'s closed
        Flashback/Escape keyword vocabulary. Cast this way, ``obj`` pays its
        own normal mana cost (`effective_cast_cost` only substitutes an
        alternative cost for a recognised graveyard keyword, so this falls
        through to the printed cost unchanged). Also true under Yawgmoth's
        Will's own player-scoped "you may cast spells from your graveyard"
        grant (`has_temporary_graveyard_play_permission`), which covers
        every card rather than one permanent's own filtered set.
        """
        return (
            graveyard_cast_grant_for(player, self.state, card or obj.card) is not None
            or has_temporary_graveyard_play_permission(player, self.state)
            or has_targeted_graveyard_permission(player, self.state, obj)
        )
    def _self_permission_forbids_zone(self, obj: GameObject) -> bool:
        """RULE 601.3: "You may cast this card from your graveyard, but not from anywhere else." (Haakon, Stromgald
        Scourge) -- true when ``obj`` carries such an exclusive self permission and sits in a zone it does not name."""
        from ..effects.core import SelfGraveyardOrExileCastPermissionEffect

        zone = obj.zone.value if obj.zone is not None else None
        return any(
            isinstance(effect, SelfGraveyardOrExileCastPermissionEffect) and effect.exclusive
            and zone not in effect.zones
            for effect in getattr(obj, "static_effects", None) or []
        )

    def _self_graveyard_or_exile_cast_permission(self, obj: GameObject, player: Optional[Player] = None) -> bool:
        return self._self_cast_permission_effect(obj, player) is not None

    def _self_cast_permission_effect(self, obj: GameObject, player: Optional[Player] = None):
        """The effect (or ``None``) for whether ``obj`` carries its own standing "you may cast this card from your graveyard [or from
        exile]" permission (Squee, the Immortal-shaped, MEC-40; Gravecrawler's "…as long as you control a
        Zombie") — unlike `_graveyard_cast_permission` above, granted by no *other* permanent, so it's read
        straight off ``obj``'s own `static_effects`. It covers only the zones it names (``zones``) and only
        while its own gate (``active_if``) holds for the casting player. Returns that
        ``SelfGraveyardOrExileCastPermissionEffect`` so a caller can read its entry-counter rider.
        """
        from ..effects.core import SelfGraveyardOrExileCastPermissionEffect

        if obj.loses_all_abilities:
            return None  # RULE 613.1f: its own "you may cast this card from your graveyard" is an ability it lost
        zone = "graveyard" if obj.zone == Zone.GRAVEYARD else ("exile" if obj.zone == Zone.EXILE else None)
        caster = player.id if player is not None else (obj.controller_id or obj.owner_id)
        for effect in getattr(obj, "static_effects", None) or []:
            if not isinstance(effect, SelfGraveyardOrExileCastPermissionEffect):
                continue
            if zone is not None and zone not in effect.zones:
                continue
            if effect.active_if is not None and not static_conditions.condition_holds(
                effect.active_if, self.state, obj, caster,
            ):
                continue
            return effect
        return None
    def _castable_from_library(self, player: Player, obj: GameObject) -> bool:
        """Whether the top-of-library card ``obj`` is castable from there
        right now (Oracle of Mul Daya/Glarb, Calamity's Augur-shaped — see
        `game/top_library.py`). Only ever called for ``player.library[-1]``
        (the top); a card any deeper in the library is never castable."""
        return may_cast_spell_from_top_of_library(player, self.state, obj.card)
    def _top_library_sacrifice_victim(
        self, player: Player, obj: GameObject, card: Optional["Card"] = None, chosen_id: Optional[int] = None,
    ) -> "tuple[bool, Optional[GameObject]]":
        """``(required, victim)`` — whether casting ``obj`` from the top of the library demands a sacrifice
        (Into the Pit, RULE 601.2b) and the permanent that would pay it (``chosen_id``'s pick, else the first legal
        one; ``None`` when nothing can be sacrificed, which makes the cast illegal)."""
        if not (player.library and obj is player.library[-1]):
            return False, None
        what = top_library_sacrifice_type(player, self.state, card or obj.card)
        if not what:
            return False, None
        return True, self._sacrifice_candidate(player, obj, what, chosen_id=chosen_id)

    def _cast_pays_life(self, player: Player, obj: GameObject, card: Optional["Card"] = None) -> bool:
        """Whether casting ``obj`` right now pays life equal to its mana value instead of its mana cost (RULE 118.9):
        a Bolas's Citadel-shaped top-of-library grant, or an exiled card whose temporary play window carries the rider
        "If you cast a spell this way, pay life equal to its mana value rather than pay its mana cost" (Inside
        Information, Xander's Pact, Nashi)."""
        if self._top_library_life_payment(player, obj, card):
            return True
        state = self.state
        return (
            obj.instance_id in state.life_payment_permission
            and obj.zone == Zone.EXILE
            and state.temp_play_permission_player.get(obj.instance_id) == player.id
            and obj.instance_id in state.temp_play_permissions
        ) or linked_exile.play_grant(state, player, obj, feature="life_payment") is not None  # Valgavoth's standing form

    def _top_library_life_payment(
        self, player: Player, obj: GameObject, card: Optional["Card"] = None
    ) -> bool:
        """Whether casting ``obj`` right now pays life equal to its mana
        value instead of its mana cost (Bolas's Citadel-shaped, RULE 118) —
        true only for the actual top-of-library card, and only when some
        active grant that permits casting it also requires this
        substitution (`top_library.top_library_life_payment_required`).
        ``card`` is the face actually being cast (defaults to ``obj.card``)
        so a back/fuse-face preview checks the right mana value.
        """
        return (
            bool(player.library)
            and obj is player.library[-1]
            and top_library_life_payment_required(player, self.state, card or obj.card)
        )
