"""Exchange, pay-cost-then, counter-unless-pay, mana, transform and activation-limit rows (PAR-172 M2: moved mechanically out of `handlers.py`; row order is fixed by `handlers.HANDLERS`)."""

from __future__ import annotations

import json
import re

from typing import Any, Callable, Optional
from ..clause_hooks import parse_effect_body
from ..clause_reading import ClauseReading
from ..clause_primitives import (
    ACTION_ONCE_PER_TURN_MARKER,
    ACTIVATE_ONLY_ONCE_MARKER,
    ACTIVATION_CONDITION_MARKER,
    announces_creature_target,
    ONCE_PER_TURN_MARKER,
    ONLY_BEFORE_ATTACKERS_MARKER,
    ONLY_DURING_YOUR_TURN_MARKER,
    SORCERY_SPEED_MARKER,
    TRIGGER_ONCE_PER_TURN_MARKER,
    X_CAP_MARKER,
    X_SPEND_COLOR_MARKER,
)
from ..count_phrase import parse_count_phrase
from ..counters import KEYWORD_COUNTER_KINDS
from ..static_handlers import activation_attached_condition, static_condition
from ..static_rows.static_conditions import defending_player_condition
from ..static_rows.rows_combat import HEXPROOF_IGNORED_BODY, hexproof_ignored_params
from ..subgrammars import (
    count_of,
    NUMBER,
    resolve_target_creature_state_filter,
    resolve_target_kind,
    TARGET,
    target_is_optional,
    target_quality_filter,
    target_kind_allowed,
)
from ...normalize import SELF
from ..named_groups import OF_YOU, battlefield_group
from ...spec import EffectSpec, GROUP_SUBJECT_KEY_SENTINEL, if_you_do_antecedent_ok
from .shared import (
    ATTACHED_SUBJECT,
    BECOMES_TARGET_EVENT,
    COLOR_WORDS,
    compile_clause,
    EffectHandler,
    ENTERING_CONTROLLER,
    EVENT_PLAYER_EVENTS_KEY,
    fight_kind,
    MULTI_TARGET_ALT,
    MULTI_TARGET_DISTINCT_CONTROLLERS,
    multi_target_params,
    MULTI_TARGET_QUANTIFIER,
    MULTI_TARGET_QUANTIFIER_X,
    MULTI_TARGET_X_TAIL,
    multi_target_x_selector,
    optional_param,
    PREVIOUS_SUBJECT,
    SACRIFICE_EDICT_WHAT_WORDS,
    SELECTOR_WORD_MAP,
    SELF_SUBJECT,
    SINGULAR_GROUP_HEADS,
    TARGET_B,
    THEN,
)


def _choose_targets(m: re.Match[str]) -> Optional[list[EffectSpec]]:
    """"Choose target creature you control and target creature you don't
    control." (RULE 601.2c) — announces the pair the following clauses act on
    by pronoun; see `effects.ChooseTargetsEffect`."""
    first = fight_kind(m.group("target"))
    second = fight_kind(m.group("target_b"))
    if first is None or second is None:
        return None
    return [EffectSpec("choose_targets", {"kinds": [first, second]})]


def _choose_targets_group(m: re.Match[str]) -> Optional[list[EffectSpec]]:
    """"Choose two target creatures controlled by different players." (PAR-1,
    Run Away Together) — the quantified-*group* sibling of `_choose_targets`
    just above: one requirement picking N objects of the *same* kind (the
    `_multi_target_params` shape `destroy`/`exile`'s own multi-target rows
    already use) rather than two independently-kinded single picks. Still an
    announcement only — see `effects.ChooseTargetsEffect`'s ``count``/
    ``distinct_controllers`` widening and `_return_previous_group`, the
    "Return those creatures…" clause that reads the group back.
    """
    params = multi_target_params(m)
    if params is None:
        return None
    kind = params.pop("target_kind")
    return [EffectSpec("choose_targets", {"kinds": [kind], **params})]


def _choose_target_single(m: re.Match[str]) -> Optional[list[EffectSpec]]:
    """A bare target announcement consumed by a following pronoun clause.

    PAR-130's per-player bodies print this as "choose [up to one] target X
    that player controls"; the per-player wrapper stamps the resulting
    requirement exactly like it does an ordinary destroy/exile effect.
    """
    kind = resolve_target_kind(m.group("target"))
    if kind is None:
        return None
    params: dict = {"kinds": [kind], "optional": target_is_optional(m)}
    # "choose target blocking creature" / "…attacking creature whose controller controls an Island" (Dwarven Sea
    # Clan, MEC-131): `resolve_target_kind` collapses the combat-state adjective onto the bare kind, so without the
    # filter the announcement would accept any creature.
    creature_filter = dict(resolve_target_creature_state_filter(m.group("target")) or {})
    if kind == "attacking_or_blocking_creature":
        # The announcement keeps the plain creature kind and carries the combat-state pair as a filter key, which the
        # announcement-time and resolution-time legality checks both read (RULE 608.2b).
        params["kinds"] = ["creature"]
        creature_filter["attacking_or_blocking"] = True
    land = m.groupdict().get("controls_land")
    if land:
        # RULE 305.6: an Island is a land with the Island subtype.
        creature_filter["controller_controls_land_subtype"] = land.lower()
    if creature_filter:
        params["creature_filter"] = creature_filter
    return [EffectSpec("choose_targets", params)]


# RULE 701.10 "exchange control of `<X>` and `<Y>`" (PAR-29) — three
# distinct printed shapes, each onto `effects.ExchangeControlEffect`'s own
# matching mode: this permanent plus one target (`_exchange_control_self`,
# Avarice Totem/Phyrexian Infiltrator-shaped — the mandatory sibling of the
# already-hand-authored Gilded Drake "up to one"); two independently-typed
# targets named in full (`_exchange_control_two_explicit`, Chromeshell
# Crab's "target creature you control and target creature an opponent
# controls"); and "N target `<same kind>`[ controlled by different
# players]" (`_exchange_control_multi`, Shifting Borders/Modify Memory —
# reusing `_multi_target_params`'s own quantifier/`distinct_controllers`
# grammar rather than a new one, same as `_choose_targets_group` just
# above). "Controlled by different players" only ever reaches
# `_exchange_control_multi`'s `distinct_controllers` as an *offer-time*
# constraint (`targeting.TargetSpec`'s own docstring — it has no
# equivalent for the two-explicit-target shape's independent specs); a
# same-controller pick there still can't actually exchange anything
# (`ExchangeControlEffect.apply`'s own runtime `mine.controller_id !=
# theirs.controller_id` check), so nothing incorrect resolves either way.
_EXCHANGE_CONTROL_TARGET_KINDS = frozenset(
    {"creature", "creature_you_control", "creature_you_dont_control",
     "permanent", "permanent_you_control", "permanent_you_dont_control",
     "nonland_permanent", "nonland_permanent_you_control",
     "nonland_permanent_you_dont_control", "artifact", "land",
     "land_you_control", "land_you_dont_control"}
)


def _exchange_control_self(m: re.Match[str]) -> Optional[list[EffectSpec]]:
    kind = resolve_target_kind(m.group("target"))
    if not target_kind_allowed(kind, _EXCHANGE_CONTROL_TARGET_KINDS):
        return None
    return [EffectSpec("exchange_control", {
        "target_kind": kind, **optional_param(m),
    })]


#: PAR-30 RULE 701.10 residue — the optional trailing cross-target predicate
#: on an "exchange control of X and Y" clause, checked at resolution by
#: `effects.ExchangeControlEffect._cross_target_ok`:
#:   * "…that share[s] {a card type | a permanent type | 1 of those types}
#:     [with it]" (Daring Thief / Legerdemain / Role Reversal / Shifting
#:     Loyalties / Trickster-God's Heist) — all fold to ``shares_type="card"``
#:     (RULE 205.2: two battlefield permanents sharing a permanent type ⇔
#:     sharing a card type);
#:   * "…with equal or lesser mana value" (Puca's Mischief).
_EXCHANGE_XTARGET_TAIL = (
    r"(?:,? (?P<xt_share>that shares? (?:a (?:card|permanent) type|1 of those types)"
    r"(?: with it)?)"
    r"|,? with (?P<xt_mv>equal or lesser mana value))?"
)


def _exchange_xtarget_params(m: re.Match[str]) -> dict:
    gd = m.groupdict()
    params: dict = {}
    if gd.get("xt_share"):
        params["shares_type"] = "card"
    if gd.get("xt_mv"):
        params["second_not_greater"] = "mana_value"
    return params


def _exchange_control_two_explicit(m: re.Match[str]) -> Optional[list[EffectSpec]]:
    first = resolve_target_kind(m.group("target"))
    second = resolve_target_kind(m.group("target_b"))
    if not (target_kind_allowed(first, _EXCHANGE_CONTROL_TARGET_KINDS)
            and target_kind_allowed(second, _EXCHANGE_CONTROL_TARGET_KINDS)):
        return None
    return [EffectSpec("exchange_control", {
        "first_target_kind": first, "target_kind": second,
        **_exchange_xtarget_params(m),
        **({"second_creature_filter": target_quality_filter(m.group("target_b"))}
           if target_quality_filter(m.group("target_b")) else {}),
    })]


def _exchange_control_multi(m: re.Match[str]) -> Optional[list[EffectSpec]]:
    params = multi_target_params(m)
    if params is None:
        return None
    params.update(_exchange_xtarget_params(m))
    return [EffectSpec("exchange_control", params)]


#: Spawnbroker — "target creature you control and target creature **with
#: power less than or equal to that creature's power** an opponent controls".
#: The comparison sits *inside* the second target phrase (before "an opponent
#: controls"), so `_TARGET_B` can't consume it; its own row.
_EXCHANGE_CONTROL_SPAWNBROKER_RE = compile_clause(
    r"exchange control of target creature you control and target creature "
    r"with power less than or equal to that creature'?s power an opponent controls"
)


def _exchange_control_spawnbroker(m: re.Match[str]) -> list[EffectSpec]:
    return [EffectSpec("exchange_control", {
        "first_target_kind": "creature_you_control",
        "target_kind": "creature_you_dont_control",
        "second_not_greater": "power",
    })]


# RULE 701.10's life-total half — "exchange life totals with target
# opponent/player" (this effect's own controller + one target, Magus of the
# Mirror/Mirror Universe-shaped) and "N target players exchange life
# totals" (two independent targets, Soul Conduit/Axis of Mortality's own
# "have" phrasing — the same causative verb `_THEN`'s neighborhood already
# tolerates for "have it fight").
def _exchange_life_totals_self(m: re.Match[str]) -> list[EffectSpec]:
    # BUG-88, RULE 102.3: "with target opponent" excludes the controller (Magus of the Mirror, Mirror Universe).
    return [EffectSpec("exchange_life_totals", {"target_kind": resolve_target_kind(m.group("who"))})]


def _exchange_life_totals_two_target(m: re.Match[str]) -> list[EffectSpec]:
    return [EffectSpec("exchange_life_totals", {})]


_CHOOSE_TARGETS_RE = compile_clause(rf"choose {TARGET} and {TARGET_B}")
#: "choose two target creatures [controlled by different players]." (PAR-1)
#: — the `_MULTI_TARGET_QUANTIFIER`/`_MULTI_TARGET_ALT`/`_MULTI_TARGET_
#: DISTINCT_CONTROLLERS` grammar `destroy`/`exile`'s own multi-target rows
#: use, repurposed as a bare announcement (see `_choose_targets_group`).
_CHOOSE_TARGETS_GROUP_RE = compile_clause(
    rf"choose {MULTI_TARGET_QUANTIFIER}(?P<target>{MULTI_TARGET_ALT})"
    rf"{MULTI_TARGET_DISTINCT_CONTROLLERS}"
)
#: A bare "choose target player/opponent" belongs to `draw_discard_cast.choose_target_players` (RULE 109.5: it keeps
#: the `opponent` kind, which a plain `target` row would collapse to `player`), so this row declines it.
_CHOOSE_TARGET_SINGLE_RE = compile_clause(
    rf"choose (?!target (?:player|opponent)$){TARGET}(?: whose controller controls an? (?P<controls_land>island|forest|mountain|plains|swamp))?"
)


# --- The one-sided fight ("deals damage equal to its power") ----------------
# Same subject vocabulary as a fight, half the damage: "target creature you
# control deals damage equal to its power to target creature you don't
# control." (Rabid Bite), "when ~ dies, it deals damage equal to its power to
# any target." — `effects.DamageEqualToPowerEffect`.

#: Kinds that can *take* this damage (RULE 115.4-ish) — deliberately narrower
#: than the whole `TARGET` table: "target permanent"/"target artifact" as a
#: damage recipient would be a mis-model, since damage means nothing to a
#: land or an enchantment in this engine.
_DAMAGE_RECIPIENT_KINDS: frozenset[str] = frozenset(
    {
        "any", "creature", "creature_you_control", "creature_you_dont_control", "player", "opponent",  # BUG-72: RULE 102.3
        "player_or_planeswalker",
        # Sinstriker's Will: the combat-qualified creature is still a
        # creature recipient, with its legality supplied by TargetFrame.
        "attacking_or_blocking_creature",
        # PAR-127: "… to target creature or planeswalker [you don't control]"
        # (Bite Down, Domri's Ambush) — damage to a planeswalker removes
        # loyalty (RULE 120.3c) through the same `deal_damage`.
        "creature_or_planeswalker",
        # PAR-296 (Cosmic Hunger, Tandem Takedown): "… to another target creature, planeswalker, or battle".
        "creature_planeswalker_or_battle",
    }
)
_ANY_RECIPIENT_KIND = "any"
_DEALS_POWER = r"deals? damage equal to (?P<twice>twice )?its (?P<stat>power|toughness) to"
#: PAR-296: "twice its power" (Polliwallop, Thing Swing, Punishing Punch) doubles the measured characteristic.
_TWICE_MULTIPLIER = 2


def _stat_param(m: re.Match[str]) -> dict:
    """RULE 208/209: "equal to its toughness" sizes the damage by toughness (Creature Bond-style); power is the default."""
    params: dict = {"characteristic": "toughness"} if m.group("stat") == "toughness" else {}
    if m.groupdict().get("twice"):
        params["amount_multiplier"] = _TWICE_MULTIPLIER
    return params

#: Role phrases naming the single recipient of a one-sided power hit without announcing a target (RULE 115.1).
#: "its controller" / "that creature's controller" read the dealer's controller (Backlash, Traitor's Roar);
#: "you" is the ability's controller; "~" is the ability's own source (Gargantuan Gorilla, Cyclops Gladiator).
_IMPLICIT_RECIPIENTS: dict[str, str] = {
    "its controller": "dealer_controller",
    "that creature's controller": "dealer_controller",
    "the creature's controller": "dealer_controller",
    "you": "ability_controller",
    SELF: "source",
}
_IMPLICIT_RECIPIENT_ALT = "|".join(re.escape(k) for k in _IMPLICIT_RECIPIENTS)


def _power_recipient(phrase: str) -> Optional[str]:
    kind = resolve_target_kind(phrase)
    return kind if target_kind_allowed(kind, _DAMAGE_RECIPIENT_KINDS) else None


def _damage_equal_to_power(m: re.Match[str]) -> Optional[list[EffectSpec]]:
    dealer = fight_kind(m.group("target"))
    recipient = _power_recipient(m.group("target_b"))
    if dealer is None or recipient is None:
        return None
    params: dict = {"dealer_kind": dealer, "target_kind": recipient, **_stat_param(m)}
    if target_is_optional(m):
        params["dealer_optional"] = True
    if target_is_optional(m, "_b"):
        params["optional"] = True
    if m.group("target_b").lower().startswith("another "):
        params["distinct"] = True  # RULE 109.5: "another target" is never the dealer (Cosmic Hunger)
    return [EffectSpec("damage_equal_to_power", params)]


def _damage_equal_to_power_implicit(dealer_kind: Optional[str]):
    """The self/host/previous-target dealer forms — one requirement wide."""

    def build(m: re.Match[str]) -> Optional[list[EffectSpec]]:
        recipient = _power_recipient(m.group("target"))
        if recipient is None:
            return None
        params: dict = {"target_kind": recipient, **optional_param(m), **_stat_param(m)}
        if dealer_kind is not None:
            params["dealer_kind"] = dealer_kind
        return [EffectSpec("damage_equal_to_power", params)]

    return build


def _damage_equal_to_power_role(dealer_kind: Optional[str], allowed: frozenset[str]):
    """"<dealer> deals damage equal to its power to its controller / you / ~ / each other creature" — the
    recipient is a role (RULE 115.1, nothing announced for it), not a target. ``allowed`` names the
    recipient roles that make sense for this dealer ("its controller" needs a dealer other than the
    ability's own source; "~" needs one that is not the source)."""

    def build(m: re.Match[str]) -> Optional[list[EffectSpec]]:
        params: dict = {"target_kind": None, **_stat_param(m)}
        if dealer_kind is not None:
            params["dealer_kind"] = dealer_kind
        selector = (m.groupdict().get("selector") or "").lower()
        if selector:
            if selector != "each other creature" or "selector" not in allowed:
                return None
            params["selector"] = "each_other_creature"
        else:
            role = _IMPLICIT_RECIPIENTS.get(m.group("recip").lower())
            if role is None or role not in allowed:
                return None
            params["recipient"] = role
        return [EffectSpec("damage_equal_to_power", params)]

    return build


def _damage_equal_to_power_selector(dealer_kind: Optional[str]):
    """"… to each opponent." — an untargeted recipient group (RULE 601.2c),
    the same closed vocabulary `_damage_selector` uses."""

    def build(m: re.Match[str]) -> Optional[list[EffectSpec]]:
        selector = SELECTOR_WORD_MAP.get(m.group("selector").lower())
        if selector is None:
            return None
        params: dict = {"selector": selector, "target_kind": None, **_stat_param(m)}
        if dealer_kind is not None:
            params["dealer_kind"] = dealer_kind
        return [EffectSpec("damage_equal_to_power", params)]

    return build


# "<creature> deals damage to itself equal to its power." — the dealer *is*
# the recipient (Justice Strike / Inner Struggle / Wrack with Madness on a
# target, Wave of Reckoning / Solar Blaze as an "each creature" mass form).
# `damage_equal_to_power` with `to_self`; the "each" form is `each_creature`
# selector + no dealer target, each creature reading its own power.
_SELF_DAMAGE_POWER = r"deals? damage (?:to itself equal to its power|equal to its power to itself)"
_POWER_DAMAGE_TO_SELF_TARGET_RE = compile_clause(rf"{TARGET} {_SELF_DAMAGE_POWER}")
_POWER_DAMAGE_TO_SELF_EACH_RE = compile_clause(rf"each creature {_SELF_DAMAGE_POWER}")


def _damage_to_self_equal_to_power(m: re.Match[str]) -> Optional[list[EffectSpec]]:
    dealer = fight_kind(m.group("target"))
    if dealer is None:
        return None
    return [EffectSpec("damage_equal_to_power", {
        "dealer_kind": dealer, "target_kind": None, "to_self": True,
        **optional_param(m),
    })]


def _damage_to_self_equal_to_power_each(m: re.Match[str]) -> list[EffectSpec]:
    return [EffectSpec("damage_equal_to_power", {
        "selector": "each_creature", "target_kind": None, "to_self": True,
    })]


#: The subset of `_SELECTOR_WORD_MAP` a *damage* clause can legally match —
#: "each other player" is a lose_life/rad-counter-only phrasing (no card
#: prints "deals damage to each other player"), so these selector rows must
#: not inherit it just because the lookup dict is shared with lose_life's.
_DAMAGE_SELECTOR_KEYS = ("each creature", "each player", "each opponent", "that player")
_DAMAGE_SELECTOR_ALT = "|".join(_DAMAGE_SELECTOR_KEYS)
_POWER_DAMAGE_TWO_TARGETS_RE = compile_clause(rf"{TARGET} {_DEALS_POWER} {TARGET_B}")
_POWER_DAMAGE_SELF_RE = compile_clause(rf"{re.escape(SELF)} {_DEALS_POWER} {TARGET}")
_POWER_DAMAGE_PRONOUN_RE = compile_clause(rf"it {_DEALS_POWER} {TARGET}")
_POWER_DAMAGE_ATTACHED_RE = compile_clause(rf"{ATTACHED_SUBJECT} {_DEALS_POWER} {TARGET}")
_POWER_DAMAGE_PREVIOUS_RE = compile_clause(rf"{THEN}{PREVIOUS_SUBJECT} {_DEALS_POWER} {TARGET}")
_POWER_DAMAGE_SELF_SELECTOR_RE = compile_clause(
    rf"{re.escape(SELF)} {_DEALS_POWER} (?P<selector>{_DAMAGE_SELECTOR_ALT})"
)
_POWER_DAMAGE_PRONOUN_SELECTOR_RE = compile_clause(
    rf"it {_DEALS_POWER} (?P<selector>{_DAMAGE_SELECTOR_ALT})"
)
#: PAR-215: the role-named recipients (see `_IMPLICIT_RECIPIENTS`) and the dealer-relative "each other creature"
#: group — one alternation, each row narrowing which roles its dealer can take.
_POWER_ROLE_RECIPIENT = rf"(?:(?P<recip>{_IMPLICIT_RECIPIENT_ALT})|(?P<selector>each other creature))"
_POWER_DAMAGE_TARGET_ROLE_RE = compile_clause(rf"{TARGET} {_DEALS_POWER} {_POWER_ROLE_RECIPIENT}")
#: Dong Zhou, the Tyrant: "target creature an opponent controls deals damage equal to its power to that player"
#: — "that player" is the chosen creature's controller only for an opposing dealer.
_POWER_DAMAGE_OPPONENT_CONTROLLER_RE = compile_clause(rf"{TARGET} {_DEALS_POWER} (?P<recip>that player)")
_POWER_DAMAGE_PREVIOUS_ROLE_RE = compile_clause(rf"{THEN}{PREVIOUS_SUBJECT} {_DEALS_POWER} {_POWER_ROLE_RECIPIENT}")
_POWER_DAMAGE_PRONOUN_ROLE_RE = compile_clause(rf"it {_DEALS_POWER} {_POWER_ROLE_RECIPIENT}")
_POWER_DAMAGE_SELF_ROLE_RE = compile_clause(rf"{re.escape(SELF)} {_DEALS_POWER} (?P<recip>you)")
_POWER_ROLES_ALL = frozenset({"dealer_controller", "ability_controller", "source", "selector"})
#: PAR-215: "<N target X> each deal damage equal to their power to <recipient>" (Band Together, Common Goal) — several
#: announced dealers, one recipient — and its pronoun form "they each deal damage equal to their power to <recipient>"
#: over the preceding clause's targets (Coordinated Clobbering, Terrific Team-Up).
_EACH_DEALS_POWER = r"each deal damage equal to their (?P<stat>power|toughness) to"
_POWER_DAMAGE_MULTI_DEALER_RE = compile_clause(
    rf"{MULTI_TARGET_QUANTIFIER}(?P<target>{MULTI_TARGET_ALT}) {_EACH_DEALS_POWER} {TARGET_B}"
)
_POWER_DAMAGE_GROUP_DEALER_RE = compile_clause(rf"they {_EACH_DEALS_POWER} {TARGET}")


def _multi_dealer_recipient(m: re.Match[str], suffix: str) -> Optional[tuple[str, bool]]:
    """The recipient kind of a multi-dealer clause and whether it must differ from the dealers ("another").
    A declinable ("up to one") recipient is refused: the recipient is read as the last announced pick."""
    phrase = m.group(f"target{suffix}")
    kind = _power_recipient(phrase)
    if kind is None or target_is_optional(m, suffix):
        return None
    return kind, phrase.lower().startswith("another ")


def _damage_equal_to_power_multi_dealer(m: re.Match[str]) -> Optional[list[EffectSpec]]:
    dealers = multi_target_params(m)
    recipient = _multi_dealer_recipient(m, "_b")
    if dealers is None or recipient is None or dealers["target_kind"] not in _MULTI_DEALER_KINDS:
        return None
    params: dict = {
        "dealer_kind": dealers["target_kind"], "dealer_count": dealers["count"], "target_kind": recipient[0],
        **_stat_param(m),
    }
    if "count_max" in dealers:
        params["dealer_count_max"] = dealers["count_max"]
    if dealers.get("optional"):
        params["dealer_optional"] = True
    if recipient[1]:
        params["distinct"] = True
    return [EffectSpec("damage_equal_to_power", params)]


def _damage_equal_to_power_group_dealer(m: re.Match[str]) -> Optional[list[EffectSpec]]:
    recipient = _multi_dealer_recipient(m, "")
    if recipient is None:
        return None
    return [EffectSpec("damage_equal_to_power", {
        "dealer_group": "previous_targets", "target_kind": recipient[0], **_stat_param(m),
        **({"distinct": True} if recipient[1] else {}),
    })]



#: PAR-296: "<dealer> deals damage equal to its power to **each of** N other target creatures / X target creatures
#: and/or planeswalkers / up to X targets, where X is the number of times it was kicked" (Betrayal at the Vault,
#: Spinning Wheel Kick, Batroc the Leaper). The recipient tail is its own plural target phrase, so it is matched by a
#: second pattern (`_EACH_OF_RECIPIENTS_RE`) after the dealer half; its "other" is the dealer-relative RULE 109.5 reading
#: (`distinct`), never `multi_target_params`' source-excluding one, hence the renamed group.
_EACH_OF_RECIPIENTS_RE = re.compile(
    MULTI_TARGET_QUANTIFIER_X.replace("(?P<other>other )?", "(?P<other_dealer>other )?")
    + rf"(?P<target>{MULTI_TARGET_ALT}|targets){MULTI_TARGET_X_TAIL}",
    re.IGNORECASE,
)
#: RULE 115.4: a bare "targets" is "any target" for each pick.
_BARE_TARGETS = "targets"
_CREATURES_AND_PLANESWALKERS = "target creatures and/or planeswalkers"
_DEALS_POWER_EACH_OF = r"deals? damage equal to (?P<twice>twice )?its (?P<stat>power|toughness) to each of (?P<tail>.+)"
_POWER_DAMAGE_EACH_OF_TARGET_RE = compile_clause(rf"{TARGET} {_DEALS_POWER_EACH_OF}")
_POWER_DAMAGE_EACH_OF_SELF_RE = compile_clause(rf"{re.escape(SELF)} {_DEALS_POWER_EACH_OF}")
_POWER_DAMAGE_EACH_OF_PRONOUN_RE = compile_clause(rf"it {_DEALS_POWER_EACH_OF}")


def _damage_equal_to_power_each_of(explicit_dealer: bool):
    """The multi-recipient bite over a targeted (``explicit_dealer``), self or pronoun dealer."""

    def build(m: re.Match[str]) -> Optional[list[EffectSpec]]:
        tail = _EACH_OF_RECIPIENTS_RE.fullmatch(m.group("tail"))
        if tail is None:
            return None
        phrase = tail.group("target").lower()
        # The shared plural table reads "creatures and/or planeswalkers" as the broader any-target pool; a bite's
        # recipient keeps the printed pool (no players).
        kind_override = (
            _ANY_RECIPIENT_KIND if phrase == _BARE_TARGETS
            else "creature_or_planeswalker" if phrase == _CREATURES_AND_PLANESWALKERS else None
        )
        params = multi_target_params(tail, kind_override=kind_override)
        if params is None or not target_kind_allowed(params["target_kind"], _DAMAGE_RECIPIENT_KINDS):
            return None
        selector = multi_target_x_selector(tail) if params.get("count_selector") else None
        if params.get("count_selector") and selector is None:
            return None
        out: dict = {
            **_stat_param(m), "target_kind": params["target_kind"], "recipient_count": params["count"],
            **({"recipient_count_max": params["count_max"]} if "count_max" in params else {}),
            **({"recipient_count_selector": selector} if selector else {}),
            **({"optional": True} if params.get("optional") else {}),
        }
        if explicit_dealer:
            dealer = fight_kind(m.group("target"))
            if dealer is None:
                return None
            out["dealer_kind"] = dealer
            if target_is_optional(m):
                out["dealer_optional"] = True
            if tail.group("other_dealer"):
                out["distinct"] = True
        elif tail.group("other_dealer"):
            return None  # "other" than the source is a different pool; fail closed
        return [EffectSpec("damage_equal_to_power", out)]

    return build


#: PAR-296: "each <creature group> deals damage equal to its power to <recipient>" (Bartz and Boko, Nissa's Judgment,
#: The Bears of Littjara, Sarkhan the Mad) -- RULE 120.1: every member of the group deals its own power, all at once, to
#: one recipient: the clause's announced target (RULE 115.1) or the creature an earlier clause chose ("that creature").
#: The group is read by the shared noun-phrase grammar and must be creatures on the battlefield.
_GROUP_DEALS_POWER = rf"each (?P<group>.+?) {_DEALS_POWER}"
_POWER_DAMAGE_GROUP_TARGET_RE = compile_clause(rf"{_GROUP_DEALS_POWER} {TARGET}")
_POWER_DAMAGE_GROUP_PREVIOUS_RE = compile_clause(rf"{_GROUP_DEALS_POWER} (?P<prev>that creature|that permanent)")
_GROUP_DEALER_RECIPIENT_KINDS = frozenset({"creature_you_dont_control", "creature", "player_or_planeswalker", "opponent"})


def _damage_equal_to_power_group_each(m: re.Match[str]) -> Optional[list[EffectSpec]]:
    group = parse_count_phrase(SINGULAR_GROUP_HEADS.sub(r"\1s", m.group("group")))
    if (group is None or group.get("zone") != "battlefield" or (group.get("filter") or {}).get("card_type") != "creature"
            and "subtype" not in (group.get("filter") or {})):
        return None
    params: dict = {"dealer_group": group, **_stat_param(m)}
    if m.groupdict().get("prev"):
        params.update({"target_kind": None, "recipient": "previous_target"})
        return [EffectSpec("damage_equal_to_power", params)]
    recipient = _power_recipient(m.group("target"))
    if recipient is None or recipient not in _GROUP_DEALER_RECIPIENT_KINDS or target_is_optional(m):
        return None
    return [EffectSpec("damage_equal_to_power", {**params, "target_kind": recipient})]


#: PAR-296 (Chocobo Kick): "<bite>. If this spell was kicked, the creature you control deals twice that much damage
#: instead." -- RULE 702.33's override rider on the one-sided bite, kept as the same effect with a kicked multiplier.
_KICKED_TWICE_BITE_RE = compile_clause(
    rf"(?P<bite>{TARGET} {_DEALS_POWER} {TARGET_B})\. if this spell was kicked, "
    r"(?:the|that) creature you control deals twice that much damage instead"
)


def _kicked_twice_bite(m: re.Match[str], reading: ClauseReading) -> Optional[list[EffectSpec]]:
    bite = parse_effect_body(m.group("bite"), reading=reading)
    if not bite or len(bite) != 1 or bite[0].type != "damage_equal_to_power" or bite[0].params.get("amount_multiplier"):
        return None
    return [EffectSpec("damage_equal_to_power", {**bite[0].params, "amount_multiplier_if_kicked": _TWICE_MULTIPLIER})]


#: Dealer pools a plural "each deal damage" clause may name (creatures only: damage is dealt by their power).
_MULTI_DEALER_KINDS = frozenset({"creature", "creature_you_control", "creature_you_dont_control"})


def _damage_equal_to_power_target_role(m: re.Match[str]) -> Optional[list[EffectSpec]]:
    dealer = fight_kind(m.group("target"))
    if dealer is None:
        return None
    built = _damage_equal_to_power_role(dealer, _POWER_ROLES_ALL)(m)
    if built is None:
        return None
    if target_is_optional(m):
        built[0].params["dealer_optional"] = True
    return built


def _damage_equal_to_power_opponent_controller(m: re.Match[str]) -> Optional[list[EffectSpec]]:
    # RULE 109.4: "that player" is the opponent the chosen creature belongs to — only a
    # creature-you-don't-control dealer makes that unambiguous.
    dealer = fight_kind(m.group("target"))
    if dealer != "creature_you_dont_control":
        return None
    return [EffectSpec("damage_equal_to_power", {
        "dealer_kind": dealer, "target_kind": None, "recipient": "dealer_controller", **_stat_param(m),
    })]


#: PAR-30: "<subject> deals damage equal to its power to each opponent." as
#: a *triggered-ability body* where the damage source and its amount are the
#: same object — the trigger's own subject (Champion of the Path's
#: just-entered Elemental / Pyrotechnic Performer's turned-face-up creature
#: → `group_subject_only`) or "~" itself (Giggling Skitterspike / Gau, Feral
#: Youth → `self_subject_only`). Routed to the dedicated
#: `subject_damages_each_opponent_equal_to_power` effect, which resolves the
#: subject from `GameContext.trigger_event` at resolution — the plain
#: `damage_equal_to_power` selector rows source from ``self.source``, which
#: is wrong when "it" is a *different* creature every firing.
_SUBJECT_POWER_DAMAGE_EACH_OPPONENT_RE = compile_clause(
    r"(?:it|that creature) deals? damage equal to its power to each opponent"
)


def _subject_damages_each_opponent_equal_to_power(
    m: "re.Match[str]",
) -> list[EffectSpec]:
    return [EffectSpec("subject_damages_each_opponent_equal_to_power", {})]

#: The one-sided fight's own registration table (see `_FIGHT_ROW_SPECS`'s
#: matching note) — two rows wider than fight's, since a creature can deal
#: damage to a mass selector ("… to each opponent") but can't "fight" one,
#: so `damage_equal_to_power` alone gets the `_self_selector`/
#: `_pronoun_selector` rows.
_POWER_DAMAGE_ROW_SPECS: list[tuple[str, "re.Pattern[str]", Any, dict]] = [
    ("damage_equal_to_power", _POWER_DAMAGE_TWO_TARGETS_RE, _damage_equal_to_power, {}),
    # "it/that creature deals damage equal to its power to each opponent."
    # — before the generic pronoun/self selector rows so the dedicated
    # trigger-subject effect wins for the "each opponent" recipient (PAR-30).
    (
        "subject_damage_each_opponent_power_group",
        _SUBJECT_POWER_DAMAGE_EACH_OPPONENT_RE,
        _subject_damages_each_opponent_equal_to_power, {"requires": ClauseReading(group_subject=True)},
    ),
    (
        "subject_damage_each_opponent_power_self",
        _SUBJECT_POWER_DAMAGE_EACH_OPPONENT_RE,
        _subject_damages_each_opponent_equal_to_power, {"requires": ClauseReading(self_subject=True)},
    ),
    (
        "damage_equal_to_power_self", _POWER_DAMAGE_SELF_RE,
        _damage_equal_to_power_implicit(None), {},
    ),
    (
        "damage_equal_to_power_self_selector", _POWER_DAMAGE_SELF_SELECTOR_RE,
        _damage_equal_to_power_selector(None), {},
    ),
    # PAR-246: where a previous target is in scope ("Tap target untapped creature you control. If you do, it deals
    # damage equal to its power to target attacking or blocking creature ..."), "it" is that creature, not the source:
    # this row precedes the plain pronoun row, which is its declared fallback.
    (
        "damage_equal_to_power_previous", _POWER_DAMAGE_PREVIOUS_RE,
        _damage_equal_to_power_implicit("previous_target"), {"requires": ClauseReading(previous_subject=True)},
    ),
    (
        "damage_equal_to_power_pronoun", _POWER_DAMAGE_PRONOUN_RE,
        _damage_equal_to_power_implicit(None),
        {"requires": ClauseReading(self_subject=True), "fallback_for": ("damage_equal_to_power_previous",)},
    ),
    (
        "damage_equal_to_power_pronoun_selector", _POWER_DAMAGE_PRONOUN_SELECTOR_RE,
        _damage_equal_to_power_selector(None),
        {"requires": ClauseReading(self_subject=True), "fallback_for": ("subject_damage_each_opponent_power_self",)},
    ),
    # PAR-123: under a RULE 603.1 group trigger "it" is the firing creature, not the
    # source (Stalking Vengeance, Warstorm Surge) — the same `trigger_subject`
    # dealer `fight` already reads (MEC-99).
    (
        "damage_equal_to_power_group_pronoun", _POWER_DAMAGE_PRONOUN_RE,
        _damage_equal_to_power_implicit("trigger_subject"), {"requires": ClauseReading(group_subject=True)},
    ),
    (
        "damage_equal_to_power_group_pronoun_selector", _POWER_DAMAGE_PRONOUN_SELECTOR_RE,
        _damage_equal_to_power_selector("trigger_subject"),
        {"requires": ClauseReading(group_subject=True), "fallback_for": ("subject_damage_each_opponent_power_group",)},
    ),
    (
        "damage_equal_to_power_attached", _POWER_DAMAGE_ATTACHED_RE,
        _damage_equal_to_power_implicit("attached_permanent"), {},
    ),
    # PAR-215: role-named recipients ("its controller", "you", "~", "each other creature").
    ("damage_equal_to_power_target_role", _POWER_DAMAGE_TARGET_ROLE_RE, _damage_equal_to_power_target_role, {}),
    (
        "damage_equal_to_power_opponent_controller", _POWER_DAMAGE_OPPONENT_CONTROLLER_RE,
        _damage_equal_to_power_opponent_controller, {},
    ),
    (
        "damage_equal_to_power_previous_role", _POWER_DAMAGE_PREVIOUS_ROLE_RE,
        _damage_equal_to_power_role("previous_target", _POWER_ROLES_ALL), {"requires": ClauseReading(previous_subject=True)},
    ),
    (
        "damage_equal_to_power_pronoun_role", _POWER_DAMAGE_PRONOUN_ROLE_RE,
        _damage_equal_to_power_role(None, frozenset({"ability_controller", "selector"})),
        {"requires": ClauseReading(self_subject=True)},
    ),
    (
        "damage_equal_to_power_group_pronoun_role", _POWER_DAMAGE_PRONOUN_ROLE_RE,
        _damage_equal_to_power_role("trigger_subject", _POWER_ROLES_ALL), {"requires": ClauseReading(group_subject=True)},
    ),
    (
        "damage_equal_to_power_self_role", _POWER_DAMAGE_SELF_ROLE_RE,
        _damage_equal_to_power_role(None, frozenset({"ability_controller"})), {},
    ),
    (
        "damage_equal_to_power_each_of", _POWER_DAMAGE_EACH_OF_TARGET_RE, _damage_equal_to_power_each_of(True), {},
    ),
    (
        "damage_equal_to_power_each_of_self", _POWER_DAMAGE_EACH_OF_SELF_RE, _damage_equal_to_power_each_of(False), {},
    ),
    (
        "damage_equal_to_power_each_of_pronoun", _POWER_DAMAGE_EACH_OF_PRONOUN_RE,
        _damage_equal_to_power_each_of(False), {"requires": ClauseReading(self_subject=True)},
    ),
    ("damage_equal_to_power_group_each", _POWER_DAMAGE_GROUP_TARGET_RE, _damage_equal_to_power_group_each, {}),
    (
        "damage_equal_to_power_group_each_previous", _POWER_DAMAGE_GROUP_PREVIOUS_RE,
        _damage_equal_to_power_group_each, {"requires": ClauseReading(previous_subject=True)},
    ),
    ("damage_equal_to_power_kicked_twice", _KICKED_TWICE_BITE_RE, _kicked_twice_bite, {"reading_aware": True}),
    ("damage_equal_to_power_multi_dealer", _POWER_DAMAGE_MULTI_DEALER_RE, _damage_equal_to_power_multi_dealer, {}),
    (
        "damage_equal_to_power_group_dealer", _POWER_DAMAGE_GROUP_DEALER_RE, _damage_equal_to_power_group_dealer,
        {"requires": ClauseReading(previous_subject=True)},
    ),
    # "… deals damage to itself equal to its power." — dealer == recipient.
    (
        "damage_to_self_equal_to_power", _POWER_DAMAGE_TO_SELF_TARGET_RE,
        _damage_to_self_equal_to_power, {},
    ),
    (
        "damage_to_self_equal_to_power_each", _POWER_DAMAGE_TO_SELF_EACH_RE,
        _damage_to_self_equal_to_power_each, {},
    ),
]


#: A single mana symbol run — "add {b}{b}{b}." (Dark Ritual-shaped). Only a
#: *pure* run of colour/colourless symbols claims (fail-closed): "add 1 mana
#: of any color" has no ``{…}`` symbols to capture, so it's left unclaimed
#: rather than guessed at (that's a player choice, not modeled yet).
_MANA_SYMBOL = r"\{[wubrgc]\}"
#: "add an additional {g}" (a triggered mana ability's bonus mana — Badgermole Cub, Leyline of Abundance) adds exactly
#: what "add {g}" does; "additional" only says it comes on top of what the tap produced.
_ADD_MANA_RE = compile_clause(rf"add (?:an additional )?(?P<syms>(?:{_MANA_SYMBOL}){{1,20}})")
#: "add 1 mana of any color" (number words already folded to digits by
#: `normalize`) — a genuine resolve-time player choice (RULE 106.4), unlike
#: the fixed pip run above. Deliberately narrow: real cards only print this
#: singular form (a multi-mana "any color" clause is always templated "any
#: *one* color" instead, a different, not-yet-modeled shape — guessing it
#: means the same thing here would be wrong).
_ADD_MANA_ANY_COLOR_RE = compile_clause(r"add (?:an additional )?1 mana of any colou?r")


def _add_mana(m: re.Match[str]) -> list[EffectSpec]:
    colors = [s.upper() for s in re.findall(r"\{([wubrgc])\}", m.group("syms"))]
    return [EffectSpec("add_mana", {"colors": colors})]


#: "add 6 {R}." (Avatar Roku, Firebender), "add 8 {C}." (Su-Chi Cave Guard) — a count in front of one symbol — and
#: "add 2 mana of any 1 color." (Branch of Vitu-Ghazi: one colour pick, that many mana). The count form is
#: `AddManaEffect`'s variable-count ``amount``/``color``; the any-colour form its ``any_amount``.
_ADD_MANA_COUNTED_RE = compile_clause(
    r"add (?:(?P<n>\d+) (?P<sym>" + _MANA_SYMBOL + r")|(?P<k>\d+) mana of any (?:1|one) colou?r)"
)


#: "add that much {G}." (Sakiko, Mother of Summer; Raphael, Ninja Destroyer) — the firing damage event's own amount,
#: `AddManaEffect.amount_from_trigger_event`.
_ADD_MANA_THAT_MUCH_RE = compile_clause(r"add that much (?P<sym>" + _MANA_SYMBOL + r")")


def _add_mana_that_much(m: re.Match[str]) -> list[EffectSpec]:
    return [EffectSpec("add_mana", {
        "color": m.group("sym").strip("{}").upper(), "amount_from_trigger_event": "amount",
    })]


#: "add X mana in any combination of colors" / "add that much mana in any combination of {R} and/or {G}" (Grand Warlord
#: Radha, Klauth) and "add that much mana of any 1 color" (Photon), and the two-colour choice "add {R} or {G}" (Kessig
#: Naturalist): `AddManaEffect`'s ``"ANY"`` offer, narrowed to the named colours. A fixed count is that many single picks;
#: **documented simplification** for a variable amount (as for Culling Ritual): one colour pick covers the whole amount
#: instead of splitting it mana by mana.
_ADD_MANA_ANY_COMBINATION_RE = compile_clause(
    r"add (?:(?P<amount>x|that much|\d+) mana (?:in any combination of (?P<cols>colou?rs|"
    r"\{[wubrg]\}(?:(?:, | and/or |, and/or )\{[wubrg]\})*)|(?P<one_color>of any (?:1|one) colou?r))"
    r"|(?P<first>\{[wubrg]\}) or (?P<second>\{[wubrg]\}))"
)


def _add_mana_any_combination(m: re.Match[str]) -> Optional[list[EffectSpec]]:
    if m.group("first"):
        return [EffectSpec("add_mana", {
            "colors": ["ANY"], "any_color_choices": [m.group("first").strip("{}").upper(), m.group("second").strip("{}").upper()],
        })]
    amount = m.group("amount")
    if m.group("one_color") and amount.isdigit():
        # RULE 106.1: "N mana of any 1 color" is one colour pick covering all N (`add_mana_counted`'s ``any_amount``),
        # not N independent picks; only the variable "that much mana of any 1 color" (Photon) is built here.
        return None
    params: dict = {"colors": ["ANY"]}
    cols = m.group("cols")
    if cols and cols not in ("color", "colors", "colour", "colours"):
        params["any_color_choices"] = [c.upper() for c in re.findall(r"\{([wubrg])\}", cols)]
    if amount == "that much":
        params["any_amount_from_trigger_event"] = "amount"
    elif amount == "x":
        params["any_amount"] = "x"
    elif amount.isdigit() and int(amount) > 1:
        # A fixed "N mana in any combination" is exactly N independent single picks (RULE 106.1) — no simplification.
        return [EffectSpec("add_mana", dict(params)) for _ in range(int(amount))]
    return [EffectSpec("add_mana", params)]


def _add_mana_counted(m: re.Match[str]) -> list[EffectSpec]:
    if m.group("k"):
        return [EffectSpec("add_mana", {"colors": ["any"], "any_amount": int(m.group("k"))})]
    return [EffectSpec("add_mana", {"color": m.group("sym").strip("{}").upper(), "amount": int(m.group("n"))})]


def _add_mana_any_color(m: re.Match[str]) -> list[EffectSpec]:
    return [EffectSpec("add_mana", {"colors": ["any"]})]


#: PAR-124: "…, that player adds an additional {b}." (Bubbling Muck/High
#: Tide's own "whenever a player taps a `<land>` for mana" body) — "that
#: player" is RULE 605.1's tapper, not this ability's own controller,
#: reading `GameContext.trigger_event["controller_id"]` via `AddManaEffect.
#: recipient="event_controller"` (already built for Wild Growth's
#: identical "its controller adds…" shape).
_ADD_MANA_ADDITIONAL_EVENT_PLAYER_RE = compile_clause(
    rf"that player adds an additional (?P<syms>(?:{_MANA_SYMBOL}){{1,20}})"
)
#: "…its controller adds an additional `<mana>`" under "whenever enchanted land is tapped for mana" (Wild Growth,
#: Overgrowth, Dawn's Reflection, Market Festival) — the land's controller, who need not be the Aura's. The mana is
#: a symbol run, "1 mana of any color", or "2 mana in any combination of colors" — which is exactly two single
#: any-colour mana, each picked on its own (RULE 106.1), so no combination chooser is needed.
_ADD_MANA_ADDITIONAL_ITS_CONTROLLER_RE = compile_clause(
    r"its controller adds an additional (?:(?P<syms>(?:" + _MANA_SYMBOL + r"){1,20})|(?P<any>1 mana of any colou?r)"
    r"|(?P<combo>2 mana in any combination of colou?rs))"
)


def _add_mana_additional_event_player(m: re.Match[str]) -> list[EffectSpec]:
    groups = m.groupdict()
    if groups.get("any") or groups.get("combo"):
        return [
            EffectSpec("add_mana", {"colors": ["any"], "recipient": "event_controller"})
            for _ in range(2 if groups.get("combo") else 1)
        ]
    colors = [s.upper() for s in re.findall(r"\{([wubrgc])\}", m.group("syms"))]
    return [EffectSpec("add_mana", {"colors": colors, "recipient": "event_controller"})]


#: "Add `<sym>` / 1 mana of any color for each `<kind>` counter removed this
#: way." (Coalition Relic/Ventifact Bottle, PAR-66) — `GameContext.
#: counters_removed_this_way`'s own accumulator (bumped by a preceding
#: `remove_counters` clause in the same resolution), read through
#: `AddManaEffect.amount_from_context`/``any_amount_from_context`` exactly
#: like `permanents_destroyed_this_way` already feeds Culling Ritual's
#: hand-authored entry — this is the oracle-text route to the same
#: primitive. The counter *kind* word itself isn't re-checked here (a
#: single `remove_counters` clause only ever strips one named kind per
#: card today), so any kind word claims.
_ADD_MANA_PER_COUNTER_REMOVED_RE = compile_clause(
    r"add (?:(?P<any>1 mana of any colou?r)|(?P<sym>\{[wubrgc]\}))"
    r" for each [a-z]+ counters? removed this way"
)


def _add_mana_per_counter_removed(m: re.Match[str]) -> list[EffectSpec]:
    if m.group("any"):
        return [EffectSpec("add_mana", {
            "colors": ["any"], "any_amount_from_context": "counters_removed_this_way",
        })]
    color = m.group("sym").strip("{}").upper()
    return [EffectSpec("add_mana", {
        "color": color, "amount_from_context": "counters_removed_this_way",
    })]


#: "you may pay {E}{E}. If/When you do, <effect>." (RULE 122, Aether Chaser/
#: Herder/Inspector/Swooper) — a resolve-time optional energy payment gating
#: a follow-up. The follow-up is recursively parsed; a follow-up the parser
#: can't model leaves the whole clause unclaimed. "If you do" targets are
#: announced by the enclosing ability; targeted "when you do" needs a
#: separate RULE 603.12 reflexive trigger and remains fail-closed here.
_PAY_ENERGY_THEN_RE = compile_clause(
    r"you may pay (?P<pips>(?:\{e\})+)\.\s*(?P<link>if|when) you do,?\s*(?P<effect>.+)"
)


def _pay_energy_then(m: re.Match[str], reading: ClauseReading) -> Optional[list[EffectSpec]]:

    amount = m.group("pips").count("{e}")
    if len(re.findall(r"\btarget\b", m.group("effect"))) > 1:
        # Independent target groups need separate continuation groups;
        # this wrapper currently forwards one announced group only.
        return None
    sub = parse_effect_body(m.group("effect").strip(), reading=reading)
    if not sub:
        return None  # follow-up not modeled → whole clause unclaimed
    if m.group("link") == "when" and re.search(r"\btarget\b", m.group("effect")):
        # RULE 603.12: a reflexive target is chosen after payment, unlike
        # an "if you do" target announced with the enclosing ability.
        # PAR-207: `pay_cost_then` (`_pay_cost_then_general`) carries that as its ``then_trigger``, and charges
        # `{E}` through `_pay_player_cost`; this narrower row declines so that one reads it.
        return None
    return [EffectSpec("pay_energy_then", {"amount": amount, "effects": [s.to_dict() for s in sub]})]


#: MEC-18/RULE 603.5's general "You may `<cost-shaped action>`. When/If you
#: do, `<effect>`." — generalizes `_pay_cost_then_draw`/`_pay_energy_then`
#: from one hardcoded antecedent (a bare mana cost / `{E}` pips) and, for
#: the first, one hardcoded consequence (draw a card) to the *whole*
#: `ActivationCost` vocabulary `pay_cost_then`/`RulesEngine.
#: _request_pay_cost_then` already supports server-side (mana, sacrifice,
#: discard, life — see that method's own docstring) plus an arbitrary
#: recursively-parsed follow-up. No new engine primitive: `pay_cost_then`
#: was already general, just never had an oracle-text recognizer past the
#: two narrow shapes above.
#:
#: `<cost>` is matched against a **closed** whitelist of atomic clause
#: shapes rather than run through `costs.py`'s lenient substring search —
#: that search only *finds* a cost fragment inside arbitrary text, it
#: doesn't confirm the fragment is the *entire* clause, so a compound
#: antecedent ("discard your hand and draw two cards") could otherwise have
#: its un-matched tail silently dropped. The mana alternative excludes the
#: `{E}` symbol on purpose — `_can_pay_player_cost`/`_pay_player_cost` don't
#: charge `ActivationCost.pay_energy` at all (that's `pay_energy_then`'s own
#: job, tried above and first-match-wins), so letting it through here would
#: silently make an energy antecedent free. A targeted "If you do" payoff
#: announces targets with the enclosing spell/ability (RULE 601.2c);
#: "When you do" instead creates a reflexive trigger (RULE 603.12).
#:
#: Exported (not module-private in spirit, just in naming convention) so
#: `segmenter._PAY_ENERGY_THEN_PEEL_GUARD_RE` can protect the exact same
#: shapes from its own generic "you may " stripping — that peel is a
#: *different*, outer RULE 601.2c optionality (the whole ability, not this
#: sub-clause's cost), and the two must never drift apart or a clause this
#: handler recognizes would get its "you may" eaten before reaching here.
#:
#: The sacrifice alternative deliberately excludes the bare **self**-
#: sacrifice forms ("sacrifice it"/"this `<type>`"/"~") that `segmenter.
#: _SACRIFICE_THEN_WHEN_YOU_DO_RE` already claims (a plain, unconditional
#: sequence — sacrificing yourself is always legal once declared, so RULE
#: 603.5's antecedent can never fail, and that older path is strictly more
#: permissive than this one since it allows a *targeted* follow-up).
#: Routing self-sacrifice through here too would only lose coverage: this
#: handler's `_can_pay_player_cost` gate can genuinely fail an antecedent
#: (no legal permanent of the named type/no cards in hand), which is real
#: and worth being interactive about for a *typed* sacrifice/discard/life
#: payment. Self-sacrifice is handled by that separate antecedent path.
MAY_COST_THEN_CLAUSE = (
    # PAR-204 (RULE 118.8, a cost made of several parts): "you may pay {1} and 1 life / {1} and sacrifice an artifact /
    # {2}{R} and sacrifice a nonland permanent / {1}{R} and discard a card" (Miara, Sokenzan Smelter, Dreamshaper
    # Shaman) — mana plus ONE further part from the vocabulary `ActivationCost` charges whole (`_can_pay_player_cost`
    # / `_pay_player_cost`), so the payer is only asked when every part is affordable.
    r"pay (?:\{[wubrgcx0-9/]+\})+(?: and (?:sacrifice an? (?:nonland permanent|\w+)|discard a card|\d+ life))?"
    # PAR-207 (RULE 107.14, 118.3): "you may pay {E}{E}. When you do, <targeted effect>" -- energy is charged by
    # `_pay_player_cost` (`ActivationCost.pay_energy`); `_pay_energy_then` keeps the untargeted / "if you do" forms.
    r"|pay (?:\{e\})+"
    # PAR-207: a typed discard -- `costs.parse_activation_cost` reads the card type into ``discard_filter`` (Dokuchi
    # Silencer's "you may discard a creature card"). Only the type words that function reads, so "nonland" stays out.
    r"|discard an? (?:creature|land|nonland|artifact|enchantment|instant|sorcery|planeswalker) card"
    # PAR-148: "sacrifice another creature or an artifact" (Gut) — `costs.py`'s type-union words.
    r"|sacrifice an? (?:nonland permanent|\w+(?: or (?:an? )?\w+)?)"
    # PAR-285: a qualified pool -- "sacrifice a nontoken creature" (Feed the Pack), "a nonartifact creature" (Ravenous
    # Vampire), "a noncreature artifact" (Iron Man), "a legendary creature". `costs.parse_activation_cost` joins the
    # words into one permanent phrase that `continuous.matches_permanent_word` reads (every part must hold, RULE 701.17a).
    r"|sacrifice an? (?:non[a-z]+|legendary|snow|tapped|untapped) [a-z]+"
    r"|sacrifice another \w+(?: or (?:an? )?\w+)?"
    # PAR-152 (Strefan): "sacrifice two Blood tokens" — `costs.ActivationCost.sacrifice_count`.
    r"|sacrifice \d+ \w+(?: tokens)?"
    r"|discard (?:your hand|a card|\d+ cards?|[a-z]+ cards?)"
    # MEC-171: a typed pick from the graveyard ("exile another creature card from your graveyard", Resplendent Marshal);
    # `_pay_player_cost` makes it the payer's own choice and records the card for the "When you do" payoff.
    # Only when the payoff names the exiled card: any other "you may exile a card from your graveyard. When you do" keeps
    # the older rows (Kishla Trawlers), which a claim here would shadow.
    r"|exile (?:another|an?) (?:creature|land|artifact|enchantment|instant|sorcery|planeswalker) card from your graveyard"
    r"(?=\.\s*when you do,.*\bthe exiled card\b)"
    r"|pay \d+ life"
    # RULE 701.59a — a non-mana graveyard cost sized by total mana value;
    # `costs.parse_activation_cost` recognises it and `_can/_pay_player_cost`
    # charge it (`RulesEngine.collect_evidence`, PAR-29).
    r"|collect evidence \d+"
    # RULE 701.61a — "exile three graveyard cards or sacrifice a Food"
    # (`ActivationCost.forage`; `RulesEngine.forage`, PAR-29).
    r"|forage"
    # RULE 701.68 — "put N -1/-1 counters on a creature you control"
    # (`ActivationCost.blight`; `RulesEngine.blight(interactive=False)`, PAR-29).
    r"|blight \d+"
    # PAR-140 — "you may remove a menace counter from ~/it. When you do, …" (Biting-Palm Ninja,
    # Kappa Tech-Wrecker, Slumbering Walker's kindless form): charged off the ability's own source
    # (`RulesEngine._source_counter_removal`). "it" is only the source under a self trigger —
    # `_pay_cost_then_general` refuses it under a group trigger.
    r"|remove (?:a|an|\d+) (?:[+\-]\d/[+\-]\d |[a-z]+(?: strike)? )?counters? from (?:~|it|this [a-z]+)"
)
def _cost_text(cost: str) -> str:
    """The matched cost phrase as `costs.parse_activation_cost` reads it: a compound cost's bare "and 1 life" part is
    only recognised as "and pay 1 life" (otherwise it is left unrecognised and the life would never be charged)."""
    return re.sub(r" and (\d+ life)$", r" and pay \1", cost)


_PAY_COST_THEN_GENERAL_RE = compile_clause(
    r"you may (?P<cost>" + MAY_COST_THEN_CLAUSE + r")\.\s*(?P<link>if|when) you "
    # MEC-171: "When you discard a card this way" is the discard's own spelling of "When you do" (RULE 603.12).
    r"(?:do|(?<=when you )discard a card this way),?\s*(?P<effect>.+)"
)
#: RULE 603.5's *negative* antecedent: "you may `<cost>`. If you don't,
#: `<effect>`." (Chaos Spewer, Gutsplitter Gang, Scuzzback Scrounger — the
#: PAR-29 Blight batch's "if you don't" shape). The mirror of
#: `_PAY_COST_THEN_GENERAL_RE`: the effect goes in `pay_cost_then`'s
#: ``else_effects`` branch (`game/effects/core.py`'s `PayCostThenEffect`), which
#: fires only when the optional cost is *declined* or unpayable.
_PAY_COST_THEN_OR_ELSE_RE = compile_clause(
    r"you may (?P<cost>" + MAY_COST_THEN_CLAUSE + r")\.\s*if you don't,?\s*(?P<effect>.+)"
)


#: Spellings of "read this from the trigger's event", which is gone once a payment has been made.
_LIVE_EVENT_MARKERS = (
    '"trigger_subject": true', '"target_kind": "trigger_subject"', '"dealer_event_key"',
    '"trigger_event_key"', '"referent": "trigger_event"', '"amount_from_trigger_event"',
    '"count_from_trigger_event"',
)


def _remembered_group_referent(specs: "list[EffectSpec]") -> Optional[list[EffectSpec]]:
    """PAR-123: a payment's "if you do" body runs after the trigger's event window has closed, so a
    group-trigger pronoun inside it must read the subject `PayCostThenEffect` remembers rather than
    the event. Rewrites the firing-object sentinel to ``remembered``; ``None`` if anything else still
    needs the live event (it would resolve to nothing)."""
    def rewrite(node: Any) -> Any:
        if isinstance(node, dict):
            out = {k: rewrite(v) for k, v in node.items()}
            params = out.get("params") or {}
            if out.get("type") == "trigger_subject_referent" and params.get("event_key") == GROUP_SUBJECT_KEY_SENTINEL:
                out["params"] = {**params, "event_key": "remembered"}
            elif out.get("type") == "copy_permanent" and params.get("referent") == "trigger_event":
                # "create a token that's a copy of it": the copy reads the remembered object as the
                # referent instead of the event that is no longer live.
                return {"type": "trigger_subject_referent", "params": {
                    "event_key": "remembered",
                    "effects": [{**out, "params": {**params, "referent": "previous"}}],
                }}
            elif out.get("type") == "grant_keyword_to_trigger_subject" and params.get("event_key") == GROUP_SUBJECT_KEY_SENTINEL:
                # "…it gains haste until end of turn" after a payment (Olivia): the remembered
                # object, granted through the ordinary previous-pick pump.
                return {"type": "trigger_subject_referent", "params": {
                    "event_key": "remembered",
                    "effects": [{"type": "pump", "params": {
                        "keywords": [params.get("keyword", "haste")], "previous_subject": True,
                    }}],
                }}
            if out.get("trigger_subject_key") == GROUP_SUBJECT_KEY_SENTINEL:
                out["trigger_subject_key"] = "remembered"
            return out
        if isinstance(node, list):
            return [rewrite(v) for v in node]
        return node

    rewritten = [rewrite(spec.to_dict()) for spec in specs]
    text = json.dumps(rewritten, default=str)
    if GROUP_SUBJECT_KEY_SENTINEL in text or any(marker in text for marker in _LIVE_EVENT_MARKERS):
        return None
    return [EffectSpec(d["type"], d.get("params") or {}, condition=d.get("condition")) for d in rewritten]


#: Composition nodes whose body is announced with the node (RULE 601.2c): a target inside one is the node's own.
_BODY_ANNOUNCING_NODES = frozenset({"seq", "bind"})


def _body_has_target(effects: Any) -> bool:
    """Whether any effect of a serialized ``seq`` / ``bind`` body announces a RULE 115 target (recursing through nested
    bodies) -- PAR-203's "choose a card name, then target player reveals …" wraps its tail in one."""
    for effect in effects or []:
        params = effect.get("params") or {}
        if params.get("target_kind"):
            return True
        if effect.get("type") in _BODY_ANNOUNCING_NODES and _body_has_target(params.get("effects")):
            return True
    return False


#: PAR-204 (RULE 107.3a): "…you may pay {X}. If you do, draw X cards. X can't be greater than the amount of life you
#: gained this turn." (Shanna, Purifying Blade / Mortarion) — the announced X is capped by a turn-total the engine
#: already tracks; the quantity is a `continuous.count_selector` name.
_X_CAP_QUANTITIES: dict[str, str] = {
    "the amount of life you gained this turn": "life_gained_this_turn",
    "the amount of life you lost this turn": "life_lost_this_turn",
}
_X_CAP_RIDER_RE = re.compile(
    r"\.\s*x can'?t be greater than (?P<quantity>" + "|".join(map(re.escape, _X_CAP_QUANTITIES)) + r")\.?$",
    re.IGNORECASE,
)


#: PAR-208 (RULE 608.2h): after "sacrifice a creature", a payoff that measures "that creature's power" / "its toughness"
#: means the sacrificed object's last-known value. `RulesEngine.note_sacrificed` stamps those on the ability's source,
#: and `count_phrase.parse_amount_term` already reads the spelled-out "the sacrificed creature's power".
_SACRIFICE_ANTECEDENT_RE = re.compile(r"^(?:sacrifice (?:another|an?|\d+) (?!it\b)|sacrifice a nontoken )", re.IGNORECASE)
_SACRIFICED_PRONOUN_RE = re.compile(
    r"\b(?:that (?:creature|permanent|artifact|land)'s|its) (?P<what>power|toughness|mana value)\b", re.IGNORECASE
)


def sacrificed_referent_payoff(antecedent: str, payoff: str) -> str:
    """``payoff`` with "that creature's power" spelled "the sacrificed creature's power" when ``antecedent`` is the
    ability's own sacrifice of a chosen permanent; otherwise unchanged."""
    if _SACRIFICE_ANTECEDENT_RE.match(antecedent.strip()) is None:
        return payoff
    return _SACRIFICED_PRONOUN_RE.sub(lambda m: f"the sacrificed creature's {m.group('what').lower()}", payoff)


#: What a payoff reads from the object its antecedent instruction moved (`game/cost_referents.py`): a recorded-referent
#: count selector, the `sacrificed_cost_*` scalars, or a filter against the recorded object.
_RECORDED_REFERENT_MARKERS = ("cost_referent_", "sacrificed_cost_", "shares_creature_type_with_referent")


def _reads_recorded_referent(spec: EffectSpec) -> bool:
    """RULE 603.12 + 608.2h (MEC-171): a "When you do" payoff that reads the antecedent's recorded object is a real
    reflexive trigger on the stack (the record is snapshotted onto it), even when it announces no target."""
    text = json.dumps(spec.to_dict(), default=str)
    return any(marker in text for marker in _RECORDED_REFERENT_MARKERS)


def _pay_cost_then_general(m: re.Match[str], reading: ClauseReading) -> Optional[list[EffectSpec]]:
    if m.group("link") == "if" and re.fullmatch(r"pay (?:\{e\})+", m.group("cost")):
        return None  # PAR-207: an energy payment's "if you do" stays `_pay_energy_then`'s (it keeps the caller's reading)
    group = reading.group_clause
    if group and re.match(r"remove .* from it$", m.group("cost")):
        return None  # under a group trigger "it" is the firing object, not the source that pays
    effect_text = sacrificed_referent_payoff(m.group("cost"), m.group("effect").strip())
    x_cap = _X_CAP_RIDER_RE.search(effect_text)
    if x_cap is not None:
        if "{x}" not in m.group("cost"):
            return None  # a cap on an X nobody announces
        effect_text = effect_text[:x_cap.start()].rstrip(". ") + "."
    parts = re.split(r"\.\s*otherwise,?\s+|\.\s*if you don'?t,\s*", effect_text, maxsplit=1)  # PAR-208: "if you don't," too
    if group:
        # The branch runs once the payment is made, after the trigger's event window has closed, so
        # a pronoun in it names the object `remember_trigger_subject` stamped on the source: read as
        # the previous pick, behind a seed of that remembered object.
        sub = parse_effect_body(parts[0], reading=ClauseReading(previous_subject=True))
        if sub:
            sub = [EffectSpec("trigger_subject_referent", {"event_key": "remembered"}), *sub]
        else:
            grouped = parse_effect_body(parts[0], reading=ClauseReading(group_subject=True))
            sub = _remembered_group_referent(grouped) if grouped else None
    else:
        sub = parse_effect_body(parts[0], reading=ClauseReading(self_subject=True))
    if not sub:
        return None  # follow-up not modeled → whole clause unclaimed
    if m.group("link") == "when" and any(
        s.params.get("target_kind") or _reads_recorded_referent(s)
        or (s.type in _BODY_ANNOUNCING_NODES and _body_has_target(s.params.get("effects")))
        or (s.type == "fight" and s.params.get("other_kind") not in (None, "previous_target", "previous_target_2", "trigger_subject", "attached_permanent")) for s in sub
    ):
        # RULE 603.12: only "When you do" creates a reflexive trigger.
        # "If you do" uses the enclosing spell/ability's announced targets.
        if len(parts) > 1:
            return None  # an otherwise rider on a reflexive trigger is ambiguous
        return [EffectSpec("pay_cost_then", {
            "cost": _cost_text(m.group("cost")),
            "then_trigger": [s.to_dict() for s in sub],
            **({"remember_trigger_subject": True} if group else {}),
        })]
    params: dict = {"cost": _cost_text(m.group("cost")), "effects": [s.to_dict() for s in sub]}
    if x_cap is not None:
        params["x_cap_selector"] = _X_CAP_QUANTITIES[x_cap.group("quantity").lower()]
    if len(parts) > 1:
        otherwise = parse_effect_body(
            parts[1], reading=ClauseReading(self_subject=True, previous_subject=announces_creature_target(sub)),
        )
        if not otherwise or any(s.params.get("target_kind") for s in otherwise):
            return None
        params["else_effects"] = [s.to_dict() for s in otherwise]
    if group or any(s.params.get("trigger_subject_key") == "remembered" for s in sub):
        params["remember_trigger_subject"] = True
    return [EffectSpec("pay_cost_then", params)]


#: MEC-103 (RULE 701.21, 603.12): "[you may] sacrifice any number of / up to N
#: `<type>`. When you sacrifice one or more `<type>` this way, `<payoff>`" — the
#: payoff reads "that many", the count actually sacrificed (Ravenous Rotbelly,
#: Nyssa of Traken). Kept apart from `pay_cost_then_general`, whose cost is a
#: fixed "sacrifice a `<type>`": here the *number* is the player's choice.
#: `<what>` is one bare (plural) type/subtype word, singularized below.
_SACRIFICE_CHOSEN_THEN_RE = compile_clause(
    r"(?:you may )?sacrifice (?:any number of|up to (?P<n>\d+)) (?P<what>[a-z]+?)s?\.\s*"
    r"when you sacrifice (?:1|one) or more [a-z]+ this way,?\s*(?P<effect>[^.]+\.?)"
)
#: "that many" bound to a placeholder count the parsed body is rewritten from.
_THAT_MANY_PLACEHOLDER = 2
_THAT_MANY_COUNT_KEYS = ("count", "count_max", "amount")


def _bind_that_many(value: Any) -> Any:
    """Turn the placeholder count back into the ``"x"`` sentinel (bound to the
    sacrificed count at resolve time, `RulesEngine._apply_choose_objects_tail`)."""
    if isinstance(value, dict):
        return {
            k: ("x" if k in _THAT_MANY_COUNT_KEYS and v == _THAT_MANY_PLACEHOLDER else _bind_that_many(v))
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [_bind_that_many(v) for v in value]
    return value


def _sacrifice_chosen_then(m: re.Match[str]) -> Optional[list[EffectSpec]]:

    effect = m.group("effect").strip()
    if "that many" not in effect or re.search(r"\d", effect):
        return None  # only the "that many" payoff; any other number would be rewritten wrongly
    sub = parse_effect_body(
        effect.replace("that many", str(_THAT_MANY_PLACEHOLDER)), reading=ClauseReading(self_subject=True),
    )
    if not sub:
        return None
    params: dict = {
        "what": m.group("what"),
        "count": int(m.group("n")) if m.group("n") else "any",
        "trigger": [_bind_that_many(s.to_dict()) for s in sub],
    }
    return [EffectSpec("sacrifice_chosen_then", params)]


#: PAR-286 (RULE 603.12 + 608.2c): "[you may] <tap/sacrifice/discard/exile> any number of / one or more `<pool>`. When
#: you do, `<payoff>`" whose payoff measures how many the first instruction actually handled ("that many", "that
#: much", "-X/-X, where X is the number of cards exiled this way"): Yotia Declares War, Miasma Demon, Swashbuckler
#: Extraordinaire, Specter of Mortality. The pick is a `choose_objects` whose ``then_that_many.trigger`` is the
#: reflexive payoff with the picked count bound in (the MEC-103 mechanism, `_apply_choose_objects_tail`), so a count
#: of 0 creates no trigger and a "up to that many target" payoff announces its targets as the trigger is put on the stack.
_ANY_NUMBER_WHEN_YOU_DO_RE = compile_clause(
    r"(?:you may )?(?P<verb>tap|sacrifice|discard|exile) (?:any number of|(?:1|one) or more) (?P<what>[a-z ]+?)"
    r"(?P<zone> from your graveyard)?\.\s*when you do,?\s*(?P<effect>[^.]+\.?)"
)
#: The tail that names the handled count in words: "-X/-X, where X is the number of cards exiled this way".
_WHERE_X_THIS_WAY_RE = re.compile(r",? where x is the number of [a-z ]+? (?:tapped|sacrificed|discarded|exiled) this way")
_THAT_MANY_WORDS_RE = re.compile(r"\bthat (?:many|much)\b")
_X_WORD_RE = re.compile(r"(?<![a-z{])x(?![a-z}])")
#: Placeholder magnitudes a body is parsed with, then rewritten to the "x" sentinel; the first one the payoff text
#: does not already print (so a printed "-2/-2" can never be mistaken for the count).
_PICKED_COUNT_PLACEHOLDERS = (7, 6, 9, 8)
#: Spec params whose value can be the handled count (power / toughness for "-X/-X", the target counts for "up to that many").
_PICKED_COUNT_KEYS = ("count", "count_max", "amount", "target_count", "power", "toughness")
_ANY_NUMBER_POOL_ACTIONS = {"tap": "tap", "sacrifice": "sacrifice", "discard": "discard", "exile": "exile"}


def _bind_picked_count(value: Any, placeholder: int) -> Any:
    if isinstance(value, dict):
        return {
            k: ("x" if k in _PICKED_COUNT_KEYS and v == placeholder
                else "-x" if k in _PICKED_COUNT_KEYS and v == -placeholder
                else _bind_picked_count(v, placeholder))
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [_bind_picked_count(v, placeholder) for v in value]
    return value


def _any_number_when_you_do(m: re.Match[str], reading: ClauseReading) -> Optional[list[EffectSpec]]:
    verb, what, from_graveyard = m.group("verb"), m.group("what"), bool(m.group("zone"))
    raw_effect = m.group("effect").strip().rstrip(". ")
    effect = _WHERE_X_THIS_WAY_RE.sub("", raw_effect)
    if effect != raw_effect:
        effect = _X_WORD_RE.sub("that many", effect)
    if not _THAT_MANY_WORDS_RE.search(effect):
        return None  # the payoff must actually read the count
    placeholder = next((n for n in _PICKED_COUNT_PLACEHOLDERS if str(n) not in effect), None)
    if placeholder is None:
        return None
    # Where the pool lives: a card exiled from the graveyard; otherwise the controller's own untapped / sacrificable
    # permanents or their hand (discard).
    if (verb == "exile") != from_graveyard:
        return None
    pool_phrase = what.removesuffix(" you control")
    if verb == "tap":
        if not pool_phrase.startswith("untapped "):
            return None
        pool_phrase = pool_phrase.removeprefix("untapped ")
    pool = parse_count_phrase(pool_phrase)
    if pool is None or set(pool.get("filter") or {}) - {"card_type", "subtype"}:
        return None
    params: dict = {
        "action": _ANY_NUMBER_POOL_ACTIONS[verb], "what": "permanent", "count": "all", "optional": True,
    }
    if pool.get("filter"):
        params["permanent_filter"] = dict(pool["filter"])
    if verb == "tap":
        params["require_untapped"] = True
    elif verb == "discard":
        params["pool_zones"] = ["hand"]
    elif verb == "exile":
        params["pool_zone"] = "graveyard"
    sub = parse_effect_body(
        _THAT_MANY_WORDS_RE.sub(str(placeholder), effect) + ".", reading=ClauseReading(self_subject=True),
    )
    if not sub:
        return None
    bound = [_bind_picked_count(s.to_dict(), placeholder) for s in sub]
    if '"x"' not in json.dumps(bound) and '"-x"' not in json.dumps(bound):
        return None  # the count reached nothing
    params["then_that_many"] = {"trigger": bound}
    return [EffectSpec("choose_objects", params)]


#: MEC-104: "draw cards equal to the number of opponents dealt damage this way. If you do,
#: discard that many cards." (Hordewing Skaab) — the count is the trigger's own
#: ``matching_opponents`` (`binding.core`'s contributor capture); the "you may" is the ability's.
_DRAW_OPPONENTS_DAMAGED_DISCARD_RE = compile_clause(
    r"draw cards equal to the number of opponents dealt damage this way\.\s*"
    r"if you do,? discard that many cards\.?"
)


def _draw_opponents_damaged_discard(m: re.Match[str]) -> Optional[list[EffectSpec]]:
    field = "matching_opponents"
    return [
        EffectSpec("draw", {"count_from_trigger_event": field}),
        EffectSpec("discard", {"count_from_trigger_event": field}),
    ]


def _pay_cost_then_or_else(m: re.Match[str]) -> Optional[list[EffectSpec]]:
    """"you may `<cost>`. If you don't, `<effect>`." — the else-branch
    sibling of `_pay_cost_then_general` (PAR-29 Blight batch)."""

    sub = parse_effect_body(m.group("effect").strip(), reading=ClauseReading(self_subject=True))
    if not sub:
        return None
    if any(s.params.get("target_kind") not in (None, "source") for s in sub):
        return None  # a targeted else-branch can't resolve off-stack either ("source" is not a pick)
    return [EffectSpec("pay_cost_then", {
        "cost": _cost_text(m.group("cost")),
        "effects": [],
        "else_effects": [s.to_dict() for s in sub],
    })]


#: MEC-172 (RULE 118.12 + 603.12): "sacrifice ~ unless you `<cost>`. When you `<do / discard a card this way>`, <payoff>"
#: (Argentum Masticore) -- the mandatory pay-or-lose-it of `sacrifice_unless_pay`, with a reflexive payoff once the cost is
#: paid. It is `pay_cost_then`: paying fires the `then_trigger`, declining (or being unable to pay, which is never asked)
#: sacrifices the source, which is exactly the "unless". The payoff may read what the payment moved (`cost_referents`).
_SACRIFICE_SELF_UNLESS_THEN_RE = compile_clause(
    r"sacrifice (?:~|this [a-z]+) unless you (?P<cost>discard an? (?:creature|land|nonland|artifact|enchantment|instant|sorcery|planeswalker) card|discard a card)"
    r"\.\s*when you (?:do|discard a card this way),?\s*(?P<effect>.+)"
)


def _sacrifice_self_unless_then(m: re.Match[str]) -> Optional[list[EffectSpec]]:
    sub = parse_effect_body(m.group("effect").strip(), reading=ClauseReading(self_subject=True))
    if not sub or not any(s.params.get("target_kind") or _reads_recorded_referent(s) for s in sub):
        return None  # a payoff with neither a target nor a recorded referent is not what makes this a reflexive trigger
    return [EffectSpec("pay_cost_then", {
        "cost": _cost_text(m.group("cost")),
        "then_trigger": [s.to_dict() for s in sub],
        "else_effects": [EffectSpec("sacrifice_self", {}).to_dict()],
    })]


#: PAR-79 seventh increment: "return another/`<N>` other `<type>`[s] you
#: control to its/their owner's/owners' hand" (Biblioplex Kraken) and "tap
#: another/`<N>` other untapped `<type>`[s] you control" (Gravelgill
#: Scoundrel/Tidal Terror) as ordinary resolve-time effect bodies — RULE
#: 608.2c's "the resolving effect itself makes this choice", not a RULE 115
#: target (neither clause has the word "target", so there's no announced
#: target to fizzle if the chosen creature becomes illegal between trigger
#: and resolution, unlike modeling this as a `target_kind` pick would risk).
#: No new engine primitive: `ChooseObjectsEffect`/`"choose_objects"`
#: (`RulesEngine._request_choose_objects`, ``action="tap"``/
#: ``"return_to_hand"``) already is this project's general "which one of my
#: own permanents" chooser (Tevesh Szat's "sacrifice another creature or
#: planeswalker", Cloudstone Curio's bounce) — ``exclude_self`` already
#: existed for the "another"/"other" exclusion, and only
#: ``require_untapped`` (this increment) was missing, for the "untapped"
#: qualifier "tap another untapped creature" needs. Once these parse as an
#: ordinary (non-targeted) effect body, `_may_effect_then` right below
#: (the sixth increment's "You may `<effect>`. If you do, `<effect2>`."
#: wrapper) picks them up with no changes of its own — it already rejects
#: only a *targeted* antecedent, and neither of these is one.
_RETURN_ANOTHER_YOU_CONTROL_RE = compile_clause(
    r"return (?:another|(?P<n>\d+) other) (?P<type>[a-z]+?)s? you control "
    r"to (?:its owner's|their owners') hand"
)


def _return_another_you_control(m: re.Match[str]) -> list[EffectSpec]:
    count = int(m.group("n")) if m.group("n") else 1
    return [EffectSpec("choose_objects", {
        "action": "return_to_hand", "what": m.group("type"),
        "count": count, "exclude_self": True,
    })]


_TAP_ANOTHER_UNTAPPED_YOU_CONTROL_RE = compile_clause(
    r"tap (?:another|(?P<n>\d+) other) untapped (?P<type>[a-z]+?)s? you control"
)


def _tap_another_untapped_you_control(m: re.Match[str]) -> list[EffectSpec]:
    count = int(m.group("n")) if m.group("n") else 1
    return [EffectSpec("choose_objects", {
        "action": "tap", "what": m.group("type"),
        "count": count, "exclude_self": True, "require_untapped": True,
    })]


#: Exported so `segmenter._PAY_ENERGY_THEN_PEEL_GUARD_RE` can protect these
#: antecedent shapes from `peel_optional` the same way it already
#: protects `MAY_COST_THEN_CLAUSE` (same "so this guard can never drift
#: out of sync" reasoning that constant's own docstring gives). A plain
#: (non-capturing) mirror of `_RETURN_ANOTHER_YOU_CONTROL_RE`/
#: `_TAP_ANOTHER_UNTAPPED_YOU_CONTROL_RE` rather than their own
#: ``.pattern`` — both use the same group names (``n``/``type``), and the
#: guard embeds this alongside `MAY_COST_THEN_CLAUSE` in one compiled
#: regex, where a repeated group name is a `re.error`, not just a style
#: nit.
MAY_EFFECT_THEN_ANTECEDENT_PHRASES = (
    r"return (?:another|\d+ other) [a-z]+?s? you control to (?:its owner's|their owners') hand"
    r"|tap (?:another|\d+ other) untapped [a-z]+?s? you control"
    # PAR-124 (Magitek Scythe): "you may attach it to target creature you
    # control. if you do, `<effect>`." — see `_MAY_ATTACH_IF_YOU_DO_RE`'s
    # own docstring for why this one *keeps* its RULE 115 target (unlike
    # every other antecedent above, which are all targetless) instead of
    # going through `_may_effect_then`'s target-rejecting composition.
    r"|attach it to target creature you control"
    # MEC-99 (Gaze of Pain): "you may choose to have it deal damage equal to
    # its power to a target creature. if you do, `<effect>`." — a plain
    # (non-capturing) mirror of `_MAY_HAVE_IT_DEAL_DAMAGE_EQUAL_TO_POWER_RE`'s
    # own target phrase, for the same reason the Magitek Scythe row above
    # keeps its RULE 115 target un-peeled instead of going through `_may_
    # effect_then`'s target-rejecting composition.
    r"|choose to have it deal damage equal to its power to (?:a |up to (?:one|1) )?target [a-z]+"
    # PAR-152 (Ultra Magnus): "you may put a `<type>` card from your hand onto the battlefield tapped and attacking.
    # If you do, …" — the pick itself is the "may" (`PutFromHandOntoBattlefieldEffect` is optional), so the
    # un-peeled `optional` wrapper carries both halves and `_fold_placement_tails` moves the follow-up inside.
    r"|put an? [a-z ,]+? card from your hand onto the battlefield tapped and attacking"
    # PAR-152 (Fireflux Squad): `_MAY_EXILE_TARGET_IF_YOU_DO_RE` keeps its target un-peeled like the attach row.
    r"|exile (?:another |other )?target [a-z ]+? you control"
)


#: PAR-79 sixth increment: "You may `<effect>`. If you do, `<effect2>`."
#: (Biblioplex Kraken/Gravelgill Scoundrel/Tidal Terror/Saprazzan Breaker-
#: shaped) — `_PAY_COST_THEN_GENERAL_RE`'s antecedent is cost-shaped only
#: (`MAY_COST_THEN_CLAUSE`'s closed vocabulary); these cards' antecedent is
#: itself an ordinary *resolving effect* ("return another creature you
#: control to its owner's hand", "tap another untapped creature you
#: control", "mill a card"), not a cost payment at all — a genuinely
#: different shape, not a wider cost vocabulary. No new engine primitive,
#: though: `OptionalEffect`'s own docstring already spells out exactly this
#: composition — "'You may sacrifice a creature. If you do, draw two
#: cards.' is this node around a seq, not a new fused type" — RULE 603.5's
#: "if you do" is automatically satisfied by sequencing both effects inside
#: one `optional` wrapper, since the whole body (including the "if you do"
#: half) simply never runs at all when the player declines. Tried *after*
#: `pay_cost_then_general`/`pay_cost_then_or_else` (first-match-wins) so a
#: genuinely cost-shaped antecedent still gets the more faithful
#: interactive-affordability handling those give it, not this cruder wrap.
_MAY_EFFECT_THEN_RE = compile_clause(
    r"you may (?P<effect1>.+?)\.\s*if you do,\s*(?P<effect2>.+)"
)


#: PAR-124: "you may attach it to target creature you control. if you do,
#: `<effect>`." (Magitek Scythe's own ETB) — unlike every `_may_effect_
#: then` antecedent, this one keeps a real RULE 115 target: `AttachEffect`'s
#: `target_kind="creature_you_control"` is announced normally when this
#: triggered ability goes on the stack (RULE 601.2c), same as any other
#: printed target — `_may_effect_then`'s own "no way to announce a target
#: mid-resolution" reasoning doesn't apply here at all, since nothing is
#: announced mid-resolution; only *whether* the optional body runs is
#: decided at resolution (RULE 601.2b), which `OptionalEffect.target_specs`
#: is explicitly built to support (its own docstring's Choking Tethers
#: precedent — "you may tap target creature"). The follow-up's own "that
#: creature" is the ordinary `previous_subject` referent onto the same
#: chosen target (`_apply_effects_partitioned`'s shared "who did the
#: previous clause act on" tracking, threaded through `OptionalEffect`'s own
#: `_run`), exactly as if "attach" were any other targeted antecedent
#: clause in an ordinary (non-optional) body.
_MAY_ATTACH_IF_YOU_DO_RE = compile_clause(
    r"you may attach it to target creature you control\.\s*if you do,\s*(?P<effect2>.+)"
)


def _may_attach_if_you_do(m: re.Match[str]) -> Optional[list[EffectSpec]]:

    second = parse_effect_body(m.group("effect2").strip(), reading=ClauseReading(previous_subject=True))
    if not second:
        return None
    if any(s.params.get("target_kind") for s in second):
        return None  # a second RULE 115 target has nowhere to be announced from
    attach_spec = EffectSpec("attach", {"target_kind": "creature_you_control"})
    return [EffectSpec("optional", {
        "effects": [attach_spec.to_dict()] + [s.to_dict() for s in second],
        "if_you_do_from": 1,  # RULE 608.2c: the follow-up needs the attach to have happened
    })]


#: PAR-152 (Fireflux Squad): "you may exile another target attacking creature you control. If you do, `<effect>`." —
#: the exile keeps its RULE 115 target (announced when the trigger goes on the stack, `OptionalEffect` only decides
#: at resolution whether it happens, like `_MAY_ATTACH_IF_YOU_DO_RE`); the follow-up runs only if it was exiled.
_MAY_EXILE_TARGET_IF_YOU_DO_RE = compile_clause(
    r"you may exile (?P<target>(?:another |other )?target [a-z ]+? you control)\.\s*if you do,\s*(?P<effect2>.+)"
)


def _may_exile_target_if_you_do(m: re.Match[str]) -> Optional[list[EffectSpec]]:

    first = parse_effect_body(f"exile {m.group('target')}")
    second = parse_effect_body(m.group("effect2").strip())
    if not first or len(first) != 1 or first[0].type != "exile" or not second:
        return None
    if any(s.params.get("target_kind") for s in second):
        return None  # a second RULE 115 target has nowhere to be announced from
    return [EffectSpec("optional", {
        "effects": [first[0].to_dict()] + [s.to_dict() for s in second], "if_you_do_from": 1,  # RULE 608.2c
    })]


#: MEC-99: "you may choose to have it deal damage equal to its power to
#: `<target>`. if you do, it assigns no combat damage this turn." (Gaze of
#: Pain's own turn-scoped trigger body, RULE 510.1e) — a `damage_equal_to_
#: power` dealer plus a `prevent_combat_damage_dealt` flag, both wrapped in
#: one `optional`, and both reading "it" as the RULE 603.1 group-subject
#: creature that fired this trigger (``dealer_kind="trigger_subject"``/
#: ``subject="trigger_subject"``) rather than the ability's own source — a
#: temporary triggered ability granted by a sorcery has no combat-relevant
#: source of its own to flag. Narrowly matched rather than routed through
#: the generic `_may_effect_then`/`_MAY_EFFECT_THEN_RE` composition: that
#: recursion parses each half with ``self_subject=True``, never ``group_
#: subject=True``, so it can reach neither the group-subject dealer nor the
#: group-subject "it assigns no combat damage" clause — both primitives
#: already exist (`effects.DamageEqualToPowerEffect`/`PreventCombatDamage
#: DealtEffect`), this is only the recognition.
_MAY_HAVE_IT_DEAL_DAMAGE_EQUAL_TO_POWER_RE = compile_clause(
    rf"you may choose to have it deal damage equal to its power to (?:a )?{TARGET}\.\s*"
    r"if you do,\s*it assigns no combat damage this turn\.?"
)


def _may_have_it_deal_damage_equal_to_power(m: re.Match[str]) -> Optional[list[EffectSpec]]:
    recipient = _power_recipient(m.group("target"))
    if recipient is None:
        return None
    return [EffectSpec("optional", {
        "effects": [
            EffectSpec("damage_equal_to_power", {
                "dealer_kind": "trigger_subject", "target_kind": recipient,
                **optional_param(m),
            }).to_dict(),
            EffectSpec("assign_no_combat_damage", {"subject": "trigger_subject"}).to_dict(),
        ],
    })]


#: PAR-111: "whenever a creature an opponent controls enters, you may **have that player lose N life**."
#: (Blood Seeker, Suture Priest) — the controller of the firing object loses the life, while the ability's own
#: controller is the one asked: `segmenter.peel_optional` has already taken the "you may" off the body (the
#: trigger is optional), so this is the group-subject `lose_life` row with the entering creature's controller
#: (`_ENTERING_CONTROLLER`) as the player.
_HAVE_THAT_PLAYER_LOSE_LIFE_RE = compile_clause(rf"have that player lose {NUMBER} life")


def _have_that_player_lose_life(m: re.Match[str]) -> list[EffectSpec]:
    return [EffectSpec("lose_life", {"amount": int(m.group("n")), "player": ENTERING_CONTROLLER})]


def _may_effect_then(m: re.Match[str], reading: ClauseReading) -> Optional[list[EffectSpec]]:
    # The attached-host fact travels into both halves: "you may sacrifice it" under an equipped-creature trigger
    # names the host, which no row may read as the source.
    inner_reading = ClauseReading(self_subject=True, attached_subject=reading.attached_subject)
    first = parse_effect_body(m.group("effect1").strip(), reading=inner_reading)
    if not first:
        return None
    # PAR-208: "you may exile a creature card from your graveyard. If you do, ..." -- the resolving player's own
    # pick (RULE 608.2d), not a RULE 115 target, when the antecedent never says "target".
    if len(first) == 1 and re.search(r"\btarget\b", m.group("effect1")) is None:
        first = [_untargeted_own_choice(first[0])]
    # PAR-204 (Cyclone Sire/Noyan Dar/Wall of Resurgence): "you may put 3 +1/+1 counters on target land you control.
    # If you do, that land becomes a 0/0 Elemental creature …". A single targeted antecedent keeps its RULE 115
    # target: it is announced when the ability goes on the stack (RULE 601.2c, `OptionalEffect.target_specs`), only
    # *whether* it happens is decided at resolution, and the follow-up's "that land" is the same pick.
    targeted_antecedent = (
        len(first) == 1 and bool(first[0].params.get("target_kind"))
        and re.search(r"\btarget\b", m.group("effect1")) is not None and announces_creature_target(first)
    )
    if targeted_antecedent:
        inner_reading = ClauseReading(previous_subject=True, attached_subject=reading.attached_subject)
    # Any other targeted antecedent needs its own announced-target step this off-stack wrapper has no way to give
    # it (same reasoning `_pay_cost_then_general`/`_pay_cost_then_or_else` already apply to a targeted follow-up)
    # — fail closed rather than silently drop the target.
    elif any(s.params.get("target_kind") for s in first):
        return None
    # PAR-208 (RULE 608.2c): "... If you do, Y. Otherwise / If you don't, Z." -- Z runs when the player declined,
    # could not perform X, or X changed nothing (`OptionalEffect.else_specs`, `IfYouDoEffect`).
    payoff_text, *rest = _OTHERWISE_SPLIT_RE.split(m.group("effect2").strip(), maxsplit=1)
    second = parse_effect_body(sacrificed_referent_payoff(m.group("effect1"), payoff_text), reading=inner_reading)
    if not second:
        return None
    if any(s.params.get("target_kind") for s in second):
        return None
    otherwise: list[EffectSpec] = []
    if rest:
        otherwise = parse_effect_body(rest[0].strip(), reading=ClauseReading(self_subject=True)) or []
        if not otherwise or any(s.params.get("target_kind") for s in otherwise):
            return None
    # RULE 608.2c: "if you do" -- the second part waits for the first to have been performed (`IfYouDoEffect`), which
    # the engine can only see for antecedents with an observable footprint; any other stays unclaimed.
    if not if_you_do_antecedent_ok([s.to_dict() for s in first]):
        return None
    return [EffectSpec("optional", {
        "effects": [s.to_dict() for s in first] + [s.to_dict() for s in second],
        "if_you_do_from": len(first),
        **({"else_effects": [s.to_dict() for s in otherwise]} if otherwise else {}),
    })]


#: PAR-207 (RULE 603.12): "<action>. **When you do**, <effect>." -- a reflexive trigger fired by an action the
#: ability's own earlier sentence performed (Kroxa and Kunoros, Kishla Trawlers, Wick's Patrol, The Fire Nation
#: Drill ...). The payoff is a fresh triggered ability, so its targets are chosen only after the action happened;
#: the action is a mandatory instruction here because a leading "you may" is either the whole ability's
#: (`peel_optional` keeps the pair together once this row reads it) or a cost (`pay_cost_then_general`, tried first).
#: The antecedent must leave an observable footprint (`spec.if_you_do_antecedent_ok`: the engine checks that it
#: actually changed the game, RULE 608.2c) and must not announce a target of its own. A payoff naming the
#: antecedent's object ("it", "that creature", "the exiled card") fails closed: nothing here can say which object
#: that is.
_ACTION_WHEN_YOU_DO_RE = compile_clause(r"(?P<action>(?!you may\b).+?)\.\s*when you do,\s*(?P<payoff>.+)")
_PAYOFF_PRONOUN_RE = re.compile(
    r"\b(?:it|its|they|them|their|those|that (?:creature|permanent|card|player|land|token|artifact)"
    r"|the (?:exiled|sacrificed|discarded|milled|returned|tapped|chosen|revealed|amassed) \w+)\b",
    re.IGNORECASE,
)
#: PAR-286: a payoff that names its own target and then points at it ("target creature you control and it gains ...").
_PAYOFF_OWN_TARGET_PRONOUN_RE = re.compile(
    r"(\btarget [^.,]+?) and it (gains|gets)\b", re.IGNORECASE,
)
#: PAR-207: the leading intervening "if" of a payoff ("When you do, if you control a Dragon, ...", RULE 603.4).
_PAYOFF_IF_RE = re.compile(r"^if (?P<cond>[^,]{2,160}),\s+(?P<rest>.+)$", re.IGNORECASE | re.DOTALL)


#: "return a land you control to its owner's hand": the table reads the article phrase as a ``<type>_you_control``
#: target kind, but the sentence never says "target" -- it is the resolving player's own pick (RULE 608.2d), the same
#: ``choose_objects`` the "return another creature you control" antecedent uses.
_OWN_PICK_KIND_RE = re.compile(r"^(?P<type>[a-z]+)_you_control$")


#: "exile a creature card from your graveyard": likewise the resolving player's own pick, from their graveyard.
_OWN_GRAVEYARD_KIND_RE = re.compile(r"^graveyard_(?P<type>creature|artifact|enchantment|land|instant|sorcery|planeswalker)$")


def _untargeted_own_choice(spec: EffectSpec) -> EffectSpec:
    graveyard = _OWN_GRAVEYARD_KIND_RE.match(str(spec.params.get("target_kind") or ""))
    if spec.type == "exile" and graveyard is not None and set(spec.params) == {"target_kind"}:
        return EffectSpec("exile_own_graveyard_cards", {"count": 1, "card_type": graveyard.group("type")})
    kind = _OWN_PICK_KIND_RE.match(str(spec.params.get("target_kind") or ""))
    if spec.type == "return_to_hand" and kind is not None and set(spec.params) == {"target_kind"}:
        return EffectSpec("choose_objects", {
            "action": "return_to_hand", "what": kind.group("type"), "count": 1,
        })
    return spec


#: PAR-286 (RULE 603.12 / 608.2h): antecedents whose object a payoff may name -- what an instruction made (a token, the
#: amassed Army) or put onto the battlefield (a returned card) -- carried into the reflexive trigger
#: (`ReflexiveTriggerEffect.carry_referent`). The targeted two may announce their own target: it belongs to the whole
#: ability, the payoff's own target is announced when the reflexive trigger is put on the stack.
_CARRIED_CREATED_ANTECEDENTS: frozenset[str] = frozenset({"create_token", "amass", "return_from_graveyard"})
_TARGETED_CARRYING_ANTECEDENTS: frozenset[str] = frozenset({"return_from_graveyard", "attach"})
CARRIED_CREATED = "created"  # mirrors `game/effects/choices_actions.CARRIED_CREATED` (no game/ import here)
#: "the amassed Army's power" names the same object "that creature's power" does under the carried reading.
_AMASSED_ARMY_POSSESSIVE_RE = re.compile(r"\bthe amassed army'?s\b", re.IGNORECASE)
#: MEC-172: ... except as a target bound ("with power less than or equal to the amassed Army's power"), which is measured as
#: the reflexive trigger's targets are announced; any *other* mention of the Army in the payoff keeps the carried reading
#: (and this row then refuses the mix: two readings of one object would be ambiguous).
_AMASSED_ARMY_BOUND_RE = re.compile(r" with power less than or equal to the amassed army'?s power", re.IGNORECASE)
_AMASSED_ARMY_OTHER_USE_RE = re.compile(r"\bthe amassed army\b", re.IGNORECASE)
#: The serialized spots a payoff read as the carried object leaves behind (`dealer_kind` / `fighter_kind` /
#: `of`: "previous_target"); a payoff without one never looked at the antecedent.
_CARRIED_REFERENT_MARKERS: tuple[str, ...] = ("previous_target", "previous_subject")


#: The one shape a plain "Sacrifice a creature." parses to: the resolving player's own pick among their permanents.
_PLAIN_SACRIFICE_KEYS = frozenset({"selector", "what", "count", "exclude_source"})


def _recorded_sacrifice_instruction(action: EffectSpec) -> EffectSpec:
    """MEC-171: a plain "Sacrifice a creature." ahead of a "When you do" payoff is the resolving player's own pick
    (`choose_objects`, a real choice -- RULE 701.21a) that records the sacrificed object (RULE 608.2h) for the payoff;
    any other sacrifice shape is returned unchanged."""
    params = action.params
    if (action.type != "sacrifice" or set(params) - _PLAIN_SACRIFICE_KEYS or params.get("selector") != "controller"
            or params.get("count") != 1):
        return action
    return EffectSpec("choose_objects", {
        "action": "sacrifice", "what": params.get("what", "permanent"), "count": 1, "record_referent": True,
        **({"exclude_self": True} if params.get("exclude_source") else {}),
    })


def _recorded_sacrifice_payoff(action_text: str, action: EffectSpec, payoff_text: str) -> Optional[list[EffectSpec]]:
    """The payoff of "Sacrifice a creature. When you do, ..." parsed with its sacrificed-object references respelled onto
    the recorded `sacrificed_cost_*` amounts, or ``None`` unless every reference reads that record (a payoff naming the
    object some other way stays unclaimed)."""
    if action.type != "choose_objects" or action.params.get("action") != "sacrifice" or not action.params.get("record_referent"):
        return None
    payoff = parse_effect_body(sacrificed_referent_payoff(action_text, payoff_text), reading=ClauseReading(self_subject=True))
    if not payoff or "sacrificed_cost_" not in json.dumps([s.to_dict() for s in payoff]):
        return None
    return _fold_later_x_into_bind(payoff)


#: The count word a later sentence of the payoff repeats from the "where X is ..." that bound the first ("draw X cards").
_BOUND_X_WORD = "x"


def _fold_later_x_into_bind(payoff: list[EffectSpec]) -> Optional[list[EffectSpec]]:
    """RULE 608.2h: "~ deals X damage ..., where X is that creature's power. If the sacrificed creature was a Hamster, draw
    X cards." -- the second sentence's X is the same bound amount, so it is folded into the first sentence's `bind` (its
    ``$n``). A later sentence naming X when there is no such bind, or any other later effect, fails closed."""
    head, *rest = payoff
    if not rest:
        return payoff
    if head.type != "bind":
        return None
    folded: list[dict[str, Any]] = []
    for spec in rest:
        serialized = spec.to_dict()
        params = {key: ("$n" if value == _BOUND_X_WORD else value) for key, value in spec.params.items()}
        if json.dumps(params).count(f'"{_BOUND_X_WORD}"') or serialized["type"] not in ("draw", "gain_life", "lose_life", "damage"):
            return None
        folded.append({**serialized, "params": params})
    return [EffectSpec("bind", {**head.params, "effects": [*head.params["effects"], *folded]})]


def _action_when_you_do(m: re.Match[str], reading: ClauseReading) -> Optional[list[EffectSpec]]:
    if reading.group_subject or reading.attached_subject:
        return None  # "it" / the firing object would be a different referent than the source's own
    action_text = m.group("action").strip()
    action = parse_effect_body(action_text, reading=ClauseReading(self_subject=True))
    if action and len(action) == 1 and "target" not in action_text:
        action = [_untargeted_own_choice(action[0])]
    if not action or len(action) != 1:
        return None  # "When you do" answers the *last* instruction; a longer antecedent would fire on its first half
        # (Blood Spatter Analysis: "mill a card and put a counter ... then sacrifice it if ... When you do").
    action = [_recorded_sacrifice_instruction(action[0])]
    targeted_antecedent = bool(action[0].params.get("target_kind"))
    if targeted_antecedent and action[0].type not in _TARGETED_CARRYING_ANTECEDENTS:
        return None  # a targeted antecedent needs its own announcement; "return a land you control" is no target
    carries_created = action[0].type in _CARRIED_CREATED_ANTECEDENTS
    if not (if_you_do_antecedent_ok([s.to_dict() for s in action]) or carries_created):
        return None
    payoff_text = m.group("payoff").strip()
    condition = None
    gate = _PAYOFF_IF_RE.match(payoff_text)
    if gate is not None:
        condition = static_condition(gate.group("cond"))
        if condition is None:
            return None
        payoff_text = gate.group("rest")
    # Only the payoff's *first* sentence is read against the antecedent: a later "it gains trample" follows the
    # target that first sentence chose, which the ordinary sentence chain (`parse_effect_body`) resolves.
    first_sentence = re.split(r"\.\s+", payoff_text, maxsplit=1)[0]
    # PAR-286 (Sigil of Myrkul): "... on target creature you control and it gains deathtouch" -- here "it" is the
    # payoff's own announced target, not the antecedent's object, so only that exact join is exempt from the check.
    first_sentence = _PAYOFF_OWN_TARGET_PRONOUN_RE.sub(r"\1 and the target \2", first_sentence)
    names_antecedent = _PAYOFF_PRONOUN_RE.search(first_sentence) is not None or _AMASSED_ARMY_POSSESSIVE_RE.search(first_sentence)
    carry = None
    recorded_payoff = _recorded_sacrifice_payoff(action_text, action[0], payoff_text) if names_antecedent else None
    amassed_bound = (action[0].type == "amass" and _AMASSED_ARMY_BOUND_RE.search(first_sentence) is not None
                     and not _AMASSED_ARMY_OTHER_USE_RE.search(_AMASSED_ARMY_BOUND_RE.sub("", payoff_text)))
    if amassed_bound:
        # MEC-172 / RULE 603.3d + 608.2h: "...with power less than or equal to the amassed Army's power" is a *target bound*,
        # known as the reflexive trigger goes on the stack: `AmassEffect` records the Army (`cost_referents`, kind
        # "amassed") and the trigger carries it. The payoff reads that record, not the Army as a previous pick.
        payoff = parse_effect_body(payoff_text, reading=ClauseReading(self_subject=True))
        if not payoff or "cost_referent_amassed_power" not in json.dumps([s.to_dict() for s in payoff]):
            return None
    elif recorded_payoff is not None:
        # MEC-171 / RULE 608.2h: the instruction sacrificed a chosen permanent, so the payoff's "that creature's power" /
        # "the sacrificed creature" reads the record the sacrifice left on the source (`sacrificed_cost_*`, snapshotted onto
        # the reflexive trigger when it is created) -- Minsc & Boo, Timeless Heroes.
        payoff = recorded_payoff
    elif names_antecedent and carries_created:
        # PAR-286: the payoff's "it" is the object the antecedent made / returned, read as the previous clause's pick
        # (`GameContext.previous_targets`, seeded by `CarriedAntecedentEffect`). Only a reading that actually points
        # at that referent counts: a payoff that parses with "it" as the source would act on the wrong object.
        payoff = parse_effect_body(
            _AMASSED_ARMY_POSSESSIVE_RE.sub("that creature's", payoff_text), reading=ClauseReading(previous_subject=True),
        )
        if not payoff or not any(marker in str([s.to_dict() for s in payoff]) for marker in _CARRIED_REFERENT_MARKERS):
            return None
        carry = CARRIED_CREATED
    elif names_antecedent:
        return None
    else:
        payoff = parse_effect_body(payoff_text, reading=ClauseReading(self_subject=True))
    if not payoff:
        return None
    trigger: dict[str, Any] = {"then_trigger": [s.to_dict() for s in payoff]}
    if carry is not None:
        trigger["carry_referent"] = carry
    if condition is not None:
        trigger["then_trigger_condition"] = condition
    return [EffectSpec("seq", {
        "effects": [s.to_dict() for s in action] + [EffectSpec("reflexive_trigger", trigger).to_dict()],
        "if_you_do_from": len(action),
    })]


#: MEC-172 (RULE 120.4a + 603.12): "~ deals N damage to target <creature or planeswalker>. When it deals excess damage this way,
#: <payoff>" (Unleash the Inferno). The payoff is a reflexive trigger that exists only when the damage was excess and measures
#: "that amount of excess damage" (`cost_referent_excess_amount`, recorded by `ReflexiveTriggerEffect.record_excess`) in its own
#: target bound, so it is announced after the damage was dealt (RULE 603.3d).
_DAMAGE_EXCESS_WHEN_RE = compile_clause(
    r"(?P<action>(?:~|it) deals \d+ damage to target [^.]+?)\.\s*when (?:it|~) deals excess damage this way,\s*(?P<payoff>.+)"
)
_EXCESS_AMOUNT_SELECTOR = "cost_referent_excess_amount"


def _damage_excess_when(m: re.Match[str]) -> Optional[list[EffectSpec]]:
    action = parse_effect_body(m.group("action").strip(), reading=ClauseReading(self_subject=True))
    if not action or len(action) != 1 or action[0].type != "damage" or not action[0].params.get("target_kind"):
        return None
    payoff = parse_effect_body(m.group("payoff").strip(), reading=ClauseReading(self_subject=True))
    if not payoff or _EXCESS_AMOUNT_SELECTOR not in json.dumps([s.to_dict() for s in payoff]):
        return None  # a payoff that never reads the excess amount is not this shape
    return [EffectSpec("seq", {"effects": [
        action[0].to_dict(),
        EffectSpec("reflexive_trigger", {"then_trigger": [s.to_dict() for s in payoff], "record_excess": True}).to_dict(),
    ]})]


#: PAR-208: the sentence boundary that opens an outcome rider's "else" half ("Otherwise," / "If you don't,").
_OTHERWISE_SPLIT_RE = re.compile(r"\.\s*(?:otherwise|if you don'?t),\s*", re.IGNORECASE)


#: PAR-208 (RULE 608.2c): "<action>. **If you do**, <effect>[. Otherwise, <effect>]." with a mandatory action (no "you
#: may": Dreadfeast Demon, Booby Trap, Dark Depths, Charnel Troll). The same `seq` + ``if_you_do_from`` node
#: `_action_when_you_do` composes, but the payoff is *not* a new trigger: it is the same resolution's next
#: instruction, so its own targets are announced with the ability (RULE 601.2c) and a pronoun in it may name the
#: action's object. "Otherwise" / "If you don't" is the ``else_effects`` branch, run when the action could not be
#: performed or changed nothing. Only a single observable action counts (`if_you_do_antecedent_ok`).
_ACTION_IF_YOU_DO_RE = compile_clause(
    r"(?P<action>(?!you may\b)[^.]+?)\.\s*if you do,\s*(?P<payoff>.+)"
)


def _action_if_you_do(m: re.Match[str], reading: ClauseReading) -> Optional[list[EffectSpec]]:
    if reading.group_subject or reading.attached_subject:
        return None  # "it" would be the firing object / host, not the source the action names
    action_text = m.group("action").strip()
    if re.search(r"\b(?:may|if|unless|instead|when|whenever)\b", action_text):
        return None  # a conditional or replacement antecedent is another construct
    action = parse_effect_body(action_text, reading=ClauseReading(self_subject=True))
    targeted = bool(action) and re.search(r"\btarget\b", action_text) is not None
    if action and len(action) == 1 and not targeted:
        action = [_untargeted_own_choice(action[0])]
    if not action or len(action) != 1:
        return None  # "if you do" answers the *last* instruction; a longer antecedent is ambiguous
    if action[0].params.get("target_kind") and not (targeted and announces_creature_target(action)):
        return None
    if not if_you_do_antecedent_ok([s.to_dict() for s in action]):
        return None
    payoff_text, *rest = _OTHERWISE_SPLIT_RE.split(m.group("payoff").strip(), maxsplit=1)
    inner = ClauseReading(self_subject=True, previous_subject=targeted)
    payoff = parse_effect_body(sacrificed_referent_payoff(action_text, payoff_text), reading=inner)
    if not payoff:
        return None
    if targeted and any(s.params.get("target_kind") for s in payoff):
        return None  # two announced targets whose pronouns cannot be told apart: stay unclaimed
    params: dict[str, Any] = {
        "effects": [s.to_dict() for s in action] + [s.to_dict() for s in payoff],
        "if_you_do_from": 1,
    }
    if rest:
        other = parse_effect_body(rest[0].strip(), reading=ClauseReading(self_subject=True))
        if not other:
            return None
        params["else_effects"] = [s.to_dict() for s in other]
    return [EffectSpec("seq", params)]


#: PAR-287 (RULE 608.2c): "<action>. **If you can't**, <effect>." (Egon, God of Death: "exile two cards from your
#: graveyard. If you can't, sacrifice Egon and draw a card.") -- the same `seq` + ``if_you_do_from`` node with no
#: payoff: the else branch runs when the mandatory action could not be performed (`antecedent_impossible`) or changed
#: nothing (`IfYouDoEffect`).
_ACTION_IF_YOU_CANT_RE = compile_clause(
    r"(?P<action>(?!you may\b)[^.]+?)\.\s*if you can'?t,\s*(?P<other>.+)"
)


def _action_if_you_cant(m: re.Match[str], reading: ClauseReading) -> Optional[list[EffectSpec]]:
    if reading.group_subject or reading.attached_subject:
        return None
    action_text = m.group("action").strip()
    if re.search(r"\b(?:may|if|unless|instead|when|whenever|target)\b", action_text):
        return None
    action = parse_effect_body(action_text, reading=ClauseReading(self_subject=True))
    if not action or len(action) != 1 or action[0].params.get("target_kind"):
        return None
    action = [_untargeted_own_choice(action[0])]
    if not if_you_do_antecedent_ok([s.to_dict() for s in action]):
        return None
    other = parse_effect_body(m.group("other").strip(), reading=ClauseReading(self_subject=True))
    if not other or any(s.params.get("target_kind") for s in other):
        return None
    return [EffectSpec("seq", {
        "effects": [s.to_dict() for s in action],
        "if_you_do_from": len(action),
        "else_effects": [s.to_dict() for s in other],
    })]


#: PAR-208 (RULE 701.5a): "counter ~" -- the payoff of a "When you cast this spell, any player may ... If a player
#: does, counter ~." trigger (Brain Gorgers, Dash Hopes): the spell the ability came from. Only a SPELL_CAST head has
#: such a referent, so `gate._resolve_event_player_tree` keeps the clause unclaimed anywhere else.
_COUNTER_SELF_RE = compile_clause(r"counter ~")
CAST_EVENT = "SPELL_CAST"


def _counter_self(m: re.Match[str]) -> list[EffectSpec]:
    return [EffectSpec("counter", {"counter_source": True, EVENT_PLAYER_EVENTS_KEY: [CAST_EVENT]})]


#: PAR-208 (RULE 118.12 / 608.2c): "Any player/opponent may <cost>. If a player does, <effect>." and "... If no 1
#: does, <effect>." (Brain Gorgers, Argothian Wurm, Prowling Pangolin, Clackbridge Troll, Desecration Demon, Innocent
#: Traveler): every player in turn order is asked (`RulesEngine._request_all_players_decline_or`); the first to pay ends
#: the sweep and runs the "if a player does" payoff once for the controller. The cost is a closed vocabulary that
#: `costs.parse_activation_cost` reads and `RulesEngine._pay_player_cost` pays.
_ANY_PLAYER_COST = (
    r"(?:sacrifice (?:an?|\d+|two|three) (?:creature|land|artifact|enchantment|permanent)s?(?: of their choice)?"
    r"|discard (?:an?|\d+|two|three) cards?"
    r"|pay \d+ life"
    r"|pay half their life, rounded up)"
)
_ANY_PLAYER_MAY_RE = compile_clause(
    rf"any (?P<scope>player|opponent) may (?P<cost>{_ANY_PLAYER_COST})\.\s*"
    r"(?:if (?P<paid>a player does)|if (?P<none>no (?:1|one) does)),\s*(?P<payoff>[^.]+)"
)
_NUMBER_WORD_COST = {"two": "2", "three": "3"}
#: A ``target_kind`` that names the ability's own source ("tap ~"), not a RULE 115 target.
SOURCE_REFERENT_KIND = "source"


def _any_player_may(m: re.Match[str], reading: ClauseReading) -> Optional[list[EffectSpec]]:
    if reading.group_subject or reading.attached_subject:
        return None  # "~" would be the firing object / host, not the source
    cost = m.group("cost").replace(" of their choice", "").replace("their life", "your life")
    cost = re.sub(r"\b(two|three)\b", lambda w: _NUMBER_WORD_COST[w.group(1)], cost)
    payoff = parse_effect_body(m.group("payoff").strip(), reading=ClauseReading(self_subject=True))
    if not payoff or any(spec.params.get("target_kind") not in (None, SOURCE_REFERENT_KIND) for spec in payoff):
        return None  # the payoff runs once the sweep ends, with no target announced for it
    params: dict[str, Any] = {"cost": cost, "paid_effects" if m.group("paid") else "effects": [s.to_dict() for s in payoff]}
    if m.group("scope") == "opponent":
        params["opponents_only"] = True
    return [EffectSpec("all_players_decline_or", params)]


#: MEC-19's "counter it/that spell[or ability] unless that player/its
#: controller pays `<cost>`." — a `_BECOMES_TARGET_TRIGGER_RE`-anchored
#: triggered ability's own resolution body, the un-keyworded-Ward-shaped
#: cycle's single most common effect (~90 real cards). The captured cost is
#: normalized to its imperative form ("pays"→"pay", "discards"→"discard")
#: before being handed to `costs.parse_activation_cost` at resolve time —
#: that parser's regexes anchor on the imperative ("pay\s+", "discard\s+"),
#: so the printed "pays"/"discards" would otherwise silently fail to match
#: and the cost would resolve as free.
_COUNTER_UNLESS_PAY_RE = compile_clause(
    r"counter (?:it|that spell or ability|that spell|that ability) unless "
    r"(?:that player|its controller) (?P<verb>pays|discards) "
    r"(?P<amount>(?:\{[wubrgcx0-9/]+\})+|\d+ life|a card)"
)


#: PAR-132: "counter that spell or ability." under a becomes-the-target head (Glyph Keeper, the Glasskites): the stack
#: item that targeted is the firing BECOMES_TARGET event's ``stack_id`` (`CounterSpellEffect`). Any other head has no
#: such antecedent, so the marker `gate._event_player_antecedent_ok` checks keeps the clause unclaimed there.
_COUNTER_THAT_SPELL_OR_ABILITY_RE = compile_clause(r"counter that spell or ability")


def _counter_that_spell_or_ability(m: re.Match[str]) -> list[EffectSpec]:
    return [EffectSpec("counter", {
        "target_from_trigger_event": "stack_id", EVENT_PLAYER_EVENTS_KEY: [BECOMES_TARGET_EVENT],
    })]


#: "~ becomes the target of a spell or ability, **that spell or ability's controller** sacrifices a land of their
#: choice." (Lava Runner): the targeting object's controller is the event's ``player_id``.
_SPELL_CONTROLLER_SACRIFICES_RE = compile_clause(
    rf"that spell or ability's controller sacrifices (?P<count>a|an|\d+) (?P<nontoken>nontoken )?"
    rf"(?P<what>{'|'.join(SACRIFICE_EDICT_WHAT_WORDS)})s? of their choice"
)


def _spell_controller_sacrifices(m: re.Match[str]) -> Optional[list[EffectSpec]]:
    if m.group("nontoken"):
        return None
    what = SACRIFICE_EDICT_WHAT_WORDS[m.group("what")]
    count = 1 if m.group("count") in ("a", "an") else int(m.group("count"))
    return [EffectSpec("sacrifice", {
        "what": what, "count": count, "player": {"of": "event_player"},
        EVENT_PLAYER_EVENTS_KEY: [BECOMES_TARGET_EVENT],
    })]


def _counter_unless_pay(m: re.Match[str]) -> list[EffectSpec]:
    verb = "pay" if m.group("verb") == "pays" else "discard"
    return [EffectSpec("counter_unless_pay", {"cost": f"{verb} {m.group('amount')}"})]


#: Perplex — unlike the BECOMES_TARGET family above, this has a normal RULE
#: 115 spell target and a non-mana "unless" cost.
_COUNTER_TARGET_SPELL_UNLESS_DISCARD_HAND_RE = compile_clause(
    r"counter target spell unless its controller discards their hand"
)


def _counter_target_spell_unless_discard_hand(m: re.Match[str]) -> list[EffectSpec]:
    return [EffectSpec("counter_unless_pay", {
        "cost": "discard your hand",
        "target_kind": "spell",
    })]


#: "you get {E}{E}" (RULE 122 energy production, the reminder-text
#: parenthetical already stripped by `normalize`) — N energy counters to the
#: effect's controller, the resolve-time sibling of the "Pay {E}" cost. Uses
#: the same generic `add_player_counters` primitive `rad`/`poison` do.
_GET_ENERGY_RE = compile_clause(r"you get (?P<pips>(?:\{e\})+)")


def _get_energy(m: re.Match[str]) -> list[EffectSpec]:
    return [EffectSpec("add_player_counters", {"amount": m.group("pips").count("{e}"), "kind": "energy"})]


#: "you get that many {E}." (Empyreal Voyager, Aurora Shifter, Peema Trailblazer) — the combat damage just dealt.
_GET_THAT_MANY_ENERGY_RE = compile_clause(r"you get that many \{e\}")


def _get_that_many_energy(m: re.Match[str]) -> list[EffectSpec]:
    return [EffectSpec("add_player_counters", {"kind": "energy", "amount_from_trigger_event": "amount"})]


def _transform(m: re.Match[str]) -> list[EffectSpec]:
    return [EffectSpec("transform", {})]


#: RULE 701.27a / 701.28a: "Turn target permanent you control to its other face." (Optimus Prime, Inspiring Leader) is a
#: transform of the one object chosen; `TransformEffect` leaves a permanent with no back face alone (RULE 701.27d).
_TRANSFORM_TARGET_RE = compile_clause(rf"(?:transform|convert|turn) {TARGET}(?: to its other face)?")
#: The target kinds this row addresses: a permanent the controller owns the transformation of.
_TRANSFORM_TARGET_KINDS = ("permanent_you_control", "creature_you_control", "permanent", "creature")


def _transform_target(m: re.Match[str]) -> Optional[list[EffectSpec]]:
    kind = resolve_target_kind(m.group("target"))
    if kind not in _TRANSFORM_TARGET_KINDS:
        return None
    if m.group(0).startswith("turn ") and "to its other face" not in m.group(0):
        return None  # "turn" alone is not a transform verb
    return [EffectSpec("transform", {"target_kind": kind})]


#: RULE 610.3: modern "exile <target> until ~ leaves" is one instruction.
#: The engine returns the exiled incarnation immediately after departure;
#: old two-ability wording retains an ordinary separate return trigger.
_EXILE_UNTIL_LEAVES_RE = compile_clause(
    r"(?P<head>exile (?:target .+?|up to .+?|another target .+?|other target .+?|that creature|it)) "
    r"until ~ leaves the battlefield"
)


def _exile_until_leaves(m: re.Match[str], reading: ClauseReading) -> Optional[list[EffectSpec]]:
    # RULE 610.3: duration is independent of the target's type, qualities,
    # mana-value bound and controller. Let the existing exile grammar read
    # those axes rather than duplicating its target vocabulary here.
    effects = parse_effect_body(m.group("head"), reading=reading)
    if effects is None or len(effects) != 1 or effects[0].type != "exile":
        return None
    effect = effects[0]
    if effect.params.get("target_kind") is None:
        return None
    return [EffectSpec("exile", {**effect.params, "until_source_leaves": True}, condition=effect.condition)]


#: "return it/~ to the battlefield transformed under its owner's control"
#: (RULE 400.7 + RULE 712.11a, Bruce Banner-shaped) — the graveyard-sourced
#: sibling of `_EXILE_RETURN_TRANSFORMED_RE` above: a dies trigger's own
#: "return it..." (no "exile ~, then" prefix — dying already put it in the
#: graveyard, so this clause returns straight from there) rather than an
#: exile-and-blink. Always self/untargeted, same as that sibling.
_RETURN_FROM_GRAVEYARD_TRANSFORMED_RE = compile_clause(
    rf"return (?:{re.escape(SELF)}|it) to the battlefield transformed under "
    r"(?:your control|(?:its|his|her) owner'?s control)"
)


def _return_from_graveyard_transformed(m: re.Match[str]) -> list[EffectSpec]:
    return [EffectSpec("return_from_graveyard_transformed", {})]


# "Return this card from your graveyard to the battlefield[, tapped]."/"…to
# your hand." — an activated/triggered ability's own untargeted self-
# reanimation (Dread Wanderer/Bloodsoaked Champion/Drownyard Temple, PAR-10's
# discovery: 69+ cache cards) or self-recursion (Abzan Devotee/Aurora
# Eidolon/Chandra's Phoenix, PAR-16: 70+ more). Unlike
# `_RETURN_FROM_GRAVEYARD_TRANSFORMED_RE` above, real printed text says
# "this card" here, not "it"/"~" — there's no antecedent pronoun to fold
# onto, since this is the clause's own opening subject rather than a
# dies-trigger's continuation of "When ~ dies, …". One regex, two
# destinations (a named ``hand`` group rather than two near-duplicate
# regex/handler pairs) since only the tail differs.
#: PAR-143: the card's own name folds to ``~`` ("return ~ from your graveyard …", Narfi, Llanowar
#: Greenwidow), and a battlefield entry may also be "tapped and attacking" (Interceptor).
_RETURN_SELF_FROM_GRAVEYARD_RE = compile_clause(
    r"return (?:this card|~) from your graveyard to "
    r"(?:the battlefield(?P<tapped> tapped)?(?P<atk> and attacking)?"
    # "…with 2 +1/+1 counters on it" (Retrofitted Transmogrant, Phoenix Chick) — the enters-with rider
    # the targeted row already reads, same counter vocabulary.
    rf"(?: with (?P<ewc_n>a|an|\d+) (?P<ewc_kind>-1/-1|\+1/\+1|finality|{'|'.join(KEYWORD_COUNTER_KINDS)}) counters? on it)?"
    # "…attached to that creature" (Dragon Breath cycle, Smoke Shroud, PAR-193): the host is the
    # creature whose entering fired the trigger.
    r"(?P<attached> attached to that creature)?"
    # PAR-295: "...attached to target creature [you control] [with power N or less]" (Eagle's Rescue, Gryff's Boon): a
    # RULE 115 target chosen on activation, `ReturnSelfFromGraveyardToBattlefieldEffect.host_target`.
    r"(?P<host> attached to target creature(?P<host_you> you control)?(?: with power (?P<host_pw>\d+) or less)?)?"
    r"|(?P<hand>your hand))"
)


def _return_self_from_graveyard(m: re.Match[str]) -> Optional[list[EffectSpec]]:
    if m.group("hand"):
        return [EffectSpec("return_self_from_graveyard_to_hand", {})]
    if m.group("atk") and not m.group("tapped"):
        return None
    params: dict = {"tapped": bool(m.group("tapped"))}
    if m.group("attached"):
        if m.group("tapped") or m.group("atk") or m.group("ewc_kind"):
            return None
        params["attach_to_trigger_subject"] = True
    if m.group("host"):
        if m.group("tapped") or m.group("atk") or m.group("ewc_kind"):
            return None
        params["host_target"] = {"kind": "creature_you_control" if m.group("host_you") else "creature"}
        if m.group("host_pw") is not None:
            params["host_target"]["creature_filter"] = {"max_power": int(m.group("host_pw"))}  # RULE 208.1
    if m.group("atk"):
        params["attacking"] = True
    if m.group("ewc_kind"):
        params["extra_counters"] = {"kind": m.group("ewc_kind"), "count": count_of(m.group("ewc_n"))}
    return [EffectSpec("return_self_from_graveyard", params)]


#: "When ~ dies, return it to the battlefield [tapped] under its owner's/
#: your control[ with a +1/+1 counter on it]." (RULE 400.7 self-recursion,
#: the "it"-pronoun continuation of a dies trigger — the Feign Death /
#: Demonic Gifts / Ashcloud Phoenix-adjacent cycle). `_SELF_SUBJECT`'s bare
#: "it" the same ungated way `_tap_self` reads it — this row only ever
#: fires when the clause literally opens "return it/~/this creature …".
_RETURN_SELF_TO_BATTLEFIELD_RE = compile_clause(
    rf"return (?:{SELF_SUBJECT}|this card) to the battlefield(?P<tapped> tapped)? under "
    r"(?P<whose>its owner'?s|your) control"
    # "…with 2 +1/+1 counters on it" (Infernal Vessel, PAR-142) — an amount and the same counter
    # vocabulary the targeted graveyard row reads (a +N/+N with N > 1 is no counter kind: it is N of +1/+1).
    rf"(?: with (?P<cn_n>a|an|\d+) (?P<cn_kind>-1/-1|\+1/\+1|{'|'.join(KEYWORD_COUNTER_KINDS)}) counters? on it)?"
)


#: "If it was a creature, return it to the battlefield under its owner's control. It's an
#: enchantment." (Enduring Courage / Curiosity / Innocence / Tenacity / Friendship; Enduring
#: Vitality is the hand-authored original) — `DiesReturnAsEnchantmentEffect`.
_DIES_RETURN_AS_ENCHANTMENT_RE = compile_clause(
    rf"(?:if it was a creature, )?return (?:{SELF_SUBJECT}) to the battlefield under its owner'?s "
    r"control\. it'?s an enchantment\.?"
)


def _return_self_to_battlefield(m: re.Match[str]) -> Optional[list[EffectSpec]]:
    params: dict = {"tapped": bool(m.group("tapped"))}
    if m.group("whose").lower() == "your":
        params["under_your_control"] = True
    if m.groupdict().get("cn_kind"):
        params["extra_counters"] = {"kind": m.group("cn_kind"), "count": count_of(m.group("cn_n"))}
    return [EffectSpec("return_self_to_battlefield", params)]


#: PAR-124/PAR-125: "When target creature dies this turn, return **that
#: card** to the battlefield under its owner's control." (Graceful
#: Reprieve) — `CreateTurnTriggerEffect.target_kind` keeps the ability
#: bound to its own source (the spell, PAR-125's own fix), so "that card"
#: is read live off the firing DIES event instead
#: (`ReturnSelfToBattlefieldEffect.target_kind="trigger_subject"`, the
#: same live-event-reference idiom `TapEffect`'s own group-subject
#: pronoun already uses) rather than via `self.source` identity. Kept as
#: its own, `self_subject_only`-gated row rather than folded into
#: `_RETURN_SELF_TO_BATTLEFIELD_RE`: "that card" already means something
#: *else* (PAR-18/30's own previous-clause pronoun) everywhere this
#: dispatch isn't the target-bound-as-source shape, so it must only be
#: offered when the caller has actually rewritten "target creature
#: `<verb>`" into this self-subject form.
_RETURN_TARGET_TO_BATTLEFIELD_SELF_RE = compile_clause(
    r"return that card to the battlefield(?P<tapped> tapped)? under "
    r"(?P<whose>its owner'?s|your) control"
)


def _return_target_to_battlefield_self(m: re.Match[str]) -> list[EffectSpec]:
    params: dict = {"tapped": bool(m.group("tapped")), "target_kind": "trigger_subject"}
    if m.group("whose").lower() == "your":
        params["under_your_control"] = True
    return [EffectSpec("return_self_to_battlefield", params)]


def _become_prepared(m: re.Match[str]) -> list[EffectSpec]:
    return [EffectSpec("become_prepared", {})]


#: PAR-252 / RULE 723.3a-b: the target and group forms of "becomes prepared" and every form of "becomes unprepared".
#: ``target`` is a creature phrase `resolve_target_kind` classifies ("target creature", "target creature you
#: control"); "that attacked this turn" (Hexhaven Dueling Arena) rides the `attacked_this_turn` object filter. The
#: group form is "each creature you control" only -- the one mass phrase printed against this verb.
_PREPARED_TARGET = (
    r"target creature(?: you control| an opponent controls| you don't control)?"
    r"(?: that attacked this turn)?"
)
_PREPARED_VERB = r"becomes (?P<verb>prepared|unprepared)"
_BECOME_PREPARED_TARGET_RE = compile_clause(rf"(?P<target>{_PREPARED_TARGET}) {_PREPARED_VERB}")
_BECOME_PREPARED_GROUP_RE = compile_clause(rf"each creature you control {_PREPARED_VERB}")
_BECOME_UNPREPARED_SELF_RE = compile_clause(
    rf"(?:{re.escape(SELF)}|this permanent|this creature) becomes unprepared"
)
_BECOME_UNPREPARED_PREVIOUS_RE = compile_clause(r"(?:it|that creature) becomes unprepared")


def _prepared_effect_type(m: re.Match[str]) -> str:
    return "become_unprepared" if m.group("verb").lower() == "unprepared" else "become_prepared"


def _become_prepared_target(m: re.Match[str]) -> Optional[list[EffectSpec]]:
    phrase = m.group("target")
    attacked = phrase.endswith(" that attacked this turn")
    head = phrase.removesuffix(" that attacked this turn")
    kind = resolve_target_kind(head)
    if not target_kind_allowed(kind, ("creature", "creature_you_control", "creature_you_dont_control")):
        return None
    params: dict = {"target_kind": kind}
    if attacked:
        params["creature_filter"] = {"attacked_this_turn": True}
    return [EffectSpec(_prepared_effect_type(m), params)]


def _become_prepared_group(m: re.Match[str]) -> list[EffectSpec]:
    return [EffectSpec(_prepared_effect_type(m), {"selector": battlefield_group(OF_YOU)})]


def _become_unprepared_self(m: re.Match[str]) -> list[EffectSpec]:
    return [EffectSpec("become_unprepared", {})]


def _become_unprepared_previous(m: re.Match[str]) -> list[EffectSpec]:
    return [EffectSpec("become_unprepared", {"previous_subject": True})]


#: "if your library has no cards in it, you win the game" (Jace, Wielder of
#: Mysteries' "-8: Draw seven cards. Then if your library has no cards in
#: it, you win the game." tail, RULE 104.2) — a plain conditional one-shot,
#: not the standing replacement `catalogue.replacements`' sibling clause
#: covers (that one gates a *draw*, this one gates an already-resolved
#: loyalty ability's own follow-up sentence).
def _win_if_empty_library(m: re.Match[str]) -> list[EffectSpec]:
    return [EffectSpec("win_game", {"if_empty_library": True})]


_ONCE_PER_TURN_RE = compile_clause(r"activate (?:this ability )?(?:only once|no more than (?P<twice>twice)) each turn")


def _once_per_turn(m: re.Match[str]) -> list[EffectSpec]:
    return [EffectSpec(ONCE_PER_TURN_MARKER, {"count": 2} if m.group("twice") else {})]


_TRIGGER_ONCE_PER_TURN_RE = compile_clause(r"this ability triggers only once each turn")


def _trigger_once_per_turn(m: re.Match[str]) -> list[EffectSpec]:
    return [EffectSpec(TRIGGER_ONCE_PER_TURN_MARKER, {})]


_ACTION_ONCE_PER_TURN_RE = compile_clause(r"do this only once each turn")


def _action_once_per_turn(m: re.Match[str]) -> list[EffectSpec]:
    return [EffectSpec(ACTION_ONCE_PER_TURN_MARKER, {})]


_SORCERY_SPEED_RE = compile_clause(
    r"activate (?:this ability )?only "
    r"(?:as a sorcery|any time you could cast a sorcery)"
)


def _sorcery_speed(m: re.Match[str]) -> list[EffectSpec]:
    return [EffectSpec(SORCERY_SPEED_MARKER, {})]


_X_SPEND_COLOR_RE = compile_clause(r"spend only (?P<color>white|blue|black|red|green) mana on x")


#: MEC-131 / RULE 107.3: "X can't be greater than the number of snow lands you control." (Winter's Chill) — a bound on the
#: announced X, kept as a structured count selector (`count_phrase`), never as text the engine would interpret.
_X_CAP_RE = compile_clause(r"x can't be greater than the number of (?P<what>[a-z' ]+)")


def _x_cap(m: re.Match[str]) -> Optional[list[EffectSpec]]:
    selector = parse_count_phrase(m.group("what"))
    if selector is None or selector.get("zone") != "battlefield":
        return None
    return [EffectSpec(X_CAP_MARKER, {"selector": selector})]


def _x_spend_color(m: re.Match[str]) -> list[EffectSpec]:
    return [EffectSpec(X_SPEND_COLOR_MARKER, {"color": COLOR_WORDS[m.group("color").lower()]})]


_ONLY_DURING_YOUR_TURN_RE = compile_clause(r"activate (?:this ability )?only during your turn")


def _only_during_your_turn(m: re.Match[str]) -> list[EffectSpec]:
    return [EffectSpec(ONLY_DURING_YOUR_TURN_MARKER, {})]


#: PAR-163 (Snowslope Hunter): the two restrictions in one sentence -- "Activate only during your turn and only once
#: each turn." -- are exactly the two markers above, each folded into its own `ActivationCost` flag by the binder.
_ONLY_DURING_YOUR_TURN_ONCE_RE = compile_clause(r"activate (?:this ability )?only during your turn and only once each turn")


def _only_during_your_turn_once(m: re.Match[str]) -> list[EffectSpec]:
    return [EffectSpec(ONLY_DURING_YOUR_TURN_MARKER, {}), EffectSpec(ONCE_PER_TURN_MARKER, {})]


_ONLY_BEFORE_ATTACKERS_RE = compile_clause(r"activate (?:this ability )?only during your turn, before attackers are declared")


def _only_before_attackers(m: re.Match[str]) -> list[EffectSpec]:
    return [EffectSpec(ONLY_DURING_YOUR_TURN_MARKER, {}), EffectSpec(ONLY_BEFORE_ATTACKERS_MARKER, {})]


_ACTIVATION_CONDITION_RES: list[tuple[re.Pattern[str], Callable[[re.Match[str]], dict]]] = [
    # PAR-98: the legendary-matters activation gate shared by Rivendell and
    # Haunt of the Dead Marshes.  It is a live board count, not a spell-cast
    # history condition.
    (re.compile(r"you control a legendary creature", re.I),
     lambda m: {"kind": "control_count", "selector": "legendary_creatures_you_control", "min": 1}),
    # PAR-64 / Raid: player-scoped declaration history, deliberately unlike
    # Boast's source_attacked_this_turn condition.
    (re.compile(r"you attacked this turn", re.I),
     lambda m: {"kind": "you_attacked_this_turn"}),
    (re.compile(r"you have (?P<n>\d+) or more cards in hand", re.I),
     lambda m: {"kind": "cards_in_hand_at_least", "amount": int(m.group("n"))}),
    (re.compile(r"you have (?P<n>\d+) or fewer cards in hand", re.I),
     lambda m: {"kind": "cards_in_hand_at_most", "amount": int(m.group("n"))}),
    (re.compile(r"there are (?P<n>\d+) or more cards in your graveyard", re.I),
     lambda m: {"kind": "control_count", "selector": "cards_in_your_graveyard",
                "min": int(m.group("n"))}),
    (re.compile(r"an opponent has (?P<n>\d+) or more cards in (?:their|his or her) graveyard", re.I),
     lambda m: {"kind": "opponent_count", "selector": "cards_in_your_graveyard",
                "min": int(m.group("n"))}),
    (re.compile(r"you'?ve cast an instant or sorcery spell this turn", re.I),
     lambda m: {"kind": "cast_instant_or_sorcery_this_turn"}),
    # PAR-98 (Seeker of Insight, Tapestry of the Ages): the same shared
    # `static_conditions` predicate the "beginning of combat … if you've cast a
    # noncreature spell this turn" triggers (Franklin Richards) already read.
    (re.compile(r"you'?ve cast a noncreature spell this turn", re.I),
     lambda m: {"kind": "cast_noncreature_spell_this_turn"}),
    # PAR-120: "creatures you control have total power N or greater/less"
    # (Atarka Beastbreaker/Crater Elemental/Glade Watcher-shaped Formidable
    # activation gates) — the same `total_power_creatures_you_control`
    # `count_selector` reading, and the same `control_count` condition kind,
    # `static_handlers._STATIC_CONDITION_RES` already carries for this
    # phrase's other three surfaces (leading "if", trigger "while", RULE
    # 613.6 "as long as"); this table's own entries above already duplicate
    # a few of that one's rows by hand rather than falling back to it, so
    # this row does the same rather than reopening that separate question.
    (re.compile(r"creatures you control have total power (?P<n>\d+) or (?P<cmp>greater|less)", re.I),
     lambda m: {
         "kind": "control_count", "selector": "total_power_creatures_you_control",
         ("min" if m.group("cmp") == "greater" else "max"): int(m.group("n")),
     }),
    # PAR-120: "you control a desert or there is a desert card in your
    # graveyard" (Wall of Forgotten Pharaohs) — the same `any`-combined
    # compound `static_handlers.static_condition`'s own generic "`<A>` or
    # `<B>`" fallback already builds for the other three surfaces this
    # phrase reaches; this table doesn't share that fallback (see the
    # module-level note on `_ACTIVATION_CONDITION_RES` duplicating
    # `_STATIC_CONDITION_RES` by hand), so it gets its own matching row.
    (re.compile(r"you control a desert or there is a desert card in your graveyard", re.I),
     lambda m: {"kind": "any", "conditions": [
         {"kind": "control_count",
          "selector": {"zone": "battlefield", "of": "you", "filter": {"subtype": "desert"}}, "min": 1},
         {"kind": "subtype_in_graveyard", "types": ["desert"]},
     ]}),
]


def activation_condition_dict(text: str) -> Optional[dict[str, Any]]:
    stripped = text.strip().rstrip(".").strip()
    if stripped.startswith("defending player "):
        # PAR-313: the activator is not the attacker, so any player attacked this combat may stand for "defending player".
        return defending_player_condition(stripped, combat_wide=True)
    for pattern, build in _ACTIVATION_CONDITION_RES:
        match = pattern.fullmatch(stripped)
        if match is not None:
            return build(match)
    # PAR-120: every row above is a hand-copied duplicate of a phrase
    # `static_handlers._STATIC_CONDITION_RES`/`static_condition()` already
    # recognizes for this same condition's other three surfaces (leading
    # "if", trigger "while", "as long as") — this table's own module note
    # has said so at each of this session's four additions to it (commander,
    # total power twice, the desert compound) without ever taking the actual
    # architectural step. Tried only once every row above has declined, so
    # an existing row's own kind spelling (`control_legendary_subtype` vs.
    # `control_count`/`legendary_creatures_you_control`, the dedicated
    # `cast_noncreature_spell_this_turn` flag vs. the newer generic
    # `event_this_turn` reading) is preserved exactly for any phrase this
    # table already recognized — zero behaviour change for an already-
    # shipped card — and only a phrase genuinely new to *both* tables reaches
    # the shared vocabulary for the first time.

    return static_condition(stripped) or activation_attached_condition(stripped)


_SORCERY_SPEED_AND_CONDITION_RE = compile_clause(
    r"activate (?:this ability )?only as a sorcery and only if (?P<cond>.+)"
)


def _sorcery_speed_and_condition(m: re.Match[str]) -> Optional[list[EffectSpec]]:
    condition = activation_condition_dict(m.group("cond"))
    if condition is None:
        return None
    return [
        EffectSpec(SORCERY_SPEED_MARKER, {}),
        EffectSpec(ACTIVATION_CONDITION_MARKER, {"condition": condition}),
    ]


_ACTIVATE_ONLY_IF_RE = compile_clause(r"activate (?:this ability )?only if (?P<cond>.+)")
_ACTIVATE_DURING_YOUR_TURN_AND_IF_RE = compile_clause(
    r"activate (?:this ability )?only during your turn and only if (?P<cond>.+)"
)


def _activate_during_your_turn_and_if(m: re.Match[str]) -> Optional[list[EffectSpec]]:
    condition = activation_condition_dict(m.group("cond"))
    if condition is None:
        return None
    return [EffectSpec(ACTIVATION_CONDITION_MARKER, {"condition": {
        "kind": "all", "conditions": [{"kind": "your_turn"}, condition],
    }})]


def _activate_only_if(m: re.Match[str]) -> Optional[list[EffectSpec]]:
    condition = activation_condition_dict(m.group("cond"))
    if condition is None:
        return None
    return [EffectSpec(ACTIVATION_CONDITION_MARKER, {"condition": condition})]


#: PAR-176 (RULE 602.5): "Activate only <restriction>[ and only <restriction>]..." -- one grammar for the whole
#: printed restriction sentence instead of a row per pairing.  Each atom is either a timing window (RULE 602.5d, 500.1),
#: a per-turn / per-game cap (RULE 602.5b), or an "if <condition>" gate over the shared `static_conditions` vocabulary.
#: Every atom must be enforceable by `can_activate`; one unknown atom refuses the whole sentence (fail closed).
_ACTIVATE_ONLY_ANY_RE = compile_clause(r"activate (?:this ability )?only (?P<rest>.+)")
_RESTRICTION_SPLIT_RE = re.compile(r"(?:,\s*(?:and\s+)?|\s+and\s+)only\s+")

#: Oracle step words -> the engine's `current_step` names (RULE 500.1, `phases.default_turn_sequence`).
_RESTRICTION_STEP_WORDS: dict[str, str] = {
    "upkeep": "upkeep",
    "draw": "draw",
    "beginning of combat": "begin_combat",
    "declare attackers": "declare_attackers",
    "declare blockers": "declare_blockers",
    "combat damage": "combat_damage",
    "end of combat": "end_combat",
    "end": "end",
}
_RESTRICTION_STEP_ALT = "|".join(sorted((re.escape(w) for w in _RESTRICTION_STEP_WORDS), key=len, reverse=True))

_RESTRICTION_ATOM_RES: list[tuple[re.Pattern[str], Callable[[re.Match[str]], tuple[list[EffectSpec], list[dict]]]]] = [
    # RULE 602.5d: sorcery timing; "as an instant" is the default timing, so it restricts nothing.
    (re.compile(r"as a sorcery|any time you could cast a sorcery", re.I),
     lambda m: ([EffectSpec(SORCERY_SPEED_MARKER, {})], [])),
    (re.compile(r"as an instant|any time you could cast an instant", re.I), lambda m: ([], [])),
    # RULE 602.5b: the per-turn / per-game caps ("once each turn" must be tried before "once").
    (re.compile(r"once each turn", re.I), lambda m: ([EffectSpec(ONCE_PER_TURN_MARKER, {})], [])),
    (re.compile(r"once", re.I), lambda m: ([EffectSpec(ACTIVATE_ONLY_ONCE_MARKER, {})], [])),
    (re.compile(r"during your turn", re.I), lambda m: ([EffectSpec(ONLY_DURING_YOUR_TURN_MARKER, {})], [])),
    (re.compile(r"during your upkeep", re.I), lambda m: ([], [{"kind": "your_upkeep"}])),
    (re.compile(r"during (?:any|each) upkeep(?: step)?", re.I), lambda m: ([], [{"kind": "during_step", "step": "upkeep"}])),
    # "their" = the activating player (RULE 602.2: only reachable on an "any player may activate" ability; the
    # `your_turn` condition is judged against the activator).
    (re.compile(rf"during their (?P<step>{_RESTRICTION_STEP_ALT}) step", re.I),
     lambda m: ([], [{"kind": "your_turn"},
                     {"kind": "during_step", "step": _RESTRICTION_STEP_WORDS[m.group("step").lower()]}])),
    (re.compile(rf"during their turn before the (?P<step>{_RESTRICTION_STEP_ALT}) step", re.I),
     lambda m: ([], [{"kind": "your_turn"},
                     {"kind": "before_step", "step": _RESTRICTION_STEP_WORDS[m.group("step").lower()]}])),
    (re.compile(r"during combat", re.I), lambda m: ([], [{"kind": "during_phase", "phase": "combat"}])),
    (re.compile(rf"during the (?P<step>{_RESTRICTION_STEP_ALT}) step", re.I),
     lambda m: ([], [{"kind": "during_step", "step": _RESTRICTION_STEP_WORDS[m.group("step").lower()]}])),
    (re.compile(rf"before the (?P<step>{_RESTRICTION_STEP_ALT}) step", re.I),
     lambda m: ([], [{"kind": "before_step", "step": _RESTRICTION_STEP_WORDS[m.group("step").lower()]}])),
    (re.compile(r"before attackers are declared", re.I), lambda m: ([], [{"kind": "before_step", "step": "declare_attackers"}])),
]


def _activate_only_compound(m: re.Match[str]) -> Optional[list[EffectSpec]]:
    specs: list[EffectSpec] = []
    conditions: list[dict] = []
    for atom in _RESTRICTION_SPLIT_RE.split(m.group("rest").strip().rstrip(".")):
        atom = atom.strip()
        gate = re.fullmatch(r"if (?P<cond>.+)", atom, re.I)
        if gate is not None:
            condition = activation_condition_dict(gate.group("cond"))
            if condition is None:
                return None
            conditions.append(condition)
            continue
        for pattern, build in _RESTRICTION_ATOM_RES:
            hit = pattern.fullmatch(atom)
            if hit is not None:
                atom_specs, atom_conditions = build(hit)
                specs.extend(atom_specs)
                conditions.extend(atom_conditions)
                break
        else:
            return None
    if conditions:
        merged = conditions[0] if len(conditions) == 1 else {"kind": "all", "conditions": conditions}
        specs.append(EffectSpec(ACTIVATION_CONDITION_MARKER, {"condition": merged}))
    # "Activate only as an instant" restricts nothing (RULE 602.5d's default); an empty conjunction records that
    # the sentence was understood without inventing a marker the binder would have to learn.
    return specs or [EffectSpec(ACTIVATION_CONDITION_MARKER, {"condition": {"kind": "all", "conditions": []}})]


#: PAR-299 (Detection Tower): "Until end of turn, your opponents and creatures your opponents control with hexproof can be
#: the targets of spells and abilities you control as though they didn't have hexproof." -- the turn-scoped sibling of
#: the standing static (RULE 702.11b, 609.4); the set of affected objects is re-read live, never fixed at resolution.
_HEXPROOF_IGNORED_UNTIL_EOT_RE = compile_clause(rf"until end of turn, {HEXPROOF_IGNORED_BODY}")


ROWS: list[EffectHandler] = [
    EffectHandler("hexproof_ignored_until_eot", _HEXPROOF_IGNORED_UNTIL_EOT_RE,
                  lambda m: [EffectSpec("grant_hexproof_ignored_until_eot", hexproof_ignored_params(m))]),
    # "Choose target creature you control and target creature you don't
    # control." — the target announcement those pair clauses read back.
    EffectHandler("choose_targets", _CHOOSE_TARGETS_RE, _choose_targets),
    # "Choose two target creatures controlled by different players." (PAR-1)
    # — the quantified-group announcement `_return_previous_group` (below)
    # reads back via "those creatures".
    EffectHandler("choose_targets_group", _CHOOSE_TARGETS_GROUP_RE, _choose_targets_group),
    EffectHandler("choose_target_single", _CHOOSE_TARGET_SINGLE_RE, _choose_target_single),
    # RULE 701.10 "exchange control of `<X>` and `<Y>`" (PAR-29) — three
    # printed shapes, longest/most-specific first (the file's usual
    # convention): two fully-named independent targets, then "N target
    # `<kind>`[ controlled by different players]", then this permanent plus
    # one target.
    EffectHandler(
        "exchange_control_spawnbroker",
        _EXCHANGE_CONTROL_SPAWNBROKER_RE,
        _exchange_control_spawnbroker,
    ),
    EffectHandler(
        "exchange_control_two_explicit",
        compile_clause(rf"exchange control of {TARGET} and {TARGET_B}{_EXCHANGE_XTARGET_TAIL}"),
        _exchange_control_two_explicit,
    ),
    EffectHandler(
        "exchange_control_multi",
        compile_clause(
            rf"exchange control of {MULTI_TARGET_QUANTIFIER}(?:other )?"
            rf"(?P<target>{MULTI_TARGET_ALT}){MULTI_TARGET_DISTINCT_CONTROLLERS}"
            rf"{_EXCHANGE_XTARGET_TAIL}"
        ),
        _exchange_control_multi,
    ),
    EffectHandler(
        "exchange_control_self",
        compile_clause(rf"exchange control of ~ and {TARGET}"),
        _exchange_control_self,
    ),
    # RULE 701.10's life-total half.
    EffectHandler(
        "exchange_life_totals_self",
        compile_clause(r"exchange life totals with (?P<who>target opponent|target player)"),
        _exchange_life_totals_self,
    ),
    EffectHandler(
        "exchange_life_totals_two_target",
        compile_clause(r"(?:have )?2 target players exchange life totals"),
        _exchange_life_totals_two_target,
    ),
    # The one-sided fight (RULE 701.14's shape minus the damage back):
    # "target creature you control deals damage equal to its power to target
    # creature you don't control" and its six implicit-dealer/selector
    # siblings — same subject vocabulary as the fight family above, half the
    # damage (see `_POWER_DAMAGE_ROW_SPECS`'s own note on why only the
    # registration, not the grammar/builders, is factored here too).
    *(
        EffectHandler(name, regex, build, **flags)
        for name, regex, build, flags in _POWER_DAMAGE_ROW_SPECS
    ),
    # "you may pay {E}{E}. If you do, <effect>." (Aether Chaser) — tried
    # before the bare mana/effect handlers since it wraps a whole clause.
    EffectHandler(
        "pay_energy_then",
        _PAY_ENERGY_THEN_RE,
        _pay_energy_then,
        reading_aware=True,
    ),
    # MEC-18: "you may <sacrifice/discard/pay-mana/pay-life>. when/if you
    # do, <effect>." — the general RULE 603.5 optional-antecedent family.
    # Tried after `pay_energy_then`/`pay_cost_then_draw` (both narrower,
    # both correct) so first-match-wins never lets this one preempt them.
    EffectHandler(
        "pay_cost_then_general",
        _PAY_COST_THEN_GENERAL_RE,
        _pay_cost_then_general,
        reading_aware=True,
    ),
    # MEC-103: "sacrifice up to N / any number of <type>. When you sacrifice
    # one or more this way, <payoff with "that many">."
    EffectHandler(
        "sacrifice_chosen_then",
        _SACRIFICE_CHOSEN_THEN_RE,
        _sacrifice_chosen_then,
    ),
    # PAR-286: "tap / sacrifice / discard / exile any number of <pool>. When you do, <payoff reading that many>."
    EffectHandler(
        "any_number_when_you_do",
        _ANY_NUMBER_WHEN_YOU_DO_RE,
        _any_number_when_you_do,
        reading_aware=True,
    ),
    # MEC-104: Hordewing Skaab's "draw cards equal to the number of opponents dealt damage this
    # way. If you do, discard that many cards."
    EffectHandler(
        "draw_opponents_damaged_discard",
        _DRAW_OPPONENTS_DAMAGED_DISCARD_RE,
        _draw_opponents_damaged_discard,
    ),
    # PAR-29 (Blight batch): the "If you don't, <effect>." else-branch
    # sibling — same clause shape, opposite antecedent, into
    # `pay_cost_then`'s `else_effects`.
    EffectHandler(
        "pay_cost_then_or_else",
        _PAY_COST_THEN_OR_ELSE_RE,
        _pay_cost_then_or_else,
    ),
    # MEC-172: "~ deals N damage to target <permanent>. When it deals excess damage this way, <payoff>" (Unleash the Inferno).
    EffectHandler(
        "damage_excess_when",
        _DAMAGE_EXCESS_WHEN_RE,
        _damage_excess_when,
    ),
    # MEC-172: "sacrifice ~ unless you discard a card. When you discard a card this way, <payoff>" (Argentum Masticore).
    EffectHandler(
        "sacrifice_self_unless_then",
        _SACRIFICE_SELF_UNLESS_THEN_RE,
        _sacrifice_self_unless_then,
    ),
    # PAR-79 seventh increment: "return another/<N> other <type>[s] you
    # control to its/their owner's/owners' hand" / "tap another/<N> other
    # untapped <type>[s] you control" as ordinary resolve-time effect
    # bodies — feeds `may_effect_then` right below automatically.
    EffectHandler(
        "return_another_you_control",
        _RETURN_ANOTHER_YOU_CONTROL_RE,
        _return_another_you_control,
    ),
    EffectHandler(
        "tap_another_untapped_you_control",
        _TAP_ANOTHER_UNTAPPED_YOU_CONTROL_RE,
        _tap_another_untapped_you_control,
    ),
    # PAR-124: "you may attach it to target creature you control. if you
    # do, <effect>." — tried before the generic `may_effect_then` row
    # below, whose own builder explicitly rejects a targeted antecedent.
    EffectHandler(
        "may_attach_if_you_do",
        _MAY_ATTACH_IF_YOU_DO_RE,
        _may_attach_if_you_do,
    ),
    EffectHandler("may_exile_target_if_you_do", _MAY_EXILE_TARGET_IF_YOU_DO_RE, _may_exile_target_if_you_do),
    # MEC-99: "you may choose to have it deal damage equal to its power to
    # <target>. if you do, it assigns no combat damage this turn." (Gaze of
    # Pain) — tried before the generic `may_effect_then` row below for the
    # same reason `may_attach_if_you_do` is: only reachable under a RULE
    # 603.1 group-subject trigger, which that generic row's own recursive
    # `self_subject=True` parse can never unlock.
    EffectHandler(
        "may_have_it_deal_damage_equal_to_power",
        _MAY_HAVE_IT_DEAL_DAMAGE_EQUAL_TO_POWER_RE,
        _may_have_it_deal_damage_equal_to_power,
        requires=ClauseReading(group_subject=True),
    ),
    EffectHandler(
        "have_that_player_lose_life",
        _HAVE_THAT_PLAYER_LOSE_LIFE_RE,
        _have_that_player_lose_life,
        requires=ClauseReading(group_subject=True),
    ),
    # PAR-79 sixth increment: "You may <effect>. If you do, <effect2>." with
    # a resolving-effect antecedent rather than a cost — tried after both
    # cost-shaped rows above so a genuine cost antecedent keeps the more
    # faithful `pay_cost_then` handling.
    EffectHandler(
        "may_effect_then",
        _MAY_EFFECT_THEN_RE,
        _may_effect_then,
        fallback_for=("pay_cost_then_general",), reading_aware=True,
    ),
    # PAR-208 (RULE 608.2c): "<action>. If you do, <effect>[. Otherwise, <effect>]." -- the mandatory-action outcome chain.
    EffectHandler("action_if_you_do", _ACTION_IF_YOU_DO_RE, _action_if_you_do, reading_aware=True),
    EffectHandler("action_if_you_cant", _ACTION_IF_YOU_CANT_RE, _action_if_you_cant, reading_aware=True),
    # PAR-207 (RULE 603.12): "<action>. When you do, <effect>." -- the certain-antecedent reflexive trigger.
    EffectHandler(
        "action_when_you_do",
        _ACTION_WHEN_YOU_DO_RE,
        _action_when_you_do,
        reading_aware=True,
    ),
    # MEC-19: "counter it unless that player pays <cost>" — the
    # un-keyworded-Ward-shaped `BECOMES_TARGET` trigger's own resolution.
    EffectHandler(
        "counter_unless_pay",
        _COUNTER_UNLESS_PAY_RE,
        _counter_unless_pay,
    ),
    EffectHandler("counter_that_spell_or_ability", _COUNTER_THAT_SPELL_OR_ABILITY_RE, _counter_that_spell_or_ability),
    EffectHandler("counter_self", _COUNTER_SELF_RE, _counter_self),  # PAR-208
    EffectHandler("any_player_may", _ANY_PLAYER_MAY_RE, _any_player_may, reading_aware=True),  # PAR-208
    EffectHandler("spell_controller_sacrifices", _SPELL_CONTROLLER_SACRIFICES_RE, _spell_controller_sacrifices),
    EffectHandler(
        "counter_target_spell_unless_discard_hand",
        _COUNTER_TARGET_SPELL_UNLESS_DISCARD_HAND_RE,
        _counter_target_spell_unless_discard_hand,
    ),
    # "you get {E}{E}" — energy-counter production (RULE 122).
    EffectHandler(
        "get_energy",
        _GET_ENERGY_RE,
        _get_energy,
    ),
    EffectHandler("get_that_many_energy", _GET_THAT_MANY_ENERGY_RE, _get_that_many_energy),
    # "add `<sym>`/1 mana of any color for each `<kind>` counter removed
    # this way" — tried before both rows below since either would otherwise
    # (fail to) match only the leading "add …" fragment.
    EffectHandler(
        "add_mana_per_counter_removed",
        _ADD_MANA_PER_COUNTER_REMOVED_RE,
        _add_mana_per_counter_removed,
    ),
    # "add 1 mana of any color" — a genuine resolve-time colour choice,
    # tried before the fixed-pip pattern below since it has no {…} symbols
    # for that one to (fail to) match anyway.
    EffectHandler(
        "add_mana_any_color",
        _ADD_MANA_ANY_COLOR_RE,
        _add_mana_any_color,
    ),
    # "add {b}{b}{b}." (Dark Ritual-shaped bare mana-symbol spell body).
    EffectHandler(
        "add_mana",
        _ADD_MANA_RE,
        _add_mana,
    ),
    EffectHandler("add_mana_counted", _ADD_MANA_COUNTED_RE, _add_mana_counted),
    EffectHandler("add_mana_that_much", _ADD_MANA_THAT_MUCH_RE, _add_mana_that_much),
    EffectHandler("add_mana_any_combination", _ADD_MANA_ANY_COMBINATION_RE, _add_mana_any_combination),
    # "that player adds an additional {b}." (Bubbling Muck/High Tide).
    EffectHandler(
        "add_mana_additional_event_player",
        _ADD_MANA_ADDITIONAL_EVENT_PLAYER_RE,
        _add_mana_additional_event_player,
    ),
    # "…its controller adds an additional {g}" (Wild Growth/Overgrowth/Dawn's Reflection) — the host's controller.
    EffectHandler(
        "add_mana_additional_its_controller",
        _ADD_MANA_ADDITIONAL_ITS_CONTROLLER_RE,
        _add_mana_additional_event_player,
        requires=ClauseReading(attached_subject=True),
    ),
    # "transform ~" / "transform it" / "transform this permanent"/"creature"
    # (RULE 701.27) — the self-transform shape a loyalty "[0]: Transform ~."
    # or a "whenever ~ attacks, transform it" trigger uses.
    EffectHandler(
        "transform",
        # RULE 701.28a: to convert a permanent is to turn it over exactly as transforming does ("convert ~", Ultra Magnus).
        compile_clause(rf"(?:transform|convert) (?:{re.escape(SELF)}|it|her|him|this permanent|this creature)"),
        _transform,
    ),
    EffectHandler("transform_target", _TRANSFORM_TARGET_RE, _transform_target),
    # RULE 610.3: modern duration-bound exile returns immediately when the
    # source leaves; old two-ability O-Ring wording keeps its own trigger.
    EffectHandler(
        "exile_until_leaves",
        _EXILE_UNTIL_LEAVES_RE,
        _exile_until_leaves, reading_aware=True,
    ),
    # "return it/~ to the battlefield transformed under its owner's
    # control" (RULE 400.7 + RULE 712.11a, Bruce Banner-shaped) — a dies
    # trigger's own graveyard-sourced sibling of the exile-and-blink shape
    # just above (no "exile ~, then" prefix: dying already put it there).
    EffectHandler(
        "return_from_graveyard_transformed",
        _RETURN_FROM_GRAVEYARD_TRANSFORMED_RE,
        _return_from_graveyard_transformed,
    ),
    # "Return this card from your graveyard to the battlefield[, tapped]."
    # (PAR-10 discovery) — the plain, non-transforming sibling just above.
    EffectHandler(
        "return_self_from_graveyard",
        _RETURN_SELF_FROM_GRAVEYARD_RE,
        _return_self_from_graveyard,
    ),
    # "When ~ dies, return it to the battlefield [tapped] under its
    # owner's/your control[ with a +1/+1 counter on it]." (Demonic Gifts /
    # Feign Death / Abnormal Endurance cycle).
    EffectHandler(
        "return_self_to_battlefield",
        _RETURN_SELF_TO_BATTLEFIELD_RE,
        _return_self_to_battlefield,
    ),
    # "When ~ dies, if it was a creature, return it to the battlefield under its owner's control.
    # It's an enchantment." (Enduring cycle) — the effect reads "if it was a creature" off the DIES
    # event itself (RULE 400.7), so the intervening-if is part of the claimed text, not a gate.
    EffectHandler(
        "dies_return_as_enchantment",
        _DIES_RETURN_AS_ENCHANTMENT_RE,
        lambda m: [EffectSpec("dies_return_as_enchantment", {})],
        requires=ClauseReading(self_subject=True),
    ),
    # "return that card to the battlefield under its owner's control"
    # (Graceful Reprieve) — the self-subject-bound-target spelling.
    EffectHandler(
        "return_target_to_battlefield_self",
        _RETURN_TARGET_TO_BATTLEFIELD_SELF_RE,
        _return_target_to_battlefield_self,
        requires=ClauseReading(self_subject=True),
    ),
    # "~ becomes prepared" / "it becomes prepared" / "this permanent"/
    # "this creature becomes prepared" (RULE 723.3a) — a preparation card's
    # own "whenever X, ~ becomes prepared" trigger; the self-only shape
    # mirrors "transform" above (RULE 723.3a has no targeted form).
    EffectHandler(
        "become_prepared",
        compile_clause(rf"(?:{re.escape(SELF)}|it|this permanent|this creature) becomes prepared"),
        _become_prepared,
    ),
    EffectHandler("become_prepared_target", _BECOME_PREPARED_TARGET_RE, _become_prepared_target),
    EffectHandler("become_prepared_group", _BECOME_PREPARED_GROUP_RE, _become_prepared_group),
    EffectHandler("become_unprepared_self", _BECOME_UNPREPARED_SELF_RE, _become_unprepared_self),
    EffectHandler(
        "become_unprepared_previous", _BECOME_UNPREPARED_PREVIOUS_RE, _become_unprepared_previous,
        requires=ClauseReading(previous_subject=True),
    ),
    # "Activate only once each turn." (Quirion Ranger/Scryb Ranger-shaped) —
    # a per-instance activation cap, not a real effect; see
    # `ONCE_PER_TURN_MARKER`'s docstring for how the binder strips it.
    EffectHandler(
        "once_per_turn",
        _ONCE_PER_TURN_RE,
        _once_per_turn,
    ),
    # "This ability triggers only once each turn." (PAR-14) — a triggered
    # ability's own once-per-turn cap, not a real effect; see
    # `TRIGGER_ONCE_PER_TURN_MARKER`'s docstring for how `segment_line`
    # strips it into `AbilitySpec.trigger["limit"]`.
    EffectHandler(
        "trigger_once_per_turn",
        _TRIGGER_ONCE_PER_TURN_RE,
        _trigger_once_per_turn,
    ),
    # "Do this only once each turn." (PAR-135) — the optional action's own cap; see
    # `ACTION_ONCE_PER_TURN_MARKER`.
    EffectHandler(
        "action_once_per_turn",
        _ACTION_ONCE_PER_TURN_RE,
        _action_once_per_turn,
    ),
    # "Activate only as a sorcery." / "… only any time you could cast a
    # sorcery." — a RULE 602.5d timing restriction, not a real effect; see
    # `SORCERY_SPEED_MARKER`'s docstring for how the binder folds it into the
    # cost's `sorcery_speed_only` flag.
    EffectHandler(
        "sorcery_speed",
        _SORCERY_SPEED_RE,
        _sorcery_speed,
    ),
    EffectHandler("x_spend_color", _X_SPEND_COLOR_RE, _x_spend_color),
    EffectHandler("x_cap", _X_CAP_RE, _x_cap),
    # "Activate only during your turn." — RULE 602.5d's wider sibling
    # (Wishclaw Talisman); see `ONLY_DURING_YOUR_TURN_MARKER`'s docstring.
    EffectHandler(
        "only_during_your_turn",
        _ONLY_DURING_YOUR_TURN_RE,
        _only_during_your_turn,
    ),
    EffectHandler("only_before_attackers", _ONLY_BEFORE_ATTACKERS_RE, _only_before_attackers),
    EffectHandler(
        "only_during_your_turn_once",
        _ONLY_DURING_YOUR_TURN_ONCE_RE,
        _only_during_your_turn_once,
    ),
    # PAR-10: "Activate only as a sorcery and only if `<condition>`." — tried
    # before the bare `_SORCERY_SPEED_RE`/`_ACTIVATE_ONLY_IF_RE` rows since a
    # `fullmatch` against the *whole* compound sentence is what makes this
    # one, not either of them, the actual match.
    EffectHandler(
        "sorcery_speed_and_condition",
        _SORCERY_SPEED_AND_CONDITION_RE,
        _sorcery_speed_and_condition,
    ),
    # "Activate only if `<condition>`." (no sorcery-speed restriction) —
    # Potioner's Trove-shaped.
    EffectHandler(
        "activate_during_your_turn_and_if",
        _ACTIVATE_DURING_YOUR_TURN_AND_IF_RE,
        _activate_during_your_turn_and_if,
    ),
    EffectHandler(
        "activate_only_if",
        _ACTIVATE_ONLY_IF_RE,
        _activate_only_if,
    ),
    # PAR-176: every remaining "Activate only ..." sentence -- tried last so the exact rows above keep their specs.
    # "during your turn and only if <cond>" is also the exact row above, which spells the own-turn gate as a
    # `your_turn` condition instead of the flag: same legality, declared as the older row's fallback.
    EffectHandler("activate_only_compound", _ACTIVATE_ONLY_ANY_RE, _activate_only_compound,
                  fallback_for=("activate_during_your_turn_and_if",)),
    # "you win the game." (RULE 104.2 — Felidar Sovereign, Test of Endurance: the upkeep trigger's body after its
    # intervening "if you have 40 or more life"). The conditional library-empty form is the row below.
    EffectHandler("win_game", compile_clause(r"you win the game"), lambda m: [EffectSpec("win_game", {})]),
    # "if your library has no cards in it, you win the game" (Jace, Wielder
    # of Mysteries' -8 tail).
    EffectHandler(
        "win_if_empty_library",
        compile_clause(r"(?:then )?if your library has no cards? in it, you win the game"),
        _win_if_empty_library,
    ),
]
