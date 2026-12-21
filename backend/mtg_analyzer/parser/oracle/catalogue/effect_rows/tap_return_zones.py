"""Tap/untap, return-to-hand/library and graveyard-zone rows (PAR-172 M2: moved mechanically out of `handlers.py`; row order is fixed by `handlers.HANDLERS`)."""

from __future__ import annotations

import json
import re

from typing import Optional
from ..characteristic_phrase import parse_object_phrase
from ..clause_hooks import parse_effect_body
from ..clause_reading import CREATED_REFERENT, ClauseReading
from ..count_phrase import NUMBER_WORD_PATTERN, number_value, parse_count_phrase
from ..counters import KEYWORD_COUNTER_KINDS
from ..static_handlers import quoted_ability_grant_effects, quoted_ability_grant_effects_list
from ..subgrammars import (
    COLOR_WORD_ALT,
    COUNT,
    count_of,
    count_or_x_of,
    COUNT_X,
    OTHER_PREFIX,
    resolve_color_word,
    resolve_target_creature_state_filter,
    resolve_target_kind,
    TARGET,
    target_kind_allowed,
    target_macro,
    UP_TO_ONE,
)
from ..subtype_vocabulary import SUBTYPES
from ...normalize import SELF
from ..named_groups import OF_ANY, OF_YOU, battlefield_group
from ...spec import ARRIVAL_ANYWHERE, EffectSpec
from ..clause_hooks import match_clause
from .shared import (
    ANY_NUMBER_TARGET_CAP,
    ATTACHED_SUBJECT,
    compile_clause,
    counter_sign,
    CREATURE_FILTER_KEYWORD_WORDS,
    EffectHandler,
    GRAVEYARD_SCOPE_WORD,
    graveyard_target_kind,
    GRAVEYARD_TYPE_WORD,
    MASS_DESTROY_FILTER,
    mass_destroy_filter_dict,
    mass_group_params,
    stamp_group_reference,
    strip_group_reference_tail,
    MULTI_TARGET_ALT,
    multi_target_params,
    MULTI_TARGET_QUANTIFIER,
    MULTI_TARGET_SCOPE_TAIL,
    MULTI_TARGET_QUANTIFIER_X,
    NONCREATURE_SUBTYPE_WORDS,
    optional_param,
    PLACEMENT_COUNTER_KIND_PATTERN,
    SELF_SUBJECT,
    SINGLE_TYPE_PERMANENT_KINDS,
    two_color_letters,
)


#: An open-ended colour list — "red, white, or black", "white or blue",
#: "red, white, black, or green" — the N-colour generalization of a
#: `(?P<c1>…) or (?P<c2>…)` pair. Matched as one `(?P<colors>…)` group; hand
#: the raw text to `_color_word_list` to get the WUBRG letters.
_COLOR_WORD_LIST_INNER = (
    rf"(?:{COLOR_WORD_ALT})(?:,? (?:or )?(?:{COLOR_WORD_ALT}))+"
)


def _color_word_list(text: Optional[str]) -> Optional[list[str]]:
    """"red, white, or black" → ``["R", "W", "B"]`` (order preserved), or
    ``None`` for an empty/unrecognised list or a repeated colour. The
    N-colour sibling of `_two_color_letters` — used where a `TargetSpec`
    colour narrowing may name three or more colours (Offspring's Revenge)."""
    if not text:
        return None
    words = re.findall(COLOR_WORD_ALT, text)
    letters = [resolve_color_word(w) for w in words]
    if len(letters) < 2 or not all(letters) or len(set(letters)) != len(letters):
        return None
    return letters


#: "return all creatures to their owners' hands" / "return each other creature you control to
#: its owner's hand" (Evacuation, Denizen of the Deep — PAR-128): `ReturnToHandEffect.group`.
_RETURN_GROUP_RE = compile_clause(
    r"return (?P<quant>all|each) (?P<group>[a-z0-9' ,/+-]+?) to (?:their owners?'?s?|its owner'?s?) hands?"
)


def _return_group(m: re.Match[str], reading: ClauseReading) -> Optional[list[EffectSpec]]:
    params = mass_group_params(m.group("group"), m.group("quant"), group_clause=reading.group_clause)
    return None if params is None else [EffectSpec("return_to_hand", params)]


#: "put all creatures on the bottom of their owners' libraries" (Terminus, Hallowed Burial) — `ReturnToLibraryEffect.group`.
_PUT_GROUP_ON_BOTTOM_RE = compile_clause(
    r"put (?P<quant>all|each) (?P<group>[a-z0-9' ,/+-]+?) on the bottom of (?:their owners'?|its owner'?s?) librar(?:y|ies)"
)


def _put_group_on_bottom(m: re.Match[str]) -> Optional[list[EffectSpec]]:
    params = mass_group_params(m.group("group"), m.group("quant"))
    if params is None or "group_player" in params:  # a "…target player controls" group needs a target; not built
        return None
    return [EffectSpec("return_to_library", {**params, "position": "bottom"})]


#: PAR-152 (Olivia, Crimson Bride): "It gains \"when you don't control a legendary Vampire, exile ~.\"" — a permanent
#: (RULE 611.2c: no duration, rest of the game) quoted-ability grant to the card the previous clause returned.
_IT_GAINS_QUOTED_ABILITY_RE = compile_clause(r"it gains \"(?P<inner>(?:when|whenever)[^\"]+)\"")


def _it_gains_quoted_ability(m: re.Match[str]) -> Optional[list[EffectSpec]]:

    grant = quoted_ability_grant_effects(m.group("inner"))
    if grant is None:
        return None
    return [EffectSpec("grant_until", {
        "static": {"type": grant.type, "params": grant.params},
        "duration": "rest_of_game",
        "previous_subject": True,
        "target_kind": None,
    })]


#: PAR-175 M3: "Create a 1/1 colorless Eldrazi Scion creature token. **It has** "Sacrifice ~: Add {C}."" /
#: "Create 2 …tokens. **They have** …" -- a quoted ability given to what the preceding clause *made* (RULE 111.4 /
#: 113.3: the token gets the ability when it is created, permanently). The grant is the fully modeled quoted-ability
#: grant the equipment/aura rows use (`quoted_ability_grant_effects_list`), parked on the created objects only
#: (``referent="created"``: an earlier clause's pick, e.g. the creatures a spell tapped, is never the recipient).
#: Offered only when the preceding clause created (`ClauseReading.referents` has a CREATED kind). "gains" is left to
#: `_IT_GAINS_QUOTED_ABILITY_RE` for the when/whenever bodies it already owns.
_CREATED_HAS_QUOTED_ABILITY_RE = compile_clause(
    r"(?:it|they) (?:has|have|gains?) \"(?P<inner>(?!(?:when|whenever)\b)[^\"]+)\""
)


def _created_has_quoted_ability(m: re.Match[str]) -> Optional[list[EffectSpec]]:
    grants = quoted_ability_grant_effects_list(m.group("inner"))
    # "named ~" in a quoted body is the printing card's name, but a granted body's "~" is the token it is given to.
    if not grants or "named_as_reference" in json.dumps([g.to_dict() for g in grants]):
        return None
    return [EffectSpec("grant_until", {
        "static": {"type": grant.type, "params": grant.params},
        "duration": "rest_of_game",
        "previous_subject": True,
        "referent": "created",
        "target_kind": None,
    }) for grant in grants]


#: "Whenever this creature deals combat damage to a creature, exile that
#: creature." (Kaldra Compleat) — this is not a second RULE 115 target:
#: ``that creature`` is the recipient recorded on the firing DAMAGE event.
#: `ExileEffect`'s trigger-subject mode reads ``target_id`` for such an
#: event and falls back to ``instance_id`` for object-subject triggers.
_EXILE_TRIGGER_REFERENT_RE = compile_clause(r"exile that creature")


def _exile_trigger_referent(m: re.Match[str]) -> list[EffectSpec]:
    return [EffectSpec("exile", {"target_kind": "trigger_subject"})]


#: The target kinds "tap/untap target X" accepts — the plain permanent
#: types plus the controller-scoped creature kinds ("tap target creature
#: **an opponent controls**", Chillbringer/Berg Strider &c.; `legal_targets`
#: resolves all three).
_TAP_TARGET_KINDS = (
    "creature", "permanent", "legendary_permanent", "forest",
    "creature_you_control", "creature_you_dont_control", "other_creature_you_control",
    "werewolf_creature",
    "creature_defending_player_controls",
    "permanent_you_control", "permanent_you_dont_control",
    *SINGLE_TYPE_PERMANENT_KINDS,
)


def _tap(m: re.Match[str]) -> Optional[list[EffectSpec]]:
    kind = resolve_target_kind(m.group("target"))
    if not target_kind_allowed(kind, _TAP_TARGET_KINDS):
        return None
    untap = m.group("verb").lower() == "untap"
    params: dict = {"target_kind": kind, "untap": untap, **optional_param(m)}
    # See `_destroy`'s own comment. "Tap target untapped creature"/"tap
    # target tapped creature" is a real, printed shape (Backlash, Ana
    # Battlemage's kicker mode) that needs the qualifier too — a "would be
    # a no-op either way" case for tap specifically only when the two words
    # happen to agree with the verb, which they usually don't.
    state_filter = resolve_target_creature_state_filter(m.group("target"))
    if state_filter:
        params["creature_filter"] = state_filter
    return [EffectSpec("tap", params)]


#: "tap target `<c1>` or `<c2>` creature[ an opponent controls]"
#: (Tidebinder Mage) — `TargetSpec.colors`' OR narrowing, the
#: `_pump_target_two_color` / `_destroy_color_adj` idiom (the shared
#: `TARGET` macro carries no colour slot). Tidebinder's "…doesn't untap
#: for as long as you control ~" tail rides the pronoun as its own
#: `previous_subject` clause, so only the tap itself is this row's job.
_TAP_TWO_COLOR_RE = compile_clause(
    rf"(?P<verb>tap|untap) target (?P<c1>{COLOR_WORD_ALT}) or (?P<c2>{COLOR_WORD_ALT}) "
    rf"creature(?P<yc> (?:an opponent controls|you don't control))?"
)


def _tap_two_color(m: re.Match[str]) -> Optional[list[EffectSpec]]:
    colors = two_color_letters(m)
    if colors is None:
        return None
    kind = "creature_you_dont_control" if m.groupdict().get("yc") else "creature"
    return [EffectSpec("tap", {
        "target_kind": kind, "untap": m.group("verb").lower() == "untap", "colors": colors,
    })]


#: "tap N target creatures" / "untap up to two target lands" (RULE 115.1a
#: generalized to N>=2, Snap-shaped — `TapEffect.count` already supported
#: this; only the grammar was missing). Restricted to the same
#: creature/permanent kinds the singular `_tap` handler allows.
def _tap_multi_target(m: re.Match[str]) -> Optional[list[EffectSpec]]:
    params = multi_target_params(m)
    if params is None or not target_kind_allowed(
        params["target_kind"], ("creature", "permanent", *SINGLE_TYPE_PERMANENT_KINDS),
    ):
        return None
    untap = m.group("verb").lower() == "untap"
    params["untap"] = untap
    return [EffectSpec("tap", params)]


#: PAR-215: "tap 1 or 2 target untapped creatures you control." (Coordinated Clobbering) — the plain plural row with
#: the state qualifier carried as the resolve-time `creature_filter` the singular "tap target untapped creature" uses.
_TAP_MULTI_TARGET_STATE_RE = compile_clause(
    rf"(?P<verb>tap|untap) {MULTI_TARGET_QUANTIFIER}"
    rf"(?P<target>target (?P<state>untapped|tapped) creatures(?:{MULTI_TARGET_SCOPE_TAIL})?)"
)


def _tap_multi_target_state(m: re.Match[str]) -> Optional[list[EffectSpec]]:
    params = multi_target_params(m)
    if params is None or not target_kind_allowed(params["target_kind"], ("creature", "creature_you_control")):
        return None
    params["untap"] = m.group("verb").lower() == "untap"
    params["creature_filter"] = {"tapped": m.group("state").lower() == "tapped"}
    return [EffectSpec("tap", params)]


#: "Tap one or two target creatures without horsemanship." (MEC-87, Broken
#: Dam-shaped) — `_tap_multi_target`'s own sibling narrowed by a creature
#: keyword filter (`TapEffect.creature_filter`, the same field `destroy`/
#: `damage`'s own single-target filter siblings already use). Restricted to
#: the bare "target creatures" phrase — the only plural row this filter
#: family is printed against on a real card so far.
_TAP_MULTI_TARGET_KEYWORD_FILTER_RE = compile_clause(
    rf"(?P<verb>tap|untap) {MULTI_TARGET_QUANTIFIER}(?P<target>target creatures) "
    rf"(?P<neg>with|without) (?P<kw>{'|'.join(CREATURE_FILTER_KEYWORD_WORDS)})"
)


def _tap_multi_target_keyword_filter(m: re.Match[str]) -> Optional[list[EffectSpec]]:
    params = multi_target_params(m)
    if params is None or params["target_kind"] != "creature":
        return None
    key = "without_keyword" if m.group("neg").lower() == "without" else "keyword"
    params["creature_filter"] = {key: CREATURE_FILTER_KEYWORD_WORDS[m.group("kw").lower()]}
    params["untap"] = m.group("verb").lower() == "untap"
    return [EffectSpec("tap", params)]


def _tap_selector(m: re.Match[str]) -> list[EffectSpec]:
    # "untap all creatures you control" (Village Bell-Ringer's ETB) /
    # "untap each other creature you control" (Copperhorn Scout's own
    # attack trigger) — an untargeted mass effect, `game/effects/core.py`'s
    # `TapEffect.selector`, the same shape `_add_counters_selector` uses
    # for a mass counter effect.
    untap = m.group("verb").lower() == "untap"
    other = m.groupdict().get("other_all") or m.groupdict().get("other_each")
    selector = battlefield_group(OF_YOU, other=bool(other))
    return [EffectSpec("tap", {"selector": selector, "untap": untap})]


#: "tap all creatures target opponent controls" / "tap all lands target player
#: controls" (Tempest Caller, Gulf Squid, Mana Short — PAR-128): the mass group
#: scoped to a chosen player. The selector is written `of: "you"` and
#: `TapEffect` (``group_player``) evaluates it for that player.
_TAP_ALL_PLAYER_GROUP_RE = compile_clause(
    r"(?P<verb>tap|untap) all (?P<group>[a-z' -]+?) "
    r"(?P<who>target player|target opponent|defending player|that player) controls"
)
_TAP_ALL_PLAYER_SCOPES: dict[str, str] = {
    "target player": "player", "target opponent": "opponent",
    "defending player": "defending", "that player": "event_player",
}


def _tap_all_player_group(m: re.Match[str]) -> Optional[list[EffectSpec]]:

    selector = parse_count_phrase(m.group("group"))
    if selector is None or selector.get("zone") != "battlefield" or selector.get("of") != "any":
        return None
    return [EffectSpec("tap", {
        "selector": {**selector, "of": "you"},
        "group_player": _TAP_ALL_PLAYER_SCOPES[m.group("who")],
        "untap": m.group("verb").lower() == "untap",
    })]


#: The relative clause `_tap_all_group` turns into the `attacked_this_turn` object filter.
_ATTACKED_THIS_TURN_TAIL = " that attacked this turn"


def _tap_all_group(m: re.Match[str], reading: ClauseReading) -> Optional[list[EffectSpec]]:

    group = m.group("group")
    if "target" in group or "that player" in group:
        return None
    # RULE 603.2 / 608.2c: under a group-subject trigger "…that share a creature type with it" names the object the
    # trigger fired for, not the ability's source (ENG-64): the selector carries ``reference: trigger_subject``.
    reference_key = None
    if reading.group_clause:
        group, reference_key = strip_group_reference_tail(group)
    # RULE 508.1a: "untap all creatures that attacked this turn" (Own the Day) -- a declared attacker, kept on the
    # object (`GameObject.attacked_this_turn`); a creature put onto the battlefield attacking never has it (RULE 508.4).
    attacked = group.endswith(_ATTACKED_THIS_TURN_TAIL)
    selector = parse_count_phrase(group[: -len(_ATTACKED_THIS_TURN_TAIL)] if attacked else group)
    if selector is None or selector.get("zone") != "battlefield":
        return None
    if attacked:
        selector = {**selector, "filter": {**selector.get("filter", {}), "attacked_this_turn": True}}
    if reference_key is not None:
        selector = stamp_group_reference(selector, reference_key)
        if selector is None:
            return None
    return [EffectSpec("tap", {"selector": selector, "untap": m.group("verb").lower() == "untap"})]


#: MEC-28: "untap all attacking creatures" (Karlach, Fury of Avernus) /
#: "untap each attacking creature" (Hexplate Wallbreaker's Equipment ETB) —
#: `TapEffect.selector`'s `"attacking_creatures"` mode, unscoped by
#: controller (`continuous.group_selector_objects`'s existing branch, the
#: same one Motivated Pony's anthem already reads).
def _tap_attacking_creatures(m: re.Match[str]) -> list[EffectSpec]:
    untap = m.group("verb").lower() == "untap"
    return [EffectSpec("tap", {"selector": battlefield_group(OF_ANY, attacking=True), "untap": untap})]


#: "Untap it and all Samurai you control." (Godo, Bandit Warlord's own
#: attack trigger) — the compound "self **and** a subtype group" untap
#: `_tap_self`/`_tap_selector` each only cover one half of; two ordinary
#: `tap` `EffectSpec`s in sequence (the ability's own effect list, RULE
#: 608.2 printed order) rather than a single effect trying to express both
#: recipients at once.
_TAP_SELF_AND_SUBTYPE_RE = compile_clause(
    r"(?P<verb>tap|untap) it and all (?P<subtype>[a-z]+) you control"
)


def _tap_self_and_subtype(m: re.Match[str]) -> list[EffectSpec]:
    untap = m.group("verb").lower() == "untap"
    subtype = m.group("subtype").rstrip("s")
    return [
        EffectSpec("tap", {"target_kind": None, "untap": untap}),
        EffectSpec("tap", {"selector": battlefield_group(OF_YOU, subtype=subtype), "untap": untap}),
    ]


def _tap_self(m: re.Match[str]) -> list[EffectSpec]:
    untap = m.group("verb").lower() == "untap"
    subject = m.group(0).split(None, 1)[1].lower()
    # An explicit "~" is the source itself, never a target a sibling clause announced
    # ("destroy target artifact and untap ~", Goblin Archaeologist); a bare "it" stays
    # the pronoun reading (`target_kind=None`, rewritten/read from the surrounding clauses).
    kind = "source" if subject == "~" else None
    return [EffectSpec("tap", {"target_kind": kind, "untap": untap})]


#: "…, then untap **that land**." (Avatar Kyoshi — PAR-30, following
#: "earthbend N") / "…, then tap **that permanent**." — the singular
#: `previous_subject` sibling of `_UNTAP_PREVIOUS_GROUP_RE`: "that
#: `<permanent-word>`" names the single object the preceding clause chose
#: (`EffectHandler.previous_subject_only`, `GameContext.previous_targets`).
#: Distinct from `_TAP_GROUP_SUBJECT_RE` ("that creature", `group_subject_
#: only`) and `_tap_self` ("it"/"this ~", the ability's own source).
_TAP_PREVIOUS_SUBJECT_RE = compile_clause(
    r"(?:then )?(?P<verb>tap|untap) that (?:land|permanent|artifact|creature)"
)


def _tap_previous_subject(m: re.Match[str]) -> list[EffectSpec]:
    return [EffectSpec("tap", {"previous_subject": True, "untap": m.group("verb").lower() == "untap"})]


#: MEC-28: "untap that creature" (Finest Hour's own attacks-alone trigger) —
#: the `group_subject_only` sibling of `_tap_self`'s bare "it"/"~" pronoun:
#: "that creature" is genuinely ambiguous (it means *whichever creature
#: matched this ability's group-subject trigger condition* here, but means
#: an earlier clause's own target on `_lockdown`'s `previous_subject_only`
#: row), so it's a dedicated row rather than added to `_SELF_SUBJECT`, only
#: offered when the caller confirms the trigger really has a group subject.
#: Same output shape as `_tap_self` — `effect_binder.
#: _retarget_implicit_subject_effects` is what turns the resulting
#: ``target_kind: None`` into a live per-firing read at bind time.
_TAP_GROUP_SUBJECT_RE = compile_clause(r"(?P<verb>tap|untap) that creature")


#: "{U}: Tap enchanted creature."/"{U}: Untap enchanted creature." (Freed
#: from the Real/Pemmin's Aura-shaped Aura activated abilities).
def _tap_attached(m: re.Match[str]) -> list[EffectSpec]:
    untap = m.group("verb").lower() == "untap"
    return [EffectSpec("tap", {"target_kind": "attached_permanent", "untap": untap})]


#: "return target creature to its owner's hand" / "return a land you control
#: to its owner's hand" (RULE 701.3) — the bounce family. ``target_kind``
#: reuses the shared `TARGET` grammar, so this claims both a genuine RULE 115
#: target and the "a land you control" controller-restricted choice the same
#: way; restricted to the shapes real bounce cards actually use.
#: ``other_creature_you_control`` (PAR-79 ninth increment — Deputy of
#: Acquittals/Jeskai Barricade's "you may return another target creature
#: you control to its owner's hand") is RULE 109.5's "another target
#: creature you control" — already whitelisted globally
#: (`ALLOWED_TARGET_KINDS`, built for Giver of Runes) and already resolved
#: by `resolve_target_kind`, just never added to this handler's own closed
#: kind list before now.
_RETURN_TO_HAND_KINDS: frozenset[str] = frozenset(
    {
        "creature", "permanent", "nonland_permanent", "nonland_permanent_you_control", "historic_permanent_you_control", "any", "creature_you_control",
        "land_you_control", "other_creature_you_control",
        # The single-type pools: "return target artifact to its owner's hand" and, plural, "return
        # X target artifacts …" (`target_frames.KIND_FRAMES`' artifact/enchantment/land).
        "artifact", "enchantment", "land",
    }
)


def _return_to_hand(m: re.Match[str]) -> Optional[list[EffectSpec]]:
    if m.groupdict().get('verb') is not None:
        if (m['verb'] == 'return') != (m['hand_dest'] == "to its owner's hand"):
            return None
    kind = resolve_target_kind(m.group("target"))
    if not target_kind_allowed(kind, _RETURN_TO_HAND_KINDS):
        return None
    params: dict = {"target_kind": kind, **optional_param(m)}
    # See `_destroy`'s own comment: "return target tapped creature to its
    # owner's hand" (Galestrike-shaped) needs the same qualifier.
    state_filter = resolve_target_creature_state_filter(m.group("target"))
    if state_filter:
        params["creature_filter"] = state_filter
    return [EffectSpec("return_to_hand", params)]


#: PAR-225: the controller's own *untargeted* return -- "return a creature you control to its owner's hand"
#: (Shrieking Drake, Kor Skyfisher, Cache Raiders). RULE 115.1: nothing here says "target", so no RULE 115 target is
#: announced (hexproof/shroud are irrelevant and the choice is made on resolution, RULE 608.2d); it is a controller
#: pick over their own battlefield (`choose_objects`, ``return_to_hand``). "Another" excludes the source (RULE 109.1);
#: otherwise the source is a legal pick (Kor Skyfisher may return itself).
_CONTROLLED_RETURN_PHRASE = r"(?P<another>another|an?) (?P<what>[a-z' -]+?) you control"
#: The characteristics a controller pick may filter on; `combat.matches_object_filter` answers each of them.
_CONTROLLED_RETURN_FILTER_KEYS = frozenset({
    "card_type", "color", "color_any", "subtype", "without_subtype", "without_card_type", "tapped",
    "basic", "snow",
})
_CONTROLLED_RETURN_RE = compile_clause(
    rf"return {_CONTROLLED_RETURN_PHRASE} to its owner's hand"
)
#: "sacrifice ~ unless you return `<one permanent you control>` to its owner's hand" (Coral Atoll, Faerie Impostor): a
#: cost-like choice (RULE 118.12 style) -- the controller may return one matching permanent, and only when they
#: decline or have none does the sacrifice happen.
_SACRIFICE_UNLESS_RETURN_RE = compile_clause(
    rf"sacrifice {SELF_SUBJECT} unless you return (?:{_CONTROLLED_RETURN_PHRASE} to its owner's hand"
    # PAR-225: the counted form (Bull Elephant's "two Forests", Ovinomancer's "three basic lands") -- the same
    # unless-cost with a plural group that must be returned whole.
    rf"|(?P<n>{NUMBER_WORD_PATTERN}|\d+) (?P<whats>[a-z' -]+?) you control to their owner's hands?)"
)
#: German chooser prompt (the engine's UI language) -- one generic line, the pool already shows the candidates.
_CONTROLLED_RETURN_PROMPT = "Wähle einen Permanenten unter deiner Kontrolle, der auf die Hand seines Besitzers zurückkehrt"


#: "return up to two lands you control to their owner's hand" (RULE 107.1c: any number from zero to N, chosen on
#: resolution) -- the same pick, optional and repeated; the controller may stop after any pick. Without "up to"
#: ("return three creatures you control", Dust Elemental) the pick is mandatory: exactly N, or every candidate when the
#: controller has fewer (RULE 609.3: do as much as possible).
_CONTROLLED_RETURN_UP_TO_RE = compile_clause(
    rf"return (?P<upto>up to )?(?P<n>{NUMBER_WORD_PATTERN}|\d+) (?P<what>[a-z' -]+?) you control to their owner's hands?"
)


def _controlled_return_pick(
    m: re.Match[str], *, plural: bool = False, what: Optional[str] = None,
) -> Optional[dict]:
    """The shared ``choose_objects`` params of a controlled return, or ``None`` (fail closed)."""
    parsed = parse_object_phrase((what or m.group("what")) + " you control", plural=plural)
    if parsed is None or parsed[1] != "you":
        return None
    filt = dict(parsed[0])
    if set(filt) - _CONTROLLED_RETURN_FILTER_KEYS:
        return None
    params: dict = {
        "action": "return_to_hand", "what": filt.get("card_type", "permanent"), "count": 1,
        "excludes_source": not plural and m.groupdict().get("another") == "another", "prompt": _CONTROLLED_RETURN_PROMPT,
    }
    if filt:
        params["permanent_filter"] = filt
    return params


def _controlled_return(m: re.Match[str], reading: ClauseReading) -> Optional[list[EffectSpec]]:
    if reading.attached_subject or reading.group_subject:
        return None
    if m.group("another") == "another" and re.fullmatch(r"[a-z]+", m.group("what")):
        return None  # the bare "another <type>" pick is `_return_another_you_control`'s established row
    params = _controlled_return_pick(m)
    return None if params is None else [EffectSpec("choose_objects", params)]


def _controlled_return_up_to(m: re.Match[str], reading: ClauseReading) -> Optional[list[EffectSpec]]:
    if reading.attached_subject or reading.group_subject:
        return None
    params = _controlled_return_pick(m, plural=True)
    count = number_value(m.group("n")) if params is not None else 0
    if params is None or count < 2:
        return None  # "up to one" is not a plural pick; fail closed rather than guess
    return [EffectSpec("choose_objects", {**params, "count": count, "optional": bool(m.group("upto"))})]


def _sacrifice_unless_return(m: re.Match[str], reading: ClauseReading) -> Optional[list[EffectSpec]]:
    if m.group(0).split()[1] == "it" and (
        reading.attached_subject or reading.group_subject or reading.previous_subject
    ):
        return None  # the pronoun would name another object than the source
    counted = m.group("n") is not None
    params = _controlled_return_pick(m, plural=True, what=m.group("whats")) if counted else _controlled_return_pick(m)
    if params is None:
        return None
    # RULE 608.2d: returning is optional; declining (or no legal pick) takes the sacrifice branch.
    params |= {"optional": True, "else_effects": [EffectSpec("sacrifice_self", {}).to_dict()]}
    if counted:
        count = number_value(m.group("n"))
        if count < 2:
            return None
        # RULE 118.12: an "unless" cost is paid in full or not at all -- two of three Forests does not count.
        params |= {"count": count, "all_or_nothing": True}
    return [EffectSpec("choose_objects", params)]


#: RULE 601.2c mass "return all nonland permanents with mana value X or less
#: to their owners' hands." (Displacement Wave) — `ReturnToHandEffect`'s own
#: sibling of `_destroy_all`'s board wipe, reusing the exact same
#: `_MASS_DESTROY_FILTER`/`_mass_destroy_filter_dict` vocabulary (including
#: the ``"x"`` sentinel, substituted at cast time by `RulesEngine.
#: _substitute_x`, which already walks any effect's ``filter`` attribute
#: generically).
_RETURN_ALL_NONLAND_RE = compile_clause(
    rf"return all (?P<other>other )?nonland permanents{MASS_DESTROY_FILTER} to their owners'? hands?"
)


def _return_all_nonland(m: re.Match[str]) -> list[EffectSpec]:
    # PAR-128: RULE 109.5 "all other nonland permanents" (Kederekt Leviathan).
    params: dict = {"group": battlefield_group(OF_ANY, None, other=bool(m.group("other")), without_card_type="land")}
    filt = mass_destroy_filter_dict(m)
    if filt:
        params["filter"] = filt
    return [EffectSpec("return_to_hand", params)]


#: "put target creature on top of its owner's library" (RULE 701.3 — Time
#: Ebb/Griptide/Roil Spout/Vedalken Dismisser-shaped tempo bounce, 10 SOLO
#: cards, `parser_probe.py blocked`) / "…on the bottom of its owner's
#: library" (rarer — same shape, ``position="bottom"``). `ReturnToLibraryEffect`
#: is `return_to_hand`'s library-destination sibling.
#: "… library third from the top" (RULE 401.7 — God-Eternal Oketra, Enigma Sphinx, Long-Term Plans).
_NTH_FROM_TOP_WORDS = {"second": 2, "third": 3, "fourth": 4, "fifth": 5}
_NTH_FROM_TOP = r"(?P<nth>" + "|".join(_NTH_FROM_TOP_WORDS) + r") from the top"
#: Where "put … into/on … its owner's library" lands: on top, on the bottom, or Nth from the top.
_LIBRARY_PLACEMENT = (
    rf"(?:on (?:top|(?:the )?(?P<pos>bottom)) of (?:its owner's|your) library|into (?:its owner's|your) library {_NTH_FROM_TOP})"
)


def _library_placement_params(m: re.Match[str]) -> dict:
    groups = m.groupdict()
    if groups.get("nth"):
        return {"position": "top", "depth": _NTH_FROM_TOP_WORDS[groups["nth"]]}
    return {"position": "bottom" if groups.get("pos") == "bottom" else "top"}


def _return_to_library(m: re.Match[str]) -> Optional[list[EffectSpec]]:
    kind = resolve_target_kind(m.group("target"))
    # PAR-104: the three-type pool ("put target artifact, creature, or enchantment on the bottom of its owner's
    # library" — Banishing Stroke, Banishment Decree) has its own frame; before it, it read as any permanent.
    if not target_kind_allowed(kind, _RETURN_TO_HAND_KINDS | {"artifact_creature_or_enchantment", "attacking_or_blocking_creature"}):
        return None
    return [
        EffectSpec(
            "return_to_library",
            {"target_kind": kind, **_library_placement_params(m), **optional_param(m),
             **({"creature_filter": filt} if (filt := resolve_target_creature_state_filter(m.group("target"))) else {})},
        )
    ]


#: PAR-161: "target creature's owner puts it on their choice of the top or bottom of their library." / "the owner of
#: target nonland permanent puts it on …" (RULE 401.4: the *owner*, not the controller, picks top or bottom) —
#: `OwnerChoosesLibraryPositionEffect`, the effect Plan for All Outcomes / Endless Detour were hand-authored onto.
#: The mandatory form only: "up to one" is the optional flag the effect already carries.
_OWNER_TARGET_B = target_macro("_b")
#: Pools the shared `TARGET` grammar has no row for (it would leave the clause unclaimed): the literal phrase -> kind.
_OWNER_PUTS_EXTRA_TARGETS: dict[str, str] = {
    "target spell or nonland permanent": "spell_or_nonland_permanent",
    "target creature or spacecraft": "creature_or_spacecraft",
    "target spell or creature": "spell_or_creature",
}
_OWNER_PUTS_EXTRA_RE = "|".join(re.escape(p) for p in _OWNER_PUTS_EXTRA_TARGETS)
_OWNER_PUTS_TOP_OR_BOTTOM_RE = compile_clause(
    rf"(?:(?:{TARGET}|(?P<xtarget>{_OWNER_PUTS_EXTRA_RE}))'s owner|the owner of (?:{_OWNER_TARGET_B}|(?P<xtarget_b>{_OWNER_PUTS_EXTRA_RE}))) "
    r"puts it on (?:their|its owner's) choice of the top or bottom of their library"
)
_OWNER_PUTS_TOP_OR_BOTTOM_KINDS: frozenset[str] = frozenset(
    {"creature", "nonland_permanent", "artifact_or_creature", "spell_or_nonland_permanent", "creature_or_spacecraft"}
)


#: PAR-292 (RULE 701.24a): "<target>'s owner shuffles it into their library" / "the owner of <target> shuffles it into
#: their library" / "choose <target>. Its owner shuffles it into their library" (Ominous Cemetery, Living Library,
#: Deglamer, Unravel the Aether) and the "shuffle <target you control> into its owner's library" imperative (Rishadan
#: Pawnshop) = `return_to_library` with ``position="shuffle"``: the target is announced as the spell or ability goes on the
#: stack (RULE 115), and the owner's library, not the controller's, is the one shuffled.
_SHUFFLE_TARGET_INTO_LIBRARY_RE = compile_clause(
    rf"(?:choose {target_macro('_c')}\. its owner|{TARGET}'s owner|the owner of {_OWNER_TARGET_B}) "
    r"shuffles it into their library(?:, then draws? (?P<tail>\d+) cards?)?"
)
_SHUFFLE_TARGET_INTO_LIBRARY_KINDS: frozenset[str] = _RETURN_TO_HAND_KINDS | frozenset(
    {"artifact_or_enchantment", "artifact_or_enchantment_you_dont_control", "creature_or_planeswalker_you_dont_control"}
)


def _shuffle_target_into_library(m: re.Match[str]) -> Optional[list[EffectSpec]]:
    for suffix in ("", "_b", "_c"):
        phrase = m.groupdict().get(f"target{suffix}")
        if phrase:
            break
    else:
        return None
    kind = resolve_target_kind(phrase)
    if not target_kind_allowed(kind, _SHUFFLE_TARGET_INTO_LIBRARY_KINDS):
        return None
    if resolve_target_creature_state_filter(phrase):
        return None  # a qualifier the effect's TargetSpec does not carry would be dropped silently
    shuffle = EffectSpec("return_to_library", {
        "target_kind": kind, "position": "shuffle", "optional": bool(m.groupdict().get(f"up_to_one{suffix}")),
    })
    if m.group("tail") is None:
        return [shuffle]
    # RULE 608.2c: the omitted subject of ", then draws N cards" is the owner who shuffled (Oblation).
    return [shuffle, EffectSpec("draw", {"count": int(m.group("tail")), "player": "previous_target_owner"})]


#: PAR-161: the *controller* chooses — "put target card from a graveyard on your choice of the top or bottom of its
#: owner's library" (Not Forgotten) / "you may put it on your choice of the top or bottom of its owner's library" (Arashin
#: Sovereign's dies trigger: the source itself, RULE 400.7). Same effect, ``chooser="controller"``.
_CONTROLLER_PUTS_TOP_OR_BOTTOM_RE = compile_clause(
    r"put target card from a graveyard on your choice of the top or bottom of its owner's library"
)
_CONTROLLER_MAY_PUT_SELF_TOP_OR_BOTTOM_RE = compile_clause(
    r"(?:you may )?put (?:~|it) on your choice of the top or bottom of its owner's library"
)


def _controller_puts_top_or_bottom(m: re.Match[str]) -> list[EffectSpec]:
    return [EffectSpec("owner_puts_on_top_or_bottom", {
        "target_kind": "any_graveyard_card", "optional": False, "chooser": "controller",
    })]


def _controller_may_put_self_top_or_bottom(m: re.Match[str]) -> list[EffectSpec]:
    return [EffectSpec("owner_puts_on_top_or_bottom", {
        "target_kind": None, "chooser": "controller",
    })]


def _owner_puts_top_or_bottom(m: re.Match[str]) -> Optional[list[EffectSpec]]:
    extra = m.group("xtarget") or m.group("xtarget_b")
    suffix = "" if (m.group("target") or m.group("xtarget")) else "_b"
    if extra:
        return [EffectSpec("owner_puts_on_top_or_bottom", {
            "target_kind": _OWNER_PUTS_EXTRA_TARGETS[extra.lower()], "optional": False,
        })]
    kind = resolve_target_kind(m.group(f"target{suffix}"))
    if not target_kind_allowed(kind, _OWNER_PUTS_TOP_OR_BOTTOM_KINDS):
        return None
    if resolve_target_creature_state_filter(m.group(f"target{suffix}")):
        return None  # a qualifier the effect's TargetSpec does not carry would be dropped silently
    return [EffectSpec("owner_puts_on_top_or_bottom", {
        "target_kind": kind, "optional": bool(m.group(f"up_to_one{suffix}")),
    })]


#: "put ~ on top of / on the bottom of its owner's library", "put it into its owner's library third from
#: the top" (self form — Fell Horseman's and Murderous Rider's dies trigger, God-Eternal Oketra, Bookwurm's
#: graveyard ability). The source may already be in the graveyard (RULE 400.7), which
#: `RulesEngine.return_to_library` handles ("from wherever it is"). The pronoun form is only offered when
#: the caller says the implicit subject is the source (`EffectHandler.self_subject_only`).
_RETURN_SELF_TO_LIBRARY_RE = compile_clause(
    rf"put (?:~|this card)(?: from your graveyard)? {_LIBRARY_PLACEMENT}"
)
#: PAR-162: "put this card from your graveyard on top of your library" (Champion of Stray Souls, Gate Colossus) —
#: the source itself, which lives in (and acts from) the graveyard; "your library" is its owner's because the card
#: is in your graveyard. `ReturnSelfFromGraveyardToHandEffect`'s ``library_top`` destination.
_PUT_SELF_GRAVEYARD_TOP_RE = compile_clause(r"put (?:~|this card) from your graveyard on top of your library")


def _put_self_graveyard_top(m: re.Match[str]) -> list[EffectSpec]:
    return [EffectSpec("return_self_from_graveyard_to_hand", {"destination": "library_top"})]

_RETURN_IT_TO_LIBRARY_RE = compile_clause(rf"put it {_LIBRARY_PLACEMENT}")


#: "put enchanted creature into its owner's library third from the top" (Shattered Ego) — the Aura's host.
_RETURN_ATTACHED_TO_LIBRARY_RE = compile_clause(rf"put enchanted (?:creature|permanent) {_LIBRARY_PLACEMENT}")


def _return_attached_to_library(m: re.Match[str]) -> list[EffectSpec]:
    return [EffectSpec("return_to_library", {"target_kind": "attached_permanent", **_library_placement_params(m)})]


def _return_self_to_library(m: re.Match[str]) -> list[EffectSpec]:
    # Keep the graveyard-origin marker: the binder uses it to enable this ability there.
    if _PUT_SELF_GRAVEYARD_TOP_RE.fullmatch(m[0]):
        return _put_self_graveyard_top(m)
    return [EffectSpec("return_to_library", {"target_kind": None, **_library_placement_params(m)})]


#: "Put target card from a graveyard on the bottom of its owner's library."
#: (PAR-83 — Junktroller/Chrome Companion).  This is deliberately a
#: ``return_to_library`` spec rather than a shuffle: RulesEngine.
#: return_to_library already moves an object from any zone to its owner's
#: library without randomising it, and ``any_graveyard_card`` is the existing
#: RULE 115 target vocabulary for a card from any player's graveyard.
#: PAR-241: "put target card from your graveyard on the bottom of your library" (Tomb Trawler, Epitaph Golem,
#: Cybernetic Specialist) -- RULE 115: the target is limited to the controller's own graveyard (``graveyard_card``),
#: and that graveyard's owner is the controller, so "your library" is the card's owner's library.
#: PAR-288 (RULE 115.1a): "put up to one target card from a graveyard on the bottom of its owner's library" (Swiftgear
#: Drake, Conjurer's Bauble) -- the same pick with zero targets legal, which `ReturnToLibraryEffect`'s ``optional`` reads.
_GRAVEYARD_CARD_TO_LIBRARY_BOTTOM_RE = compile_clause(
    rf"put (?P<up_to_one>{UP_TO_ONE})?target card from (?:(?P<any>a)|(?P<own>your)) graveyard on the bottom of "
    r"(?(any)its owner's|your) library"
)


def _graveyard_card_to_library_bottom(m: re.Match[str]) -> list[EffectSpec]:
    params: dict = {
        "target_kind": "graveyard_card" if m.group("own") else "any_graveyard_card", "position": "bottom",
    }
    if m.group("up_to_one"):
        params["optional"] = True
    return [EffectSpec("return_to_library", params)]


#: "Return ~ to its owner's hand." (RULE 701.3, self form — no RULE 115
#: target and no player choice, the bounce sibling of `_sacrifice_self`/
#: `_exile_self`). Two families of real cards, both Aura-heavy:
#: Rancor/Launch/Aspect of Mongoose's "When ~ dies, return it to its
#: owner's hand." trigger (`normalize` folds RULE 700.4's long "is put
#: into a graveyard from the battlefield" phrasing to "dies", and ``it``
#: to ``~``), and Flickering Ward/Fiery Mantle's "{W}: Return ~ to its
#: owner's hand." activated ability. Resolves against the effect's own
#: source wherever it currently is — battlefield *or* graveyard, since a
#: dies-trigger's source has already moved (RULE 400.7) by the time the
#: ability resolves and `RulesEngine.return_to_hand` moves an object from
#: whatever zone it's in.
def _return_self_to_hand(m: re.Match[str]) -> list[EffectSpec]:
    return [EffectSpec("return_to_hand", {"target_kind": None})]


#: "return ~ and target `<c1>` or `<c2>` creature[ you control] to their
#: owner's hand" (Snow Hound) — a compound bounce: two `return_to_hand`
#: specs in printed order (RULE 608.2), the self one (`target_kind=None`)
#: then the RULE 115 colour-narrowed target. Same "two sequenced specs
#: rather than one effect expressing both recipients" idiom
#: `_tap_self_and_subtype` uses.
_RETURN_SELF_AND_TWO_COLOR_RE = compile_clause(
    rf"return (?P<self>~|this creature) and target "
    rf"(?P<c1>{COLOR_WORD_ALT}) or (?P<c2>{COLOR_WORD_ALT}) creature(?P<yc> you control)? "
    rf"to (?:its|their) owner'?s hand"
)


def _return_self_and_two_color(m: re.Match[str]) -> Optional[list[EffectSpec]]:
    colors = two_color_letters(m)
    if colors is None:
        return None
    kind = "creature_you_control" if m.groupdict().get("yc") else "creature"
    return [
        EffectSpec("return_to_hand", {"target_kind": None}),
        EffectSpec("return_to_hand", {"target_kind": kind, "colors": colors}),
    ]


#: PAR-165 (Coastal Wizard, Lady Sun): "return ~ and another target creature to their owners' hands" -- the same
#: two-spec self + RULE 115 target idiom; "another" is the plain `creature` kind's default source exclusion.
_RETURN_SELF_AND_ANOTHER_RE = compile_clause(
    r"return (?:~|this creature) and another target creature to (?:its|their) owner(?:'s|s'?)? hands?"
)


def _return_self_and_another(m: re.Match[str]) -> list[EffectSpec]:
    return [
        EffectSpec("return_to_hand", {"target_kind": None}),
        EffectSpec("return_to_hand", {"target_kind": "creature"}),
    ]


#: "return two target creatures to their owners' hands" (RULE 115.1a
#: generalized to N>=2) — the plural sibling of `_return_to_hand`.
def _return_to_hand_multi_target(m: re.Match[str]) -> Optional[list[EffectSpec]]:
    params = multi_target_params(m)
    if params is None or not target_kind_allowed(params["target_kind"], _RETURN_TO_HAND_KINDS):
        return None
    return [EffectSpec("return_to_hand", params)]


#: "Return those creatures to their owners' hands." (PAR-1, Run Away
#: Together) — the indirect-referent sibling of `_return_to_hand_multi_
#: target`: the group was already announced (and, for "controlled by
#: different players", already constrained) by the preceding "choose N
#: target creatures …" clause (`_choose_targets_group`), so this clause
#: names no target of its own at all — only offered when that preceding
#: clause actually chose one (`EffectHandler.previous_subject_only`).
_RETURN_PREVIOUS_GROUP_RE = compile_clause(
    r"(?:then )?return (?:those creatures|them) to their owners'? hands?"
)


def _return_previous_group(m: re.Match[str]) -> list[EffectSpec]:
    return [EffectSpec("return_to_hand", {"previous_subject": True})]
#: PAR-128: RULE 109.5's "another"/"other" before "target" on a graveyard card.
#: A slot, not a filter: the graveyard pool already leaves out the ability's own
#: source (`targeting.legal_targets`' `o is not source`), which is all "another"
#: asks for (Junk Diver's dies trigger names its own graveyard card).
_GRAVEYARD_OTHER = rf"(?:{OTHER_PREFIX})?"


#: "exile up to twice X target cards from graveyards." (Erebos's Intervention) / "exile X target cards
#: from graveyards" — several graveyard cards picked from any graveyards at once. The X forms size the
#: pick by the announced {X} (`TargetSpec.count_selector`, read at announce time); a literal count is
#: the plain multi-target shape. Fixed counts also support the single-graveyard relation.
_EXILE_GRAVEYARD_CARDS_MULTI_RE = compile_clause(
    r"exile (?:(?P<x_count>(?P<x_up_to>up to )?(?P<twice>twice )?x )"
    # PAR-281: a card-type word and "that player's graveyard" (Skullsnatcher) on the fixed-count form.
    rf"|(?P<up_to>up to )?(?P<count>\d+) )target (?:(?P<type>{GRAVEYARD_TYPE_WORD}) )?cards from "
    # PAR-285: "exile 2 target cards from an opponent's graveyard" (Deadeye Tracker, Lochmere Serpent) / "...from your
    # graveyard" (The Kenriths' Royal Funeral): the fixed-count pick takes the same graveyard scope word the single row does.
    r"(?P<graveyards>graveyards|a single graveyard|that player'?s graveyard|an opponent'?s graveyard|your graveyard)"
)


#: PAR-285: the multi-exile row's graveyard phrase -> `graveyard_target_kind` scope word.
_MULTI_EXILE_SCOPE_WORD: dict[str, str] = {
    "that player's graveyard": "that players", "that players graveyard": "that players",
    "an opponent's graveyard": "an opponent's", "an opponents graveyard": "an opponent's",
    "your graveyard": "your",
}


def _exile_graveyard_cards_multi(m: re.Match[str]) -> Optional[list[EffectSpec]]:
    if m.group("x_count"):
        if m.group("graveyards") != "graveyards":
            return None
        return [EffectSpec("exile", {
            "target_kind": "any_graveyard_card", "count": ANY_NUMBER_TARGET_CAP, "optional": True,
            "count_selector": "source_twice_x_paid" if m.group("twice") else "source_x_paid",
        })]
    count = int(m.group("count"))
    if count < 2:
        return None
    # "that player's graveyard": the PAR-130 antecedent scope (the gate checks the trigger head names the player).
    scope = _MULTI_EXILE_SCOPE_WORD.get(m.group("graveyards"), "a")
    kind = graveyard_target_kind(m.group("type"), scope)
    if kind is None:
        return None
    params: dict = {"target_kind": kind, "count": count}
    if m.group("up_to"):
        params["optional"] = True
    if m.group("graveyards") == "a single graveyard":
        params["same_graveyard"] = True
    return [EffectSpec("exile", params)]


#: Colour-list ("`<c1>` or `<c2>`") siblings of the bounce / put-on-library
#: / graveyard-return handlers — `TargetSpec.colors`' OR narrowing, the
#: `_pump_target_two_color` / `_destroy_color_adj` idiom. Dedicated rows
#: because the shared `TARGET` macro carries no colour slot (see
#: `subgrammars.COLOR_WORD_ALT`'s note). Escape Routes (bounce), Hunting
#: Drake (library), Crypt Angel (graveyard).
_RETURN_TO_HAND_TWO_COLOR_RE = compile_clause(
    rf"return target (?P<c1>{COLOR_WORD_ALT}) or (?P<c2>{COLOR_WORD_ALT}) "
    rf"creature(?P<yc> you control)? to its owner's hand"
)
_RETURN_TO_LIBRARY_TWO_COLOR_RE = compile_clause(
    rf"put target (?P<c1>{COLOR_WORD_ALT}) or (?P<c2>{COLOR_WORD_ALT}) creature "
    rf"on (?:top|(?:the )?(?P<pos>bottom)) of its owner's library"
)
_RETURN_FROM_GRAVEYARD_TWO_COLOR_RE = compile_clause(
    rf"return target (?P<c1>{COLOR_WORD_ALT}) or (?P<c2>{COLOR_WORD_ALT}) creature card from "
    rf"(?P<scope>{GRAVEYARD_SCOPE_WORD}) graveyard to "
    r"(?P<dest>the battlefield|your hand|its owner'?s hand)"
)


def _return_to_hand_two_color(m: re.Match[str]) -> Optional[list[EffectSpec]]:
    colors = two_color_letters(m)
    if colors is None:
        return None
    kind = "creature_you_control" if m.groupdict().get("yc") else "creature"
    return [EffectSpec("return_to_hand", {"target_kind": kind, "colors": colors})]


def _return_to_library_two_color(m: re.Match[str]) -> Optional[list[EffectSpec]]:
    colors = two_color_letters(m)
    if colors is None:
        return None
    position = "bottom" if m.group("pos") == "bottom" else "top"
    return [EffectSpec("return_to_library", {
        "target_kind": "creature", "position": position, "colors": colors,
    })]


def _return_from_graveyard_two_color(m: re.Match[str]) -> Optional[list[EffectSpec]]:
    colors = two_color_letters(m)
    if colors is None:
        return None
    kind = graveyard_target_kind("creature", m.group("scope"))
    if kind is None:
        return None
    destination = "battlefield" if m.group("dest") == "the battlefield" else "hand"
    return [EffectSpec("return_from_graveyard", {
        "target_kind": kind, "destination": destination, "colors": colors,
    })]


#: "return target [type] card [with mana value N or less] from [scope]
#: graveyard to the battlefield/your hand/its owner's hand" / "put target
#: [type] card from [scope] graveyard onto the battlefield under its
#: owner's control" (RULE 701.3, the Regrowth/Reanimate/Deathrite-adjacent
#: recursion family — see `game/targeting.py`'s `target_frames.GRAVEYARD_KINDS`
#: for the scope × type vocabulary this claims). Both verb shapes land the
#: object under its own *owner*'s control — the "steal it for yourself"
#: shape is `_reanimate_under_your_control` below, a genuinely different
#: effect. The optional mana-value cap (Auriok Salvagers-shaped) is the
#: same `TargetSpec.max_mana_value` offer-time filter `destroy_mv` already
#: uses, not a new one.
#: RULE 201.5: "card **named <<creating card>>**" in a token's quoted ability (Rekindling Phoenix, Deathpact Angel) --
#: `normalize` keeps the creating card's printed name as a literal because a bare ``~`` there is the token.
_NAMED_LITERAL_SLOT = r"(?: named <<(?P<named>[a-z0-9' -]+)>>)?"
#: PAR-285: RULE 205.3 -- "target <subtype> [type] card from your graveyard" (Angel of Flight Alabaster, Barrow Witches,
#: Bladewing the Risen), or "<subtype> or <subtype> [type] card" (Bruna, Bloodline Necromancer). A word that is not a
#: card-type / supertype / colour word (those have their own slots); `_graveyard_subtype` checks each against the
#: subtype vocabulary so a stray word never becomes a filter.
#: PAR-285: the graveyard pick's mana-value bound (RULE 202.3), shared by the exile and return rows: "N or less" (literal
#: ceiling), "N" (exact), "X" / "X or less" (the announced {X}, RULE 107.3), "less than or equal to ~'s power" and the
#: strict "less than ~'s power" (the source's power, `targeting.SOURCE_POWER_BOUND`).
_GRAVEYARD_MANA_VALUE_SLOT = (
    r"(?: with mana value (?:(?P<exile_mv>\d+) or less|(?P<mv_exact>\d+)|(?P<mv_x>x)(?P<mv_x_le> or less)?"
    r"|less than or equal to (?P<mv_power>~'s power)|less than (?P<mv_power_lt>~'s power)))?"
)
_NOT_A_TYPE_WORD = rf"(?!(?:{GRAVEYARD_TYPE_WORD}|legendary|nonlegendary|{COLOR_WORD_ALT})\b)"
_GRAVEYARD_SUBTYPE_SLOT = (
    rf"(?:{_NOT_A_TYPE_WORD}(?P<subtype>[a-z-]+) (?:or {_NOT_A_TYPE_WORD}(?P<subtype2>[a-z-]+) )?)?"
)
#: PAR-295: `TargetSpec.max_mana_value` sentinel (mirrors `targeting.TRIGGER_MANA_VALUE_LESS_THAN_BOUND`; the parser
#: never imports `game/`).
_TRIGGER_MV_LESS_THAN = "trigger_mana_value_less_than"
#: PAR-295 (RULE 303.4i / 301.5c): the host a returned Aura / Equipment enters attached to -- the ability's own source
#: ("attached to ~", Hakim, Magnetic Snuffler) or what that source enchants ("attached to enchanted creature", Mantle of the
#: Ancients). `ReturnFromGraveyardEffect.attach_host` reads it at resolution.
ATTACHED_HOST_SLOT = r"(?P<attached> attached to (?P<host>~|enchanted creature))?"
_ATTACH_HOST_PARAM = {"~": "source", "enchanted creature": "enchanted"}
_RETURN_FROM_GRAVEYARD_RE = compile_clause(
    rf"(?P<verb>return|put) (?P<up_to_one>{UP_TO_ONE}){_GRAVEYARD_OTHER}target (?:(?P<nonleg>nonlegendary) )?"
    # PAR-165: one leading adjective -- a colour ("black card", Xiahou Dun) or "legendary" ("legendary creature card", Loyal Retainers).
    # PAR-285: "multicolored" and the union "legendary or <subtype>" (Nashi, Moon's Legacy) ride the same slot.
    rf"(?:(?P<adj>legendary|multicolored|{COLOR_WORD_ALT})(?: or (?P<adj_sub>[a-z-]+))? )?"
    # PAR-285: a creature/permanent subtype word ("target spirit card", "target dragon permanent card").
    rf"{_GRAVEYARD_SUBTYPE_SLOT}"
    rf"(?:(?P<type>{GRAVEYARD_TYPE_WORD}) )?card{_NAMED_LITERAL_SLOT}(?P<adv> that has an adventure)?"
    # PAR-143: "with power 2 or less" (Alesha) rides the same slot as the mana-value cap.
    # PAR-164: "…with mana value less than or equal to ~'s power" (Sandbender Scavengers) -- the ceiling is the
    # source's own power, `TargetSpec.max_mana_value`'s existing ``"source_power"`` sentinel.
    rf"(?: with (?:mana value (?P<mv>\d+)|power (?P<pw>\d+)) or less| with mana value (?P<emv>x)(?P<mvx> or less)?"
    r"| with mana value less than or equal to (?P<mvp>~'s power)"
    # PAR-285: the strict "less than ~'s power" and the exact literal "mana value N" (RULE 202.3).
    r"| with mana value less than (?P<mvlt>~'s power)| with mana value (?P<mveq>\d+)"
    # MEC-173: the announced X of a "sacrifice ... with mana value X" cost bounds the pick strictly / by one.
    r"| with mana value (?P<mvxlt>less than x)| with mana value (?P<mvxp1>x plus 1)"
    # PAR-295: "with lesser mana value" -- strictly below the creature whose death/sacrifice fired the trigger (Havi).
    r"| with (?P<mvlesser>lesser mana value))? from "
    rf"(?P<scope>{GRAVEYARD_SCOPE_WORD}) graveyard (?P<prep>to|onto|into) "
    r"(?P<dest>the battlefield|your hand|its owner'?s hand|their hand)"
    # PAR-143: "…to the battlefield tapped [and attacking]" (RULE 110.5b / 508.4).
    r"(?P<tapped> tapped)?(?P<atk> and attacking)?"
    # "…to the battlefield with a -1/-1 counter on it." (Persist — RULE
    # 701.3 recursion plus an enters-with rider, distinct from the Persist
    # *keyword*'s in-place return). MEC-108 widened the counter to a +1/+1 or
    # RULE 122.1b keyword counter and its amount ("with a flying counter on it",
    # "with 2 +1/+1 counters on it").
        # "with an additional +1/+1 counter on it" (Prison Break) is the same counter: it adds to what the card enters with.
    rf"(?: with (?P<ewc_n>a|an|\d+)(?: additional)? (?P<ewc_kind>-1/-1|\+1/\+1|corpse|finality|{'|'.join(KEYWORD_COUNTER_KINDS)}) counters? on it)?"
    # PAR-295: "...attached to ~" / "...attached to enchanted creature" (Hakim, Magnetic Snuffler): RULE 303.4i / 301.5c.
    rf"{ATTACHED_HOST_SLOT}"
)
#: PAR-295: "return to your hand target artifact card in your graveyard with lesser mana value" (Scrap Trawler) -- the
#: destination-first word order of the same pick; `_return_from_graveyard` reads the shared group names.
_RETURN_TO_HAND_FROM_GRAVEYARD_RE = compile_clause(
    rf"return to (?P<dest>your hand) {_GRAVEYARD_OTHER}target (?:(?P<type>{GRAVEYARD_TYPE_WORD}) )?card "
    r"in (?P<scope>your) graveyard with (?P<mvlesser>lesser mana value)"
)
_PUT_FROM_GRAVEYARD_OWNER_CONTROL_RE = compile_clause(
    # PAR-288: "...card with mana value 3 or less from a graveyard..." (Bilbo, Unexpected Adventurer), RULE 202.3.
    rf"put (?P<up_to_one>{UP_TO_ONE}){_GRAVEYARD_OTHER}target (?:(?P<type>{GRAVEYARD_TYPE_WORD}) )?card"
    rf"(?: with mana value (?P<mv>\d+) or less)? from "
    rf"(?P<scope>{GRAVEYARD_SCOPE_WORD}) graveyard onto the battlefield under its owner'?s control"
)


def _stamp_graveyard_subtypes(m: re.Match[str], params: dict) -> bool:
    """PAR-285: the ``subtype`` slot -> `TargetSpec.subtype` (one word, RULE 205.3) or a ``subtype_any`` creature filter
    ("<A> or <B> card": `combat.matches_object_filter`, applied by the graveyard target branch); ``False`` when a slot
    word is not a legal subtype for the pick."""
    words = [w for w in (m.groupdict().get("subtype"), m.groupdict().get("subtype2")) if w]
    subtypes = [_graveyard_subtype(w, m.groupdict().get("type")) for w in words]
    if None in subtypes:
        return False
    if len(subtypes) == 1:
        params["subtype"] = subtypes[0]
    elif subtypes:
        params.setdefault("creature_filter", {})["subtype_any"] = subtypes
    return True


def _graveyard_subtype(word: str, type_word: Optional[str]) -> Optional[str]:
    """PAR-285: the ``subtype`` slot word of a graveyard pick -> the capitalised subtype, or ``None`` when it is not a
    subtype. A non-creature subtype (Equipment, Aura) is only a legal pick with no card-type word of its own:
    "equipment creature card" names no card (RULE 205.3)."""
    if word not in SUBTYPES or (word in NONCREATURE_SUBTYPE_WORDS and type_word):
        return None
    return word.capitalize()


#: PAR-288 (P1-F "at random"), RULE 706: "return a [type] card at random from your graveyard to your hand" -- the
#: untargeted random recursion (Charmbreaker Devils, Ghoulraiser, Haunted Fengraf). No player chooses and nothing is
#: targeted: `ReturnFromGraveyardEffect`'s ``at_random`` mode draws ``n`` distinct matching cards with the engine RNG.
#: Only the controller's own graveyard is drawn from (the effect's `_return_at_random` reads it), so only "your" is claimed.
_RETURN_AT_RANDOM_RE = compile_clause(
    rf"return {COUNT} (?:(?P<type>{GRAVEYARD_TYPE_WORD}) )?cards? at random from your graveyard "
    r"to (?P<dest>the battlefield|your hand)"
)


def _return_at_random(m: re.Match[str]) -> Optional[list[EffectSpec]]:
    kind = graveyard_target_kind(m.group("type"), "your")
    if kind is None:
        return None
    destination = "battlefield" if m.group("dest") == "the battlefield" else "hand"
    return [EffectSpec("return_from_graveyard", {
        "target_kind": kind, "destination": destination, "at_random": count_of(m.group("n")),
    })]


#: PAR-287 (the Advocate cycle), RULE 400.3: "...from an opponent's graveyard to **their** hand" -- a card always goes to
#: its owner's hand, and the owner of a card in an opponent's graveyard is that opponent, so the pronoun is only
#: unambiguous for that scope ("from a graveyard to their hand" could name the controller).
_THEIR_HAND = "their hand"


def _their_hand_is_the_owners(m: re.Match[str]) -> bool:
    return m.group("scope").startswith("an opponent")


def _return_from_graveyard_plain(m: re.Match[str]) -> Optional[list[EffectSpec]]:
    """The pick with no trigger-relative bound: "lesser mana value" needs the firing creature (`..._lesser` row)."""
    return None if m.groupdict().get("mvlesser") else _return_from_graveyard(m)


def _return_from_graveyard_lesser(m: re.Match[str]) -> Optional[list[EffectSpec]]:
    return _return_from_graveyard(m) if m.groupdict().get("mvlesser") else None


def _return_from_graveyard(m: re.Match[str]) -> Optional[list[EffectSpec]]:
    if m.groupdict().get('verb') is not None:
        expected = 'to' if m['verb'] == 'return' else ('onto' if m['dest'] == 'the battlefield' else 'into')
        if m['prep'] != expected:
            return None
    kind = graveyard_target_kind(m.groupdict().get("type"), m.group("scope"))
    if kind is None:
        return None
    dest = m.groupdict().get("dest")
    if dest == _THEIR_HAND and not _their_hand_is_the_owners(m):
        return None
    destination = "battlefield" if dest is None or dest == "the battlefield" else "hand"
    params: dict = {"target_kind": kind, "destination": destination}
    if not _stamp_graveyard_subtypes(m, params):
        return None
    if m.groupdict().get("up_to_one"):
        params["optional"] = True
    mv = m.groupdict().get("mv")
    if mv is not None:
        params["max_mana_value"] = int(mv)
    if m.groupdict().get("mvp"):
        params["max_mana_value"] = "source_power"
    if m.groupdict().get("mvlt"):
        params["max_mana_value"] = "source_power_less_than"
    if m.groupdict().get("mveq"):
        params["exact_mana_value"] = int(m.group("mveq"))
    if m.groupdict().get("mvxlt"):
        params["max_mana_value"] = "x_less_than"  # RULE 107.3: strictly below the announced X (Scrap Welder)
    if m.groupdict().get("mvlesser"):
        params["max_mana_value"] = _TRIGGER_MV_LESS_THAN  # RULE 608.2h / 113.7a: last known information
    if m.groupdict().get("mvxp1"):
        params["exact_mana_value"] = "x_plus_one"  # RULE 107.3: one above the announced X (Sidisi)
    if m.groupdict().get("pw") is not None:
        params.setdefault("creature_filter", {})["max_power"] = int(m.group("pw"))
    if m.groupdict().get("adv"):
        params.setdefault("creature_filter", {})["has_adventure"] = True  # Edgewall Inn
    if m.groupdict().get("named"):
        # RULE 201.2: an exact name match against the creating card's printed name, a fixed string.
        params.setdefault("creature_filter", {})["name"] = m.group("named")
    adj = m.groupdict().get("adj")
    if adj in ("legendary", "multicolored"):
        quality: dict = {}
        if not _stamp_graveyard_quality(adj, m.groupdict().get("adj_sub"), quality):
            return None
        params.setdefault("creature_filter", {}).update(quality)
    elif adj:
        if m.groupdict().get("adj_sub"):
            return None  # "white or black card": a colour union is not this slot
        color = resolve_color_word(adj)
        if color is None:
            return None
        params["colors"] = [color]
    if m.groupdict().get("emv") and m.groupdict().get("mvx"):
        # RULE 107.3: "mana value X or less" -- a ceiling of the announced / where-defined X (Stir the Grave,
        # Celestine, the Living Saint), not the exact-X match below.
        params["max_mana_value"] = "x"
    elif m.groupdict().get("emv"):
        params["exact_mana_value"] = "x"  # Isareth the Awakener: bound by the preceding "pay {X}"
    if m.groupdict().get("tapped") or m.groupdict().get("atk"):
        if destination != "battlefield":
            return None  # only a battlefield entry is tapped or attacking
        if m.group("tapped"):
            params["tapped"] = True
        if m.group("atk"):
            if not m.group("tapped"):
                return None  # "attacking" on its own isn't a printed spelling
            params["attacking"] = True
    if m.groupdict().get("nonleg"):
        params["exclude_legendary"] = True
    if m.groupdict().get("ewc_kind"):
        if destination != "battlefield":
            return None  # an enters-with rider is meaningless returning to hand
        params["extra_counters"] = {"kind": m.group("ewc_kind"), "count": count_of(m.group("ewc_n"))}
    if not _stamp_attach_host(m, params, destination):
        return None
    return [EffectSpec("return_from_graveyard", params)]


def _stamp_attach_host(m: re.Match[str], params: dict, destination: str) -> bool:
    """PAR-295: the "attached to <host>" tail -> ``attach_host``; ``False`` when it cannot read (hand / tapped / counters)."""
    if not m.groupdict().get("attached"):
        return True
    if destination != "battlefield" or params.get("tapped") or params.get("extra_counters"):
        return False
    params["attach_host"] = _ATTACH_HOST_PARAM[m.group("host")]
    return True


#: "return up to two target creature cards from your graveyard to your
#: hand"/"...to the battlefield" (RULE 115.1a generalized to N>=2 — Back for
#: Seconds/Dead Revels/Death's Duet/Entreat the Dead-shaped, a large real
#: family) — the plural sibling of `_RETURN_FROM_GRAVEYARD_RE`. The type
#: word itself doesn't inflect ("creature cards", not "creatures cards").
_RETURN_FROM_GRAVEYARD_MULTI_RE = compile_clause(
    rf"return {MULTI_TARGET_QUANTIFIER}{_GRAVEYARD_OTHER}target "
    rf"(?:(?P<type>{GRAVEYARD_TYPE_WORD}) |(?P<subtype>[a-z-]+) creature )?cards "
    # PAR-295 (RULE 205.3m / 601.2c): "...that share a creature type" -- a relation among the picks (Raise the Draugr).
    r"(?P<shared>that share a creature type )?"
    rf"(?:(?:each )?with mana value (?P<mv>\d+) or less |with power (?P<pw>\d+) or less |with total "
    rf"(?P<measure>mana value|power) (?P<budget>\d+) or less )?from "
    rf"(?P<scope>{GRAVEYARD_SCOPE_WORD}) graveyards? to "
    r"(?P<dest>the battlefield|your hand|their owners'? hands|their hand)"
    # PAR-285: "...to the battlefield tapped" (Vengeful Regrowth, Pull Through the Weft): RULE 110.5b, every returned card.
    r"(?P<tapped> tapped)?"
    rf"{ATTACHED_HOST_SLOT}"
)


def _return_from_graveyard_multi_target(m: re.Match[str]) -> Optional[list[EffectSpec]]:
    subtype = m.group('subtype')
    if subtype:
        if subtype not in SUBTYPES or subtype in NONCREATURE_SUBTYPE_WORDS:
            return None
    kind = graveyard_target_kind('creature' if subtype else m.group('type'), m.group('scope'))
    if kind is None:
        return None
    if m.group('dest') == _THEIR_HAND and not _their_hand_is_the_owners(m):
        return None
    destination = 'battlefield' if m.group('dest') == 'the battlefield' else 'hand'
    params: dict = {'target_kind': kind, 'destination': destination}
    if destination == 'battlefield':
        params['under_your_control'] = True
    if m.group('tapped'):
        if destination != 'battlefield':
            return None  # only a battlefield entry is tapped
        params['tapped'] = True
    if m.group('any_number'):
        params.update(count=0, any_number=True, optional=True)
    elif m.group('range_min') is not None:
        minimum, maximum = int(m.group('range_min')), int(m.group('range_max'))
        if minimum < 1 or maximum <= minimum:
            return None
        params.update(count=minimum, count_max=maximum)
    else:
        count = int(m.group('count'))
        if count < 2:
            return None
        params['count'] = count
        if m.group('up_to'):
            params['optional'] = True
    if m.group('mv') is not None:
        params['max_mana_value'] = int(m.group('mv'))
    if m.group('budget') is not None:
        params['total_mana_value_max' if m.group('measure') == 'mana value' else 'total_power_max'] = int(m.group('budget'))
    if m.group('pw') is not None:
        # RULE 208.1: a graveyard card's power is its printed power (`combat.matches_object_filter`'s ``max_power``).
        params['creature_filter'] = {'max_power': int(m.group('pw'))}
    if subtype:
        params['subtype'] = subtype.capitalize()
    if m.group('shared'):
        params['shared_creature_type'] = True
    if not _stamp_attach_host(m, params, destination):
        return None
    return [EffectSpec('return_from_graveyard', params)]


#: "return [up to] X target `<type>` cards from [scope] graveyard to your
#: hand / the battlefield" (Death Denied, Entreat the Dead, Shattered
#: Crypt, Wake the Dead, Champion of Stray Souls) — the target count is
#: the spell/ability's own announced {X} (`GameObject.x_paid`), read at
#: target-gathering time via `TargetSpec.count_selector="source_x_paid"`,
#: the same idiom March of Swirling Mist's "up to X target creatures
#: phase out" and Change of Plans already use. Always `optional`: RULE
#: 601.2c lets an announced X be 0, and "up to X" is optional anyway.
_RETURN_FROM_GRAVEYARD_X_RE = compile_clause(
    rf"return (?:up to )?x {_GRAVEYARD_OTHER}target (?:(?P<type>{GRAVEYARD_TYPE_WORD}) )?cards"
    # PAR-215: "…with mana value 2 or less" (Return to the Ranks).
    r"(?: with mana value (?P<mv>\d+) or less)? from "
    rf"(?P<scope>{GRAVEYARD_SCOPE_WORD}) graveyards? to "
    r"(?P<dest>the battlefield|your hand)"
)


def _return_from_graveyard_x(m: re.Match[str]) -> Optional[list[EffectSpec]]:
    kind = graveyard_target_kind(m.groupdict().get("type"), m.group("scope"))
    if kind is None:
        return None
    destination = "battlefield" if m.group("dest") == "the battlefield" else "hand"
    params: dict = {
        "target_kind": kind, "destination": destination,
        "count_selector": "source_x_paid", "optional": True,
    }
    if m.group("mv") is not None:
        params["max_mana_value"] = int(m.group("mv"))
    return [EffectSpec("return_from_graveyard", params)]


#: "put target [type] card from [scope] graveyard onto the battlefield
#: under your control" (Reanimate/Rise from the Grave/Virtue of Persistence)
#: — unlike the two shapes above, this one *steals* the card for the
#: activating/casting player regardless of whose graveyard it came from.
_REANIMATE_UNDER_YOUR_CONTROL_RE = compile_clause(
    rf"put (?P<up_to_one>{UP_TO_ONE}){_GRAVEYARD_OTHER}target {_GRAVEYARD_SUBTYPE_SLOT}"
    rf"(?:(?P<type>{GRAVEYARD_TYPE_WORD}) )?card from "
    # PAR-152: "…from **defending player's** graveyard" (Chorale of the Void) — the attacked player's, read off the
    # firing attack event (`defending_graveyard_*` target kinds).
    rf"(?P<scope>{GRAVEYARD_SCOPE_WORD}|defending player'?s|that player'?s) graveyard onto the battlefield(?P<tapped_pre> tapped)? under your control"
    # PAR-152: "…under your control **tapped and attacking**" (RULE 508.4 — Chorale of the Void).
    r"(?P<tapped> tapped)?(?P<atk> and attacking)?"
    # PAR-342 (Shark Shredder): the entry is a second sentence, "It enters tapped and attacking that player." (RULE 508.4:
    # the creature is put onto the battlefield attacking, never declared as an attacker; "that player" is the player the
    # damage was dealt to, the one the attacker was attacking).
    r"(?P<atk_sentence>\.\s+it enters tapped and attacking that player)?"
    # PAR-139: "…with a corpse counter on it" (From the Catacombs) — a named enters-with counter.
    # PAR-148: "…with a finality counter on it" (RULE 122.1h; Coalstoke Gearhulk, Grim Reaper's Scythe).
    r"(?: with (?P<ewc_n>a|an|\d+) (?P<ewc_kind>corpse|finality) counters? on it)?"
)


def _reanimate_under_your_control(m: re.Match[str]) -> Optional[list[EffectSpec]]:
    kind = graveyard_target_kind(m.groupdict().get("type"), m.group("scope"))
    if kind is None:
        return None
    params: dict = {"target_kind": kind, "destination": "battlefield", "under_your_control": True}
    if not _stamp_graveyard_subtypes(m, params):
        return None
    if m.groupdict().get("atk") and not m.groupdict().get("tapped") and not m.group("tapped_pre"):
        return None  # "attacking" on its own isn't a printed spelling
    # RULE 110.5b: "onto the battlefield tapped under your control" (Demon of Dark Schemes) enters tapped too.
    if m.groupdict().get("tapped") or m.group("tapped_pre") or m.groupdict().get("atk_sentence"):
        params["tapped"] = True
    if m.groupdict().get("atk") or m.groupdict().get("atk_sentence"):
        params["attacking"] = True
    if m.groupdict().get("ewc_kind"):
        params["extra_counters"] = {"kind": m.group("ewc_kind"), "count": count_of(m.group("ewc_n"))}
    if m.groupdict().get("up_to_one"):
        params["optional"] = True
    return [EffectSpec("return_from_graveyard", params)]


#: PAR-152 (Thunderkin Awakener): "choose target `<subtype>` creature card in your graveyard with toughness less than
#: ~'s toughness. Return that card to the battlefield tapped and attacking." — the "choose" announces the target
#: (RULE 115), the return acts on it; one `return_from_graveyard` whose target carries the subtype and relative
#: toughness filter (`combat.matches_object_filter`'s ``toughness_vs_reference`` — the source is the reference).
_CHOOSE_GRAVEYARD_RETURN_RE = compile_clause(
    r"choose target (?:(?P<sub>[a-z-]+) )?creature card in your graveyard"
    rf"(?P<tl> with toughness less than {re.escape(SELF)}'?s toughness)?\. "
    r"return that card to the battlefield(?P<tapped> tapped)?(?P<atk> and attacking)?"
)


def _choose_graveyard_return(m: re.Match[str]) -> Optional[list[EffectSpec]]:
    if m.group("atk") and not m.group("tapped"):
        return None
    creature_filter: dict = {}
    if m.group("sub"):

        sub = m.group("sub").lower()
        if sub not in SUBTYPES or sub in NONCREATURE_SUBTYPE_WORDS:
            return None
        creature_filter["subtype"] = sub.capitalize()
    if m.group("tl"):
        creature_filter["toughness_vs_reference"] = "less"
    params: dict = {"target_kind": "graveyard_creature", "destination": "battlefield"}
    if creature_filter:
        params["creature_filter"] = creature_filter
    if m.group("tapped"):
        params["tapped"] = True
    if m.group("atk"):
        params["attacking"] = True
    return [EffectSpec("return_from_graveyard", params)]


#: "Put one, two, or three target creature cards from graveyards onto the
#: battlefield under your control. Each of them enters with an additional
#: -1/-1 counter on it." (Aberrant Return) — an enumerated RULE 601.2c
#: target-count range ("1, 2, or 3" → min 1, `count_max` 3) folded into the
#: same `return_from_graveyard` effect the singular reanimate row emits,
#: plus the whole-body enters-with rider (`ReturnFromGraveyardEffect.
#: extra_counters`, applied per returned card). Matched as one two-sentence
#: clause (`parse_effect_body` tries the whole body first) since the rider
#: has no standalone handler.
_REANIMATE_MULTI_UNDER_YOUR_CONTROL_RE = compile_clause(
    r"put (?P<lo>\d+), (?:\d+, )*or (?P<hi>\d+) target "
    rf"(?:(?P<type>{GRAVEYARD_TYPE_WORD}) )?cards from graveyards "
    r"onto the battlefield under your control"
    r"(?:\. (?:each of them|they) enters? with an additional "
    r"(?P<ck>-1/-1|\+1/\+1) counter on it)?"
)


def _reanimate_multi_under_your_control(m: re.Match[str]) -> Optional[list[EffectSpec]]:
    kind = graveyard_target_kind(m.groupdict().get("type"), "a")  # "from graveyards" = any
    if kind is None:
        return None
    lo, hi = int(m.group("lo")), int(m.group("hi"))
    if lo < 1 or hi <= lo:
        return None
    params: dict = {
        "target_kind": kind, "destination": "battlefield", "under_your_control": True,
        "count": lo, "count_max": hi,
    }
    if m.groupdict().get("ck"):
        params["extra_counters"] = {"kind": m.group("ck"), "count": 1}
    return [EffectSpec("return_from_graveyard", params)]


#: PAR-15's "any number of" siblings of the two shapes above — always "your
#: own graveyard" on every real card using either ("put ... on top of your
#: library": Bone Harvest/Footbottom Feast/Forever Young/Gravepurge; "shuffle
#: ... into your library": Piper's Melody/Renewing Touch/Perpetual Timepiece/
#: The Bath Song), so unlike `_RETURN_FROM_GRAVEYARD_RE` neither needs the
#: full opponent/any-graveyard scope vocabulary. The shuffle shape is
#: modeled as "put on the bottom, then shuffle" — see `ReturnFromGraveyard
#: Effect.shuffle_after` — since the position `library_bottom` gives it is
#: immediately randomized away by the shuffle, matching "shuffled into your
#: library" exactly.
_RETURN_FROM_GRAVEYARD_TOP_ANY_RE = compile_clause(
    rf"put any number of target (?:(?P<type>{GRAVEYARD_TYPE_WORD}) )?cards from "
    r"your graveyard on top of your library"
)
_RETURN_FROM_GRAVEYARD_SHUFFLE_ANY_RE = compile_clause(
    rf"shuffle any number of target (?:(?P<type>{GRAVEYARD_TYPE_WORD}) )?cards from "
    r"your graveyard into your library"
)


#: PAR-292 (RULE 701.24a, 115.1a): "[you may] shuffle up to N target `<type>` cards from your graveyard into your
#: library" (Put Away, Wand of Vertebrae, Tamiyo Meets the Story Circle): the "up to N" sibling of the "any number" row
#: above, a bounded optional pick put on the bottom and shuffled in.
_RETURN_FROM_GRAVEYARD_SHUFFLE_UP_TO_RE = compile_clause(
    rf"(?:you may )?shuffle up to (?P<n>\d+) target (?:(?P<type>{GRAVEYARD_TYPE_WORD}) )?cards? from "
    r"your graveyard into your library"
)


def _return_from_graveyard_shuffle_up_to(m: re.Match[str]) -> Optional[list[EffectSpec]]:
    kind = graveyard_target_kind(m.groupdict().get("type"), "your")
    if kind is None:
        return None
    return [EffectSpec("return_from_graveyard", {
        "target_kind": kind, "destination": "library_bottom", "shuffle_after": True,
        "count": int(m.group("n")), "optional": True,
    })]


def _return_from_graveyard_top_any(m: re.Match[str]) -> Optional[list[EffectSpec]]:
    kind = graveyard_target_kind(m.groupdict().get("type"), "your")
    if kind is None:
        return None
    return [EffectSpec("return_from_graveyard", {
        "target_kind": kind, "destination": "library_top",
        "count": ANY_NUMBER_TARGET_CAP, "optional": True,
    })]


def _return_from_graveyard_shuffle_any(m: re.Match[str]) -> Optional[list[EffectSpec]]:
    kind = graveyard_target_kind(m.groupdict().get("type"), "your")
    if kind is None:
        return None
    return [EffectSpec("return_from_graveyard", {
        "target_kind": kind, "destination": "library_bottom", "shuffle_after": True,
        "count": ANY_NUMBER_TARGET_CAP, "optional": True,
    })]


#: PAR-162: "put [up to one] target `<type>` card from `<scope>` graveyard on top of your / its owner's library"
#: (Reclaim, Golgari Thug, Haunted Crossroads, Dead Reckoning's first half), its "up to N target cards" plural
#: (Reinforcements) and the untargeted pick ("you may put a land card from your graveyard on top of your library" —
#: Glowspore Shaman, Halo-Charged Skaab). All ride `return_from_graveyard`'s ``library_top`` destination
#: (RULE 401.3 puts the card on top; RULE 400.7 makes it a new object; RULE 608.2b drops a target that left).
#: "your library" only follows "your graveyard" (the card is yours), "its owner's library" any other scope.
_GRAVEYARD_TO_TOP = (
    r"(?P<scope>{scope}) graveyard on top of (?:(?P<yours>your)|its owner'?s) library"
)
_PUT_GRAVEYARD_CARD_TOP_RE = compile_clause(
    rf"put (?P<up_to_one>{UP_TO_ONE}){_GRAVEYARD_OTHER}target (?:(?P<type>{GRAVEYARD_TYPE_WORD}) )?card from "
    + _GRAVEYARD_TO_TOP.format(scope=GRAVEYARD_SCOPE_WORD)
)
_PUT_GRAVEYARD_CARDS_TOP_RE = compile_clause(
    rf"put (?P<up_to>up to )?(?P<count>\d+) {_GRAVEYARD_OTHER}target (?:(?P<type>{GRAVEYARD_TYPE_WORD}) )?cards from "
    + _GRAVEYARD_TO_TOP.format(scope=GRAVEYARD_SCOPE_WORD)
)
_PUT_GRAVEYARD_PICK_TOP_RE = compile_clause(
    rf"(?P<may>you may )?put an? (?:(?P<type>{GRAVEYARD_TYPE_WORD}) )?card from "
    + _GRAVEYARD_TO_TOP.format(scope=GRAVEYARD_SCOPE_WORD)
)


def _graveyard_top_kind(m: re.Match[str]) -> Optional[str]:
    """The graveyard target kind, or ``None`` when the library possessive contradicts the graveyard's scope."""
    if bool(m.group("yours")) != (m.group("scope").strip().lower() == "your"):
        return None
    return graveyard_target_kind(m.groupdict().get("type"), m.group("scope"))


def _put_graveyard_card_top(m: re.Match[str]) -> Optional[list[EffectSpec]]:
    kind = _graveyard_top_kind(m)
    if kind is None:
        return None
    params: dict = {"target_kind": kind, "destination": "library_top"}
    if m.groupdict().get("up_to_one"):
        params["optional"] = True
    return [EffectSpec("return_from_graveyard", params)]


def _put_graveyard_cards_top(m: re.Match[str]) -> Optional[list[EffectSpec]]:
    kind = _graveyard_top_kind(m)
    count = int(m.group("count"))
    if kind is None or count < 2:
        return None
    params: dict = {"target_kind": kind, "destination": "library_top", "count": count}
    if m.group("up_to"):
        params["optional"] = True
    return [EffectSpec("return_from_graveyard", params)]


def _put_graveyard_pick_top(m: re.Match[str]) -> Optional[list[EffectSpec]]:
    kind = _graveyard_top_kind(m)
    if kind is None:
        return None
    params: dict = {"target_kind": kind, "destination": "library_top", "pick": True}
    if m.group("may"):
        params["optional"] = True
    return [EffectSpec("return_from_graveyard", params)]


#: "Target player shuffles up to N target cards from their graveyard into
#: their library." (PAR-86 — Dwell on the Past/Krosan Reclamation).  This
#: has two linked choices: the player target identifies the graveyard and
#: the controller then chooses its cards, represented by the existing
#: Quandrix Command effect rather than independent card TargetSpecs.
#: PAR-292 M27 widens the quantity ("any number of": Loaming Shaman) and adds the untargeted "you shuffle up to N cards
#: from your graveyard into your library" (Stream of Thought), the controller choosing from their own graveyard.
_SHUFFLE_TARGET_GRAVEYARD_CARDS_RE = compile_clause(
    r"(?:target player shuffles (?:up to (?P<n>\d+)|(?P<any>any number of)) target cards from their graveyard into their library"
    r"|you shuffle up to (?P<own_n>\d+) cards from your graveyard into your library)"
)


def _shuffle_target_graveyard_cards(m: re.Match[str]) -> list[EffectSpec]:
    if m.group("own_n"):
        return [EffectSpec("shuffle_target_graveyard_cards_into_library", {"count_max": int(m.group("own_n")), "own": True})]
    if m.group("any"):
        return [EffectSpec("shuffle_target_graveyard_cards_into_library", {"any_number": True})]
    return [EffectSpec("shuffle_target_graveyard_cards_into_library", {
        "count_max": int(m.group("n")),
    })]


#: Living Death family — "[each player returns / you return / return] all
#: [or each] creature card[s] from [their / your / its owner's] graveyard
#: to the battlefield [or their/your hand]". A mass, untargeted recursion
#: over every matching graveyard card (`ReturnFromGraveyardEffect.players`
#: = ``"you"`` / ``"each_player"``). Deliberately only the plain creature-
#: card shape both branches of a will-of-the-council vote and the classic
#: reanimation sweeps use — Magister of Worth (its grace branch), Empty
#: the Catacombs, Storm of Souls, Finale of Eternity. Riders on the
#: returned cards (a -1/-1 counter, "each is a 1/1 Spirit") stay
#: fail-closed.
#: PAR-143 widened the type word from "creature" to the graveyard type vocabulary ("return all land
#: cards from your graveyard to the battlefield tapped", Aftermath Analyst, Lumra) and added the
#: tapped entry; `ReturnFromGraveyardEffect` filters by the kind's own type predicate.
_MASS_RETURN_GRAVEYARD_RE = compile_clause(
    r"(?:(?P<each>each player returns)|you return|return) "
    # PAR-203: an optional creature subtype ("all Elf creature cards", a chosen creature type read as a literal).
    # PAR-270: a union of creature types ("all other Klingon and Warrior creature cards", RULE 205.3m) and the "other"
    # that leaves the just-sacrificed card out (RULE 109.1, The Promise of Kahless).
    rf"(?:all|each) (?P<other>other )?(?:(?P<sub>[a-z]+(?:(?:, (?:and |or )?| and/or | and | or )[a-z]+)*) )??"
    rf"(?:(?P<type>{GRAVEYARD_TYPE_WORD}) )?cards?"
    # PAR-215: "…with mana value 2 or less" / "…with mana value X or less" (Raise the Past, Ascend from Avernus).
    r"(?: with (?:mana value (?:(?P<mv>\d+)|(?P<mvx>x))|power (?P<pw>\d+)) or less)? from "
    r"(?:their|your|its owner'?s|(?P<all>all)) graveyards? to "
    r"(?P<dest>the battlefield|their hand|your hand)(?P<tapped> tapped)?"
    # "…from all graveyards to the battlefield under their owners' control" (Open the Vaults): every player's own cards.
    r"(?P<owners> under their owners'? control)?"
)


def _mass_return_graveyard(m: re.Match[str]) -> Optional[list[EffectSpec]]:
    dest = m.group("dest")
    kind = graveyard_target_kind(m.groupdict().get("type"), "your")
    if kind is None or (m.group("tapped") and dest != "the battlefield"):
        return None
    params: dict = {
        "target_kind": kind,
        "destination": "battlefield" if dest == "the battlefield" else "hand",
        "players": "each_player" if m.group("each") or m.group("all") else "you",
    }
    if m.group("sub"):
        subtypes = re.split(r", (?:and |or )?| and/or | and | or ", m.group("sub"))
        if any(sub not in SUBTYPES for sub in subtypes):
            return None  # a word that is no subtype ("all damaged cards") must not read as one
        if len(subtypes) > 1:
            params["subtype_any"] = subtypes
        else:
            params["subtype"] = subtypes[0]
    if m.group("other"):
        params["exclude_sacrificed"] = True
    if m.group("owners") and not m.group("all"):
        return None
    if m.group("all") and not m.group("owners"):
        return None  # "all graveyards" without "under their owners' control" would be under the caster's
    if m.group("tapped"):
        params["tapped"] = True
    if m.group("mv") is not None:
        params["max_mana_value"] = int(m.group("mv"))
    elif m.group("mvx"):
        params["max_mana_value"] = "x"
    if m.group("pw") is not None:
        params["creature_filter"] = {"max_power": int(m.group("pw"))}
    return [EffectSpec("return_from_graveyard", params)]


#: PAR-295 (RULE 115.1, 601.2c): "return [up to one] target <type> card and [up to one] target <type> card from your graveyard
#: to your hand" (Pull from the Deep, Crop Sigil, Restoration Specialist): two independent graveyard picks, one
#: `return_from_graveyard` per pick (each its own target group), the shared destination on both.
_RETURN_GRAVEYARD_PAIR_RE = compile_clause(
    rf"return (?P<up1>{UP_TO_ONE})target (?P<t1>{GRAVEYARD_TYPE_WORD}) card and (?P<up2>{UP_TO_ONE})target "
    rf"(?P<t2>{GRAVEYARD_TYPE_WORD}) card from your graveyard to (?P<dest>your hand|the battlefield)"
)


def _return_graveyard_pair(m: re.Match[str]) -> Optional[list[EffectSpec]]:
    destination = "battlefield" if m.group("dest") == "the battlefield" else "hand"
    specs = []
    for type_key, up_key in (("t1", "up1"), ("t2", "up2")):
        kind = graveyard_target_kind(m.group(type_key), "your")
        if kind is None:
            return None
        params: dict = {"target_kind": kind, "destination": destination}
        if m.group(up_key):
            params["optional"] = True
        specs.append(EffectSpec("return_from_graveyard", params))
    return specs


#: PAR-295 (RULE 400.7, 603.6c): "return to your hand all creature cards in your graveyard that were put there from the
#: battlefield this turn" (Gleancrawler, No Rest for the Wicked, Twilight Shepherd), "...to the battlefield [tapped] all
#: artifact, creature, enchantment, and land cards in your graveyard that were put there from the battlefield this turn"
#: (Gerrard's Hourglass Pendant, Faith's Reward), "...from anywhere this turn" (Garna) and Fell Shepherd's "that were put
#: into your graveyard from the battlefield this turn". The mass mode of `return_from_graveyard` with the arrival filter
#: `combat`'s ``arrived_in_graveyard_this_turn`` (the turn's PUT_INTO_GRAVEYARD events, newest visit of the card only).
_MASS_RETURN_ARRIVED_RE = compile_clause(
    r"return to (?P<dest>your hand|the battlefield)(?P<tapped> tapped)? all "
    rf"(?:(?P<type>{GRAVEYARD_TYPE_WORD}) )?cards "
    r"(?:in your graveyard that were put there from (?P<from>the battlefield|anywhere)"
    r"|that were put into your graveyard from (?P<from2>the battlefield)) this turn"
)


def _mass_return_arrived(m: re.Match[str]) -> Optional[list[EffectSpec]]:
    kind = graveyard_target_kind(m.group("type"), "your")
    if kind is None or (m.group("tapped") and m.group("dest") != "the battlefield"):
        return None
    origin = m.group("from") or m.group("from2")
    params: dict = {
        "target_kind": kind,
        "destination": "battlefield" if m.group("dest") == "the battlefield" else "hand",
        "players": "you",
        "creature_filter": {"arrived_in_graveyard_this_turn": "battlefield" if origin == "the battlefield" else ARRIVAL_ANYWHERE},
    }
    if m.group("tapped"):
        params["tapped"] = True
    return [EffectSpec("return_from_graveyard", params)]


#: PAR-244 (Liliana's Talent, Rise of the Dark Realms): "Put all creature cards from all graveyards onto the
#: battlefield under your control." The Living Death sweep over every graveyard, but every card enters under the
#: ability's controller (RULE 110.2) rather than its owner -- `return_from_graveyard`'s ``under_your_control``.
#: Creature cards only: the one shape whose entry behaviour is exercised.
_PUT_ALL_CREATURES_ALL_GRAVEYARDS_RE = compile_clause(
    r"put all creature cards from all graveyards onto the battlefield under your control"
)


def _put_all_creatures_all_graveyards(m: re.Match[str]) -> list[EffectSpec]:
    return [EffectSpec("return_from_graveyard", {
        "players": "each_player", "destination": "battlefield", "under_your_control": True,
    })]


#: PAR-203: "Shuffle all `<subtype>` `<type>` cards from your graveyard into your library." (Elvish Soultiller, a chosen
#: creature type) -- the mass mode of `return_from_graveyard` with the cards put into the library and the library
#: shuffled (RULE 701.24); the same untargeted whole-graveyard sweep `_MASS_RETURN_GRAVEYARD_RE` describes.
_SHUFFLE_GRAVEYARD_CARDS_RE = compile_clause(
    rf"shuffle (?:all|each) (?:(?P<sub>[a-z]+) )??(?:(?P<type>{GRAVEYARD_TYPE_WORD}) )?cards? "
    r"from your graveyard into your library"
)


def _shuffle_graveyard_cards(m: re.Match[str]) -> Optional[list[EffectSpec]]:
    kind = graveyard_target_kind(m.groupdict().get("type"), "your")
    if kind is None:
        return None
    params: dict = {
        "target_kind": kind, "destination": "library_top", "players": "you", "shuffle_after": True,
    }
    if m.group("sub"):
        if m.group("sub") not in SUBTYPES:
            return None
        params["subtype"] = m.group("sub")
    return [EffectSpec("return_from_graveyard", params)]


#: PAR-143: "[you may] return a `<type>` card [with mana value N or less] from your graveyard to the
#: battlefield [tapped] / your hand" and "put a `<type>` card from a graveyard onto the battlefield
#: [tapped] under your control" (Blossoming Tortoise, Deeproot Wayfinder, Soul of Windgrace) — the
#: untargeted pick: no "target", so the controller chooses at resolution (`ReturnFromGraveyardEffect.pick`).
_RETURN_PICK_FROM_GRAVEYARD_RE = compile_clause(
    r"(?P<may>you may )?(?:"
    rf"return (?:an? (?:(?P<type>{GRAVEYARD_TYPE_WORD}) )?card{_NAMED_LITERAL_SLOT}"
    rf"(?: with mana value (?P<mv>\d+) or less)?"
    # PAR-336 (RULE 107.1 / 201.2 / 202.3): the untargeted group picks -- "any number of <type> cards with different
    # names" (Eerie Ultimatum), "up to two <type> cards with total mana value 4 or less" (Lively Dirge).
    rf"|(?P<group>any number of|up to (?P<up_to_n>\d+)) (?:(?P<gtype>{GRAVEYARD_TYPE_WORD}) )?cards"
    rf"(?: with (?:(?P<diff>different names)|total mana value (?P<budget>\d+) or less))?)"
    rf" from (?P<scope>{GRAVEYARD_SCOPE_WORD}) graveyard to "
    r"(?P<dest>the battlefield|your hand)(?P<tapped> tapped)?"
    # RULE 614.1c: "…to the battlefield with a +1/+1 counter on it" — the counters follow the picked card.
    rf"(?: with (?P<ewc_n>a|an|\d+|x)(?: additional)? (?P<ewc_kind>-1/-1|\+1/\+1|{'|'.join(KEYWORD_COUNTER_KINDS)}) counters? on it)?"
    r"|"
    rf"put an? (?:(?P<type2>{GRAVEYARD_TYPE_WORD}) )?card from (?P<scope2>{GRAVEYARD_SCOPE_WORD}) graveyard "
    r"onto the battlefield(?P<tapped2> tapped)? under your control)"
)


def _return_pick_from_graveyard(m: re.Match[str]) -> Optional[list[EffectSpec]]:
    groups = m.groupdict()
    put = groups.get("scope2") is not None
    kind = graveyard_target_kind(
        groups["type2"] if put else groups.get("type") or groups.get("gtype"), groups["scope2"] if put else groups["scope"],
    )
    if kind is None:
        return None
    destination = "battlefield" if put or groups["dest"] == "the battlefield" else "hand"
    tapped = bool(groups.get("tapped2") if put else groups.get("tapped"))
    if tapped and destination != "battlefield":
        return None
    params: dict = {"target_kind": kind, "destination": destination, "pick": True}
    if groups.get("may"):
        params["optional"] = True
    if tapped:
        params["tapped"] = True
    if put:
        params["under_your_control"] = True
    if groups.get("mv") is not None:
        params["max_mana_value"] = int(groups["mv"])
    if groups.get("group"):
        if destination != "battlefield" or put or groups.get("ewc_kind"):
            return None
        if groups.get("up_to_n"):
            if int(groups["up_to_n"]) < 2 or not groups.get("budget"):
                return None
            params.update(count=int(groups["up_to_n"]), optional=True)
        else:
            if not groups.get("diff"):
                return None
            params.update(any_number=True, optional=True)
        if groups.get("diff"):
            params["distinct_names"] = True
        if groups.get("budget"):
            params["total_mana_value_max"] = int(groups["budget"])
    if groups.get("named"):
        params["creature_filter"] = {"name": groups["named"]}  # RULE 201.2/201.5: exact creating-card name
    if groups.get("ewc_kind"):
        if destination != "battlefield":
            return None
        # The counters belong to the card the controller picked, so they ride its pick (`then_effects` run on it).
        params["then_effects"] = [{"type": "add_counters", "params": {
            "count": count_or_x_of(groups["ewc_n"]), "kind": groups["ewc_kind"], "previous_subject": True,
        }}]
    return [EffectSpec("return_from_graveyard", params)]


#: "exile [up to one] target [type] card from [scope] graveyard" (RULE
#: 701.5a) — the Deathrite Shaman/Scavenging Ooze/Lion Sash graveyard-hate
#: family; almost always "a graveyard" in practice, but the same scope
#: vocabulary applies. The `UP_TO_ONE` prefix (RULE 115.1a — PAR-18's own
#: "exile up to 1 target creature card from a graveyard[. create a token
#: that's a copy of that card]" antecedent, Ardyn/Anikthea-shaped) reuses
#: `_optional_param`/`target_is_optional` the same way every other
#: `{TARGET}`-bearing handler does, even though this clause hand-rolls its
#: own "target" grammar instead of embedding `TARGET` (the graveyard scope/
#: type vocabulary predates that macro and has its own word lists).
#: The determiner is ``target`` for the RULE 115 form (Deathrite Shaman) or a
#: bare ``a``/``an`` for the untargeted reanimator-cycle antecedent ("you may
#: exile a creature card from your graveyard. Create a token that's a copy of
#: that card." — God-Pharaoh's Gift/Séance); both resolve to the same
#: `graveyard_*` `EffectSpec`, the "target" nuance (redirect/"can't be
#: targeted") being immaterial for a graveyard-card pick this grammar models.
_EXILE_FROM_GRAVEYARD_RE = compile_clause(
    rf"exile (?P<up_to_one>{UP_TO_ONE})(?:target |an? )"
    rf"(?:(?:(?P<colors>{_COLOR_WORD_LIST_INNER})|(?P<color1>{COLOR_WORD_ALT})) )?"
    # PAR-285: a supertype / multicolour quality ("target legendary or Rat card", "target multicolored card"); the
    # "legendary creature card" type word keeps its own `legendary_creature` kind.
    rf"(?:(?!legendary creature\b)(?P<qual>legendary|multicolored)(?: or (?P<qual_sub>[a-z-]+))? )?"
    # PAR-153: a creature-subtype adjective ("target Assassin creature card", Altaïr Ibn-La'Ahad).
    r"(?:(?!legendary\b)(?P<sub>[a-z-]+) (?=creature card))?"
    rf"(?:(?P<type>{GRAVEYARD_TYPE_WORD}) )?card(?P<cycling> with a cycling ability)?"
    # PAR-153: "…creature card **with lesser power** from your graveyard" (Gyrus) — less than the source's power.
    rf"(?P<lesser> with lesser power)?{_GRAVEYARD_MANA_VALUE_SLOT} from "
    # PAR-281: "that player's graveyard" -- the player a damage/attack trigger names (`that_player_graveyard_*`).
    rf"(?P<scope>{GRAVEYARD_SCOPE_WORD}|that player'?s) graveyard"
    # PAR-153: "…from your graveyard **with a memory counter on it**" — the card is exiled carrying it.
    r"(?: with an? (?P<ckind>[a-z]+) counter on it)?"
)


def _stamp_graveyard_mana_value(m: re.Match[str], params: dict) -> None:
    """PAR-285: `_GRAVEYARD_MANA_VALUE_SLOT` -> `TargetSpec.max_mana_value` / ``exact_mana_value`` (RULE 202.3). X is the
    announced {X} (RULE 107.3) as the existing ``"x"`` sentinel; the source-power forms are the `targeting` sentinels."""
    groups = m.groupdict()
    if groups.get("exile_mv"):
        params["max_mana_value"] = int(m.group("exile_mv"))
    elif groups.get("mv_exact"):
        params["exact_mana_value"] = int(m.group("mv_exact"))
    elif groups.get("mv_x"):
        params["max_mana_value" if groups.get("mv_x_le") else "exact_mana_value"] = "x"
    elif groups.get("mv_power"):
        params["max_mana_value"] = "source_power"
    elif groups.get("mv_power_lt"):
        params["max_mana_value"] = "source_power_less_than"


def _stamp_graveyard_quality(qual: Optional[str], other: Optional[str], creature_filter: dict) -> bool:
    """PAR-285: the ``qual`` slot -> a `combat.matches_object_filter` key on the graveyard pick (RULE 205.4a supertype,
    RULE 105.2c multicolored): "legendary", "multicolored", or the union "legendary or <subtype>" (Nashi, Moon's Legacy)
    as an ``any_of``. ``False`` when the union's second word is not a subtype."""
    if qual is None:
        return True
    if qual == "multicolored":
        creature_filter["multicolored"] = True
        return other is None
    if other is None:
        creature_filter["legendary"] = True
        return True
    if other not in SUBTYPES:
        return False
    creature_filter["any_of"] = [{"legendary": True}, {"subtype": other.capitalize()}]
    return True


def _exile_from_graveyard(m: re.Match[str]) -> Optional[list[EffectSpec]]:
    kind = graveyard_target_kind(m.groupdict().get("type"), m.group("scope"))
    if kind is None:
        return None
    if m.groupdict().get("cycling"):
        # PAR-163 (Rooting Moloch): "card with a cycling ability" -- only the untyped card pool carries that filter.
        if m.groupdict().get("type"):
            return None
        kind = kind.removesuffix("_card") + "_card_with_cycling"
    params: dict = {"target_kind": kind, **optional_param(m)}
    #: "exile target red, white, or black creature card from your graveyard"
    #: (Offspring's Revenge) — `TargetSpec.colors`' OR narrowing on a
    #: graveyard-card target, the N-colour sibling of `_exile_target_two_color`.
    colors = _color_word_list(m.groupdict().get("colors"))
    if colors:
        params["colors"] = colors
    elif m.groupdict().get("colors"):
        return None  # a colour list we couldn't resolve — fail closed
    elif m.groupdict().get("color1"):
        params["colors"] = [resolve_color_word(m.group("color1"))]  # RULE 105.1: "target black card"
    _stamp_graveyard_mana_value(m, params)
    creature_filter: dict = {}
    if not _stamp_graveyard_quality(m.groupdict().get("qual"), m.groupdict().get("qual_sub"), creature_filter):
        return None
    if m.groupdict().get("sub"):

        sub = m.group("sub").lower()
        if sub not in SUBTYPES or sub in NONCREATURE_SUBTYPE_WORDS or m.groupdict().get("type") != "creature":
            return None
        creature_filter["subtype"] = sub.capitalize()
    if m.groupdict().get("lesser"):
        if m.groupdict().get("type") != "creature":
            return None  # only a creature card has the power to compare
        creature_filter["power_vs_reference"] = "less"
    if creature_filter:
        params["creature_filter"] = creature_filter
    if m.groupdict().get("ckind"):
        params["exile_counters"] = {m.group("ckind").lower(): 1}
    return [EffectSpec("exile", params)]


#: "Exile N cards from your graveyard." is a mandatory resolve-time choice,
#: distinct from the targeted one-card grammar above. Number words have
#: already been converted to digits by oracle normalization.
_EXILE_OWN_GRAVEYARD_CARDS_RE = compile_clause(
    r"exile (?P<count>\d+) cards? from your graveyard"
)


def _exile_own_graveyard_cards(m: re.Match[str]) -> list[EffectSpec]:
    return [EffectSpec("exile_own_graveyard_cards", {"count": int(m.group("count"))})]


#: "exile target player's graveyard." (Bojuka Bog) / "exile all cards from
#: target player's graveyard." (Tormod's Crypt) — a whole *graveyard*
#: targeted by player, not a single card from one (`_EXILE_FROM_GRAVEYARD_RE`
#: above) — the two phrasings are the same effect, so one builder claims both.
#: PAR-285: "exile all `<type>` cards from target player's graveyard" (Shadow of the Enemy, Necromancer's Covenant) narrows
#: it to one card type (`ExileTargetGraveyardEffect.card_type`, read as `Card.is_<type>`).
_EXILE_TARGET_GRAVEYARD_RE = compile_clause(
    r"exile (?:all (?:(?P<type>creature|land|artifact|enchantment|planeswalker) )?cards from )?target player'?s graveyard"
)


def _exile_target_graveyard(m: re.Match[str]) -> Optional[list[EffectSpec]]:
    params: dict = {"target_kind": "player"}
    if m.group("type"):
        params["card_type"] = m.group("type")
    return [EffectSpec("exile_target_graveyard", params)]


def _exile_with_counters(m: re.Match[str], reading: ClauseReading) -> Optional[list[EffectSpec]]:
    # RULE 122.2: counters are placed on the new exile object, after the zone move.
    specs = parse_effect_body('exile ' + m['head_object'], reading=reading)
    if not specs:
        return None
    counters = {m['kind']: count_of(m['n'])}

    def decorate(entry):
        params = dict(entry.get('params', {}))
        if entry['type'] == 'choose_targets':
            return entry  # retain the shared operand's announcement and its complete filter
        if entry['type'] == 'exile' and not params.get('exile_counters'):
            params['exile_counters'] = counters
        elif entry['type'] in ('seq', 'for_each', 'trigger_subject_referent'):
            children = [decorate(e) for e in params.get('effects', [])]
            if not children or any(e is None for e in children):
                return None
            params['effects'] = children
        else:
            return None
        return {**entry, 'params': params}

    decorated = [decorate(s.to_dict()) for s in specs]
    if any(e is None for e in decorated):
        return None
    return [EffectSpec(e['type'], e['params'], condition=e.get('condition')) for e in decorated]


def _exile_all_graveyards(m: re.Match[str]) -> list[EffectSpec]:
    """RULE 406.2 / 701.13a: mass exile, untargeted. "all creature cards from your graveyard" (Zombie Mob,
    Yggdrasil, Rebirth Engine) narrows to the controller's own graveyard and the creature card type. RULE 607.2a: the exiled cards are
    "exiled with" the source (Yggdrasil's later "a creature card exiled with ~")."""
    text = m[0]
    if "opponent" in text:
        return [EffectSpec('exile_all_graveyards', {'opponents_only': True})]
    if "your graveyard" in text:
        return [EffectSpec('exile_all_graveyards', {'controller_only': True, 'card_type': 'creature', 'track_exiled_with': True})]
    return [EffectSpec('exile_all_graveyards', {})]


_EXILE_TRIGGER_CONTROLLER_GRAVEYARD_RE = compile_clause(
    r"exile (?:all cards from )?(?:its|(?:that|the) (?:creature|permanent)'?s) controller'?s graveyard"
)


def _exile_trigger_controller_graveyard(m: re.Match[str]) -> list[EffectSpec]:
    return [EffectSpec("exile_target_graveyard", {"player_from_trigger_event": True})]


#: "exile all creatures with power 5 or greater until ~ leaves the battlefield." / "exile each nonland permanent with mana
#: value 2 or less until ~ leaves …" (Aligned Hedron Network, Consulate Crackdown, Temporary Lockdown): the plain mass
#: exile, read by the shared "exile all/each" rows, with the linked-return flags the targeted form carries.
_EXILE_ALL_UNTIL_LEAVES_RE = compile_clause(r"(?P<head>exile (?:all|each) .+?) until ~ leaves the battlefield")


def _exile_all_until_leaves(m: re.Match[str]) -> Optional[list[EffectSpec]]:
    specs = match_clause(m.group("head"))
    if not specs or len(specs) != 1 or specs[0].type != "exile":
        return None
    params = specs[0].params
    if params.get("selector") is None and params.get("group") is None:
        return None  # only the untargeted mass exile has a linked set to return
    return [EffectSpec("exile", {**params, "until_source_leaves": True})]


#: "…tap up to 2 target creatures. Put a stun counter on **each of them**."
#: (Out Cold, Homesickness, Donatello — PAR-128) — the plural pronoun of
#: `tap_and_stun`'s "on it": every object the preceding clause chose
#: (`AddCountersEffect.previous_group`). Share the placement-kind vocabulary
#: with ordinary placement, so known keyword and P/T counters compose here.
_ADD_COUNTERS_PREVIOUS_GROUP_RE = compile_clause(
    rf"put {COUNT_X} (?P<ckind>{PLACEMENT_COUNTER_KIND_PATTERN}) counters? on "
    r"(?:each of them|each of those creatures|those creatures|each of those permanents)(?P<scope> you don't control)?"
)


def _add_counters_previous_group(m: re.Match[str]) -> list[EffectSpec]:
    params: dict = {
        "kind": m.group("ckind").replace("−", "-"),
        "count": count_or_x_of(m.group("n")), "previous_subject": True, "previous_group": True,
    }
    if m.group("scope"):
        # "tap X target creatures. Put a stun counter on each of those creatures you don't
        # control." (Lost in the Maze) — the earlier clause's targets, narrowed by controller.
        params["previous_group_scope"] = "not_you"
    return [EffectSpec("add_counters", params)]


def _add_counters_previous_selector(m: re.Match[str]) -> Optional[list[EffectSpec]]:
    """`_add_counters_previous_group`'s sibling for a preceding *mass selector*
    ("tap all creatures your opponents control, then put a stun counter on each of
    those creatures" — Monstrosity of the Lake)."""
    if m.group("scope"):
        return None  # a mass selector is replayed by name; it can't carry a controller narrowing
    [spec] = _add_counters_previous_group(m)
    params = {k: v for k, v in spec.params.items() if k not in ("previous_subject", "previous_group")}
    return [EffectSpec("add_counters", {**params, "previous_selector": True})]


#: PAR-152 (Meandering Towershell, Noctis, Heir Apparent): "Exile `<it>`. Return it to the battlefield under
#: `<your|its owner's>` control tapped and attacking at the beginning of the declare attackers step on your next turn /
#: of that player's next declare attackers step. [It can't be blocked that combat.]" — an exile now plus a RULE 603.7
#: delayed return (`return_specific_to_battlefield`, which puts the exiled card into the combat that is starting,
#: RULE 508.4) armed on the source itself.
_EXILE_RETURN_AT_DECLARE_ATTACKERS_RE = compile_clause(
    rf"exile (?:{re.escape(SELF)}|it)\. return (?:{re.escape(SELF)}|it) to the battlefield under "
    r"(?P<who>your|its owner'?s) control tapped and attacking at the beginning of "
    r"(?:the declare attackers step on your next turn|that player'?s next declare attackers step)"
    r"(?P<unblockable>\. it can'?t be blocked that combat)?"
)


def _exile_return_at_declare_attackers(m: re.Match[str]) -> list[EffectSpec]:
    inner: list[dict] = [{"type": "return_specific_to_battlefield", "params": {
        "tapped": True, "attacking": True, "under_your_control": m.group("who") == "your",
    }}]
    if m.group("unblockable"):
        inner.append({"type": "grant_until", "params": {
            "target_kind": None, "self_subject": True, "duration": "end_of_combat",
            "static": {"type": "grant_keyword", "params": {"keywords": ["cant_be_blocked"]}},
        }})
    return [
        EffectSpec("exile", {"target_kind": None}),
        EffectSpec("create_delayed_trigger", {
            "step": "declare_attackers", "scope": "controller",
            "min_turn_offset": 1 if m.group("who") == "your" else 0,
            "step_player": "owner" if m.group("who") != "your" else None, "capture": "self",
            "effects": inner,
        }),
    ]


#: PAR-152 (Doors of Durin): "Until your next turn, it gains trample if you control a Dwarf and hexproof if you
#: control an Elf." — the duration leads, and each keyword has its own "if you control a `<subtype>`" condition
#: (RULE 611.2 / 608.2: checked as the instruction resolves). It reads as one gated `grant_until` per keyword, the
#: shape "it gains `<kw>` until your next turn if `<condition>`" already produces.
_UNTIL_NEXT_TURN_CONDITIONAL_GAINS_RE = compile_clause(
    r"until your next turn, it gains (?P<kw1>[a-z ]+?) (?P<c1>if you control an? [a-z]+)"
    r"(?: and (?P<kw2>[a-z ]+?) (?P<c2>if you control an? [a-z]+))?"
)


def _until_next_turn_conditional_gains(m: re.Match[str]) -> Optional[list[EffectSpec]]:

    specs: list[EffectSpec] = []
    for kw, cond in ((m.group("kw1"), m.group("c1")), (m.group("kw2"), m.group("c2"))):
        if kw is None:
            continue
        part = parse_effect_body(f"it gains {kw} until your next turn {cond}", reading=ClauseReading(previous_subject=True))
        if not part or len(part) != 1 or part[0].type != "grant_until" or part[0].condition is None:
            return None
        specs.extend(part)
    return specs


ROWS: list[EffectHandler] = [
    # "tap target <c1> or <c2> creature[ an opponent controls]" (Tidebinder
    # Mage) — colour-list tap; tried before the plain `tap` row (its
    # "<c> or <c>" prefix isn't a TARGET row).
    EffectHandler(
        "tap_two_color",
        _TAP_TWO_COLOR_RE,
        _tap_two_color,
    ),
    # "you may tap or untap target permanent/creature" (Derevi, Empyrial
    # Tactician; Ghostly Touch's quoted attached-creature grant; Teller of
    # Tales' "creature"-scoped sibling, PAR-74). This is one target chosen
    # under RULE 115, followed by the resolution-time tap/untap choice
    # represented by TapEffect.choose_tap_or_untap -- not two independently
    # optional effects.
    EffectHandler(
        "tap_or_untap",
        compile_clause(r"(?:you may )?tap or untap (?:another )?target (?P<kind>nonland permanent|permanent|creature)"),
        lambda m: [EffectSpec("tap", {
            "target_kind": m.group("kind").replace(" ", "_"),
            "choose_tap_or_untap": True,
        })],
    ),
    # "…then put a stun counter on each of those creatures." after a mass selector.
    EffectHandler(
        "add_counters_previous_selector",
        _ADD_COUNTERS_PREVIOUS_GROUP_RE,
        _add_counters_previous_selector,
        requires=ClauseReading(previous_selector=True),
    ),
    # "Put a stun counter on each of them." after a multi-target clause.
    EffectHandler(
        "add_counters_previous_group",
        _ADD_COUNTERS_PREVIOUS_GROUP_RE,
        _add_counters_previous_group,
        requires=ClauseReading(previous_subject=True),
    ),
    # "tap [up to one] target creature[ an opponent controls] and put a stun
    # counter on it." (Champions of the Shoal, Alchemax Slayer-Bots,
    # Constrictor Sage &c. — PAR-30, a ~30-card SOLO cluster). One clause,
    # two effects: the tap, then a stun counter on the same creature
    # (`AddCountersEffect.previous_subject`). RULE 122.1c's skip-untap
    # replacement is enforced engine-side in `RulesEngine.set_tapped`.
    # Above the plain `tap` row so the trailing "and put a stun counter…"
    # isn't dropped.
    EffectHandler(
        "tap_and_stun",
        compile_clause(
            r"(?P<verb>tap) (?:up to (?:one|1) )?target creature"
            r"(?P<yc> an opponent controls| you don't control)? "
            r"and put a stun counter on it"
        ),
        lambda m: [
            EffectSpec("tap", {
                "target_kind": (
                    "creature_you_dont_control" if m.group("yc") else "creature"
                ),
                "optional": bool(re.search(r"up to (?:one|1)", m.group(0))),
            }),
            EffectSpec("add_counters", {
                "kind": "stun", "amount": 1, "previous_subject": True,
            }),
        ],
    ),
    EffectHandler(
        "exile_trigger_referent",
        _EXILE_TRIGGER_REFERENT_RE,
        _exile_trigger_referent,
        requires=ClauseReading(self_subject=True),
    ),
    # "tap target creature" / "untap target permanent"
    EffectHandler(
        "tap",
        compile_clause(rf"(?P<verb>tap|untap) {TARGET}"),
        _tap,
    ),
    # "tap two target creatures" / "untap up to two target lands" (RULE
    # 115.1a generalized to N>=2, Snap-shaped).
    EffectHandler(
        "tap_multi_target",
        compile_clause(rf"(?P<verb>tap|untap) {MULTI_TARGET_QUANTIFIER_X}(?:other )?(?P<target>{MULTI_TARGET_ALT})"),
        _tap_multi_target,
    ),
    EffectHandler("tap_multi_target_state", _TAP_MULTI_TARGET_STATE_RE, _tap_multi_target_state),
    # "tap 1 or 2 target creatures without horsemanship." (MEC-87, Broken
    # Dam-shaped).
    EffectHandler(
        "tap_multi_target_keyword_filter",
        _TAP_MULTI_TARGET_KEYWORD_FILTER_RE,
        _tap_multi_target_keyword_filter,
    ),
    # "tap all creatures your opponents control" / "tap all nonwhite creatures" /
    # "tap all artifacts" (Bond of Discipline, Blinding Light, Metal Fatigue —
    # PAR-128) — the general mass form: the group is whatever the shared noun-
    # phrase grammar reads (`parse_count_phrase`), carried as a structured
    # selector `TapEffect` resolves through `group_selector_objects`. Primary over the
    # named tap rows (PAR-169), which keep only what it declines.
    EffectHandler(
        "tap_all_group",
        compile_clause(r"(?P<verb>tap|untap) all (?P<group>[a-z' ~-]+?)"),
        _tap_all_group,
        reading_aware=True,
    ),
    EffectHandler("tap_all_player_group", _TAP_ALL_PLAYER_GROUP_RE, _tap_all_player_group, fallback_for=("tap_all_group",)),
    # "untap all attacking creatures" / "untap each attacking creature"
    # (Karlach, Fury of Avernus/Hexplate Wallbreaker) — tried above `tap_self`
    # too, same "specific mass phrase before the bare pronoun row" ordering.
    EffectHandler(
        "tap_attacking_creatures",
        compile_clause(r"(?P<verb>tap|untap) (?:all attacking creatures|each attacking creature)"),
        _tap_attacking_creatures,
        fallback_for=("tap_all_group",),
    ),
    # "untap all creatures you control" (Village Bell-Ringer) / "untap all
    # other creatures you control" (Ahn-Crop Champion/Combat Celebrant's
    # own exert rider) / "untap each other creature you control" (Copperhorn
    # Scout) — must sit above `tap_self`/the bare `_SELF_SUBJECT` row so
    # "all [other] creatures you control" (not a self-reference) is
    # recognised on its own.
    EffectHandler(
        "tap_selector",
        compile_clause(
            r"(?P<verb>tap|untap) (?:all (?P<other_all>other )?creatures you control"
            r"|each (?P<other_each>other) creature you control)"
        ),
        _tap_selector,
        fallback_for=("tap_all_group",),
    ),
    # "Untap it and all Samurai you control." (Godo, Bandit Warlord) — tried
    # before `tap_self` since that row's bare `_SELF_SUBJECT` would consume
    # only "it" and leave "and all Samurai you control" unclaimed.
    EffectHandler("tap_self_and_subtype", _TAP_SELF_AND_SUBTYPE_RE, _tap_self_and_subtype),
    # "untap this creature" / "untap ~" / "tap it" — the self form (Devoted
    # Druid's "Put a -1/-1 counter on this creature: Untap this creature.").
    # "…untap it and remove it from combat" (Gustcloak cycle): the source untaps, then leaves combat (RULE 506.4).
    EffectHandler(
        "untap_self_remove_from_combat",
        compile_clause(r"untap (?:~|it) and remove (?:~|it) from combat"),
        lambda m: [
            EffectSpec("tap", {"target_kind": "source", "untap": True}),
            EffectSpec("remove_from_combat", {}),
        ],
    ),
    # PAR-277, RULE 506.4: "remove ~ from combat" (Bill Ferny, after its attacker was handed over) -- the source alone.
    EffectHandler(
        "remove_self_from_combat",
        compile_clause(r"remove ~ from combat"),
        lambda m: [EffectSpec("remove_from_combat", {})],
    ),
    EffectHandler(
        "tap_self",
        compile_clause(rf"(?P<verb>tap|untap) {SELF_SUBJECT}"),
        _tap_self,
    ),
    # "…, then untap that land." (Avatar Kyoshi, following "earthbend N") —
    # the singular previous-subject reading. It sits before `tap_group_subject`: where a
    # group-subject trigger also made an earlier pick, "that creature" names the nearest antecedent (RULE 608.2c).
    EffectHandler(
        "tap_previous_subject",
        _TAP_PREVIOUS_SUBJECT_RE,
        _tap_previous_subject,
        requires=ClauseReading(previous_subject=True),
    ),
    # "untap that creature" (Finest Hour, MEC-28) — only offered from a
    # group-subject trigger body, where "that creature" unambiguously means
    # whichever creature matched the trigger.
    EffectHandler(
        "tap_group_subject",
        _TAP_GROUP_SUBJECT_RE,
        _tap_self,
        requires=ClauseReading(group_subject=True),
        fallback_for=("tap_previous_subject",),
    ),
    # "tap enchanted creature" / "untap enchanted creature" (Freed from the
    # Real/Pemmin's Aura-shaped Aura activated abilities).
    EffectHandler(
        "tap_attached",
        compile_clause(rf"(?P<verb>tap|untap) {ATTACHED_SUBJECT}"),
        _tap_attached,
    ),
    # "Exile enchanted creature." (Spiral into Solitude — an Aura's own
    # `{cost}, Blight N, Sacrifice ~:` removal body). `ExileEffect`'s
    # ``attached_permanent`` self-acting mode, no RULE 115 target.
    EffectHandler(
        "exile_attached",
        compile_clause(rf"exile {ATTACHED_SUBJECT}"),
        lambda m: [EffectSpec("exile", {"target_kind": "attached_permanent"})],
    ),
    # "Return ~ to its owner's hand." (RULE 701.3, self form) — before the
    # targeted sibling below, whose `TARGET` grammar has no ``~``
    # alternative to compete with but would otherwise have first claim on
    # the surrounding phrase.
    EffectHandler(
        # "return **this card** to its owner's hand" (Ringskipper — a
        # "when ~ dies" clash-win body, so the source is in the graveyard;
        # `RulesEngine.return_to_hand` moves it from whatever zone it's in).
        # Scoped here rather than widening the shared `_SELF_SUBJECT` macro.
        "return_self_to_hand",
        compile_clause(rf"return (?:{SELF_SUBJECT}|this card) to its owner's hand"),
        _return_self_to_hand,
    ),
    # "return ~ and target <c1> or <c2> creature[ you control] to their
    # owner's hand" (Snow Hound) — compound self+target bounce; before the
    # colour-list and plain rows (its "return ~ and target …" would else be
    # left unclaimed).
    EffectHandler("return_self_and_another", _RETURN_SELF_AND_ANOTHER_RE, _return_self_and_another),
    EffectHandler(
        "return_self_and_two_color",
        _RETURN_SELF_AND_TWO_COLOR_RE,
        _return_self_and_two_color,
    ),
    # "return target <c1> or <c2> creature[ you control] to its owner's
    # hand" (Escape Routes) — colour-list bounce; tried before the plain
    # `return_to_hand` row (its "<c> or <c>" prefix isn't a TARGET row).
    EffectHandler(
        "return_to_hand_two_color",
        _RETURN_TO_HAND_TWO_COLOR_RE,
        _return_to_hand_two_color,
    ),
    # PAR-225: untargeted controller returns, ahead of the targeted bounce row (whose `TARGET` grammar also reads a
    # bare "a land you control" as a target kind).
    EffectHandler("controlled_return", _CONTROLLED_RETURN_RE, _controlled_return, reading_aware=True),
    EffectHandler("controlled_return_up_to", _CONTROLLED_RETURN_UP_TO_RE, _controlled_return_up_to, reading_aware=True),
    EffectHandler(
        "sacrifice_unless_return", _SACRIFICE_UNLESS_RETURN_RE, _sacrifice_unless_return, reading_aware=True,
    ),
    # "return target creature to its owner's hand" / "return a land you
    # control to its owner's hand" (RULE 701.3 — the bounce family).
    EffectHandler(
        "return_to_hand",
        compile_clause(rf"(?P<verb>return|put) {TARGET} (?P<hand_dest>to its owner's hand|into your hand)"),
        _return_to_hand,
        # PAR-225: its bare "a land you control" reading predates the untargeted pick above, which now owns it.
        fallback_for=("controlled_return",),
    ),
    # "put target <c1> or <c2> creature on top of its owner's library"
    # (Hunting Drake) — colour-list tempo bounce.
    EffectHandler(
        "return_to_library_two_color",
        _RETURN_TO_LIBRARY_TWO_COLOR_RE,
        _return_to_library_two_color,
    ),
    # "put target creature on top/the bottom of its owner's library" (RULE
    # 701.3 — Time Ebb/Griptide-shaped tempo bounce).
    EffectHandler(
        "return_to_library",
        compile_clause(rf"put {TARGET} {_LIBRARY_PLACEMENT}"),
        _return_to_library,
    ),
    EffectHandler("owner_puts_top_or_bottom", _OWNER_PUTS_TOP_OR_BOTTOM_RE, _owner_puts_top_or_bottom),
    EffectHandler("shuffle_target_into_library", _SHUFFLE_TARGET_INTO_LIBRARY_RE, _shuffle_target_into_library),
    EffectHandler("controller_puts_top_or_bottom", _CONTROLLER_PUTS_TOP_OR_BOTTOM_RE, _controller_puts_top_or_bottom),
    EffectHandler(
        "controller_may_put_self_top_or_bottom", _CONTROLLER_MAY_PUT_SELF_TOP_OR_BOTTOM_RE,
        _controller_may_put_self_top_or_bottom, requires=ClauseReading(self_subject=True),
    ),
    # "put ~ / it … on the bottom of / third from the top of its owner's library" (self form).
    EffectHandler("return_self_to_library", _RETURN_SELF_TO_LIBRARY_RE, _return_self_to_library),
    EffectHandler("return_attached_to_library", _RETURN_ATTACHED_TO_LIBRARY_RE, _return_attached_to_library),
    EffectHandler("exile_all_until_leaves", _EXILE_ALL_UNTIL_LEAVES_RE, _exile_all_until_leaves),
    EffectHandler(
        "return_it_to_library", _RETURN_IT_TO_LIBRARY_RE, _return_self_to_library, requires=ClauseReading(self_subject=True),
    ),
    # "Put target card from a graveyard on the bottom of its owner's
    # library." (PAR-83 — Junktroller/Chrome Companion).  Its target is a
    # card in any graveyard, not the battlefield target the generic tempo-
    # bounce row directly above accepts.
    EffectHandler(
        "graveyard_card_to_library_bottom",
        _GRAVEYARD_CARD_TO_LIBRARY_BOTTOM_RE,
        _graveyard_card_to_library_bottom,
    ),
    # PAR-128: "return all creatures to their owners' hands" — after `return_all_nonland`.
    EffectHandler("return_group", _RETURN_GROUP_RE, _return_group, reading_aware=True),
    # "return all nonland permanents with mana value X or less to their
    # owners' hands." (Displacement Wave).
    EffectHandler(
        "return_all_nonland",
        _RETURN_ALL_NONLAND_RE,
        _return_all_nonland,
        fallback_for=("return_group",),
    ),
    EffectHandler("put_group_on_bottom", _PUT_GROUP_ON_BOTTOM_RE, _put_group_on_bottom),
    # "return two target creatures to their owners' hands" (RULE 115.1a
    # generalized to N>=2) — the plural sibling of `return_to_hand`.
    EffectHandler(
        "return_to_hand_multi_target",
        compile_clause(rf"return {MULTI_TARGET_QUANTIFIER_X}(?:other )?(?P<target>{MULTI_TARGET_ALT}) to (?:their owners'?|their owner'?s?) hands?"),
        _return_to_hand_multi_target,
    ),
    # "Return those creatures to their owners' hands." (PAR-1, Run Away
    # Together) — the indirect-referent sibling of `return_to_hand_multi_
    # target`; only offered when a preceding "choose N target creatures …"
    # clause actually announced the group (`EffectHandler.
    # previous_subject_only`, `_choose_targets_group`).
    EffectHandler(
        "return_previous_group", _RETURN_PREVIOUS_GROUP_RE, _return_previous_group,
        requires=ClauseReading(previous_subject=True),
    ),
    # "return target <c1> or <c2> creature card from [scope] graveyard to
    # [dest]" (Crypt Angel) — colour-list graveyard recursion; tried
    # before the plain row (its "<c> or <c>" prefix isn't a TARGET row).
    EffectHandler(
        "return_from_graveyard_two_color",
        _RETURN_FROM_GRAVEYARD_TWO_COLOR_RE,
        _return_from_graveyard_two_color,
    ),
    # "return a [type] card at random from your graveyard to your hand" (PAR-288, RULE 706): the engine RNG picks.
    EffectHandler("return_from_graveyard_at_random", _RETURN_AT_RANDOM_RE, _return_at_random),
    # "return target [type] card from [scope] graveyard to the
    # battlefield/your hand/its owner's hand" / "put target [type] card
    # from [scope] graveyard onto the battlefield under its owner's
    # control" (RULE 701.3, the Regrowth/Reanimate/Deathrite-adjacent
    # recursion family — own/any/opponent graveyard scope).
    EffectHandler(
        "return_from_graveyard",
        _RETURN_FROM_GRAVEYARD_RE,
        _return_from_graveyard_plain,
    ),
    # PAR-295: "...with lesser mana value" is read off the creature that died / was sacrificed (the group subject).
    # The "~ dies or another <type> you control dies" compound head (Scrap Trawler) is read per head, so its self half is
    # a self-subject body: the dying creature is the source itself.
    *(
        EffectHandler(
            f"return_from_graveyard_lesser_{reading_name}", _RETURN_FROM_GRAVEYARD_RE, _return_from_graveyard_lesser,
            requires=ClauseReading(**{reading_name: True}),
        )
        for reading_name in ("group_subject", "self_subject")
    ),
    # Living Death family — "each player returns / you return all creature
    # cards from [their/your] graveyard to the battlefield / hand" — a
    # mass, untargeted recursion (`ReturnFromGraveyardEffect.players`).
    EffectHandler(
        "mass_return_graveyard",
        _MASS_RETURN_GRAVEYARD_RE,
        _mass_return_graveyard,
    ),
    EffectHandler(
        "return_to_hand_from_graveyard_group", _RETURN_TO_HAND_FROM_GRAVEYARD_RE, _return_from_graveyard,
        requires=ClauseReading(group_subject=True),
    ),
    EffectHandler(
        "return_to_hand_from_graveyard_self", _RETURN_TO_HAND_FROM_GRAVEYARD_RE, _return_from_graveyard,
        requires=ClauseReading(self_subject=True),
    ),
    EffectHandler("return_graveyard_pair", _RETURN_GRAVEYARD_PAIR_RE, _return_graveyard_pair),
    EffectHandler("mass_return_graveyard_arrived", _MASS_RETURN_ARRIVED_RE, _mass_return_arrived),
    EffectHandler(
        "put_all_creatures_all_graveyards", _PUT_ALL_CREATURES_ALL_GRAVEYARDS_RE, _put_all_creatures_all_graveyards,
    ),
    EffectHandler("shuffle_graveyard_cards", _SHUFFLE_GRAVEYARD_CARDS_RE, _shuffle_graveyard_cards),
    # PAR-162: "put [up to one] target `<type>` card from your graveyard on top of your library" and its plural / pick siblings.
    EffectHandler("put_graveyard_card_top", _PUT_GRAVEYARD_CARD_TOP_RE, _put_graveyard_card_top),
    EffectHandler("put_graveyard_cards_top", _PUT_GRAVEYARD_CARDS_TOP_RE, _put_graveyard_cards_top),
    EffectHandler("put_graveyard_pick_top", _PUT_GRAVEYARD_PICK_TOP_RE, _put_graveyard_pick_top),
    EffectHandler(
        "return_pick_from_graveyard",
        _RETURN_PICK_FROM_GRAVEYARD_RE,
        _return_pick_from_graveyard,
        # The shared own-graveyard hand picker wins; this row retains other scopes/destinations.
        fallback_for=("return_own_graveyard",),
    ),
    EffectHandler(
        "return_from_graveyard_owner_control",
        _PUT_FROM_GRAVEYARD_OWNER_CONTROL_RE,
        _return_from_graveyard,
    ),
    # "return up to two target creature cards from your graveyard to your
    # hand"/"...to the battlefield" (RULE 115.1a generalized to N>=2) — the
    # plural sibling of `return_from_graveyard`.
    # "return [up to] X target creature cards from your graveyard to your
    # hand / the battlefield" — the count is the spell's announced {X}
    # (`count_selector="source_x_paid"`). Tried before the numeric-N
    # plural handler (its `\d+` count can't match the "x" token anyway).
    EffectHandler(
        "return_from_graveyard_x",
        _RETURN_FROM_GRAVEYARD_X_RE,
        _return_from_graveyard_x,
    ),
    EffectHandler(
        "return_from_graveyard_multi_target",
        _RETURN_FROM_GRAVEYARD_MULTI_RE,
        _return_from_graveyard_multi_target,
    ),
    # "put target [type] card from [scope] graveyard onto the battlefield
    # under your control" (Reanimate/Rise from the Grave/Virtue of
    # Persistence) — a genuinely different effect from the two above: the
    # activating player takes control, not the card's owner.
    EffectHandler(
        "reanimate_under_your_control",
        _REANIMATE_UNDER_YOUR_CONTROL_RE,
        _reanimate_under_your_control,
    ),
    EffectHandler("choose_graveyard_return", _CHOOSE_GRAVEYARD_RETURN_RE, _choose_graveyard_return),
    EffectHandler(
        "exile_return_at_declare_attackers", _EXILE_RETURN_AT_DECLARE_ATTACKERS_RE,
        _exile_return_at_declare_attackers,
    ),
    EffectHandler(
        "it_gains_quoted_ability", _IT_GAINS_QUOTED_ABILITY_RE, _it_gains_quoted_ability, requires=ClauseReading(previous_subject=True),
    ),
    EffectHandler(
        "created_has_quoted_ability", _CREATED_HAS_QUOTED_ABILITY_RE, _created_has_quoted_ability,
        requires=ClauseReading(referents=(CREATED_REFERENT,)),
    ),
    EffectHandler(
        "until_next_turn_conditional_gains", _UNTIL_NEXT_TURN_CONDITIONAL_GAINS_RE,
        _until_next_turn_conditional_gains,
    ),
    # "put 1, 2, or 3 target creature cards from graveyards onto the
    # battlefield under your control. each of them enters with an
    # additional -1/-1 counter on it." (Aberrant Return) — enumerated
    # RULE 601.2c range + whole-body enters-with rider.
    EffectHandler(
        "reanimate_multi_under_your_control",
        _REANIMATE_MULTI_UNDER_YOUR_CONTROL_RE,
        _reanimate_multi_under_your_control,
    ),
    # PAR-15's "any number of" graveyard-recursion siblings — new
    # destinations (library top / shuffle into library) rather than a new
    # targeting primitive.
    EffectHandler(
        "return_from_graveyard_top_any",
        _RETURN_FROM_GRAVEYARD_TOP_ANY_RE,
        _return_from_graveyard_top_any,
    ),
    EffectHandler(
        "return_from_graveyard_shuffle_any",
        _RETURN_FROM_GRAVEYARD_SHUFFLE_ANY_RE,
        _return_from_graveyard_shuffle_any,
    ),
    EffectHandler(
        "return_from_graveyard_shuffle_up_to",
        _RETURN_FROM_GRAVEYARD_SHUFFLE_UP_TO_RE,
        _return_from_graveyard_shuffle_up_to,
    ),
    EffectHandler(
        "shuffle_target_graveyard_cards",
        _SHUFFLE_TARGET_GRAVEYARD_CARDS_RE,
        _shuffle_target_graveyard_cards,
    ),
    # "exile target [type] card from [scope] graveyard" (RULE 701.5a,
    # Deathrite Shaman/Scavenging Ooze/Lion Sash-shaped graveyard hate).
    EffectHandler(
        "exile_from_graveyard",
        _EXILE_FROM_GRAVEYARD_RE,
        _exile_from_graveyard,
    ),
    EffectHandler(
        "exile_graveyard_cards_multi",
        _EXILE_GRAVEYARD_CARDS_MULTI_RE,
        _exile_graveyard_cards_multi,
    ),
    EffectHandler(
        "exile_own_graveyard_cards",
        _EXILE_OWN_GRAVEYARD_CARDS_RE,
        _exile_own_graveyard_cards,
    ),
    # "exile target player's graveyard."/"exile all cards from target
    # player's graveyard." (Bojuka Bog/Tormod's Crypt-shaped whole-graveyard
    # hate, as opposed to a single card from one above).
    EffectHandler(
        "exile_target_graveyard",
        _EXILE_TARGET_GRAVEYARD_RE,
        _exile_target_graveyard,
    ),
    EffectHandler(
        "exile_trigger_controller_graveyard",
        _EXILE_TRIGGER_CONTROLLER_GRAVEYARD_RE, _exile_trigger_controller_graveyard,
        requires=ClauseReading(group_subject=True),
    ),
    EffectHandler(
        'exile_all_graveyards',
        compile_clause(
            r"exile (?:all graveyards|all cards (?:from|in) all graveyards|each opponent's graveyard"
            r"|all creature cards from your graveyard)"
        ),
        _exile_all_graveyards,
    ),
    EffectHandler(
        'exile_with_counters',
        compile_clause(r'exile (?P<head_object>.+?) with (?P<n>a|an|\d+) (?P<kind>[a-z]+|[+\-]\d+/[+\-]\d+) counters? on (?:it|them)'),
        # The operand is still read by the shared object grammar and existing exile rows.
        _exile_with_counters,
        reading_aware=True,
    ),
]
