"""Static-ability helpers: rows cost tax (split from `static_handlers` by PAR-172's method, ENG-59)."""

from __future__ import annotations

import re
from dataclasses import replace
from typing import Any, Optional
from ..named_card_statics import named_card_static_specs
from ...spec import EffectSpec
from ..subgrammars import count_of
from ..count_phrase import NUMBER_WORD_PATTERN, number_value, parse_amount_phrase, parse_count_phrase
from ..subtype_vocabulary import SUBTYPES
from .anthem_patterns import CARD_TYPE_WORDS
from ..subgrammars import COLOR_LETTERS
from .object_scope import group_selector, scoped_group_selector, singularize
from .cost_patterns import (
    ACTIVATION_COST_REDUCTION_TYPE_RE,
    ACTIVATION_PROHIBITION_OPPONENTS_RE,
    ACTIVATION_PROHIBITION_RE,
    CANT_CAST_OPPONENTS_HAND_ONLY_RE,
    CANT_CAST_DEFENDING_PLAYER_RE,
    CANT_CAST_OPPONENTS_YOUR_TURN_RE,
    CANT_CAST_OR_ACTIVATE_OPPONENTS_RE,
    EQUIP_ACTIVATION_DISCOUNT_RE,
    EQUIP_SELF_COST_CLAUSE_RE,
    EXTRA_LAND_DROP_RE,
    COST_GATE_WINDOWS,
    SELF_COST_GATED_RE,
    SELF_COST_REDUCTION_FOR_EACH_RE,
    SELF_COST_REDUCTION_WHERE_X_RE,
    self_cost_per,
    targets_reduction_criteria,
    type_word_list,
)
from .static_conditions import static_condition
from ..ability_cost_clause import activation_cost_reduction_selector, parse_ability_cost_clause, parse_target_gate
from .matcher_types import DECLINE, StaticContext, StaticResult
from ..characteristic_phrase import parse_object_phrase

def static_activation_prohibition_opponents(ctx: StaticContext) -> StaticResult:
    text = ctx.text
    m = ACTIVATION_PROHIBITION_OPPONENTS_RE.fullmatch(text)
    if m is not None:
        card_type = singularize(m.group("word"))
        if card_type not in CARD_TYPE_WORDS:
            return DECLINE  # fail-closed — an unrecognised type-scope
        return [
            EffectSpec(
                "activation_prohibition",
                {"affects": scoped_group_selector("opponents", {"card_type": card_type})},
            )
        ]
    return None


def static_cant_cast_opponents_your_turn(ctx: StaticContext) -> StaticResult:
    text = ctx.text
    if CANT_CAST_OPPONENTS_YOUR_TURN_RE.fullmatch(text):
        return [EffectSpec("cast_prohibition", {"scope": "opponents", "active_if": {"kind": "your_turn"}})]
    return None


def static_cant_cast_defending_player(ctx: StaticContext) -> StaticResult:
    if CANT_CAST_DEFENDING_PLAYER_RE.fullmatch(ctx.text):
        return [EffectSpec("cast_prohibition", {"scope": "all", "defending_player_of_source": True})]
    return None


def static_cant_cast_opponents_hand_only(ctx: StaticContext) -> StaticResult:
    text = ctx.text
    if CANT_CAST_OPPONENTS_HAND_ONLY_RE.fullmatch(text):
        return [EffectSpec("cast_prohibition", {"scope": "opponents", "hand_only": True})]
    return None


def static_cant_cast_or_activate_opponents(ctx: StaticContext) -> StaticResult:
    text = ctx.text
    m = CANT_CAST_OR_ACTIVATE_OPPONENTS_RE.fullmatch(text)
    if m is not None:
        card_types = type_word_list(m.group("types"))
        if card_types is None:
            return DECLINE  # fail-closed — an unrecognised type in the list
        return [
            EffectSpec("cast_prohibition", {"scope": "opponents"}),
            EffectSpec(
                "activation_prohibition",
                {"affects": scoped_group_selector("opponents", {"card_type_any": card_types})},
            ),
        ]
    return None


def static_named_card(ctx: StaticContext) -> StaticResult:
    return named_card_static_specs(ctx.text)


def static_activation_prohibition(ctx: StaticContext) -> StaticResult:
    text = ctx.text
    m = ACTIVATION_PROHIBITION_RE.fullmatch(text)
    if m is not None:
        card_type = singularize(m.group("word"))
        if card_type not in CARD_TYPE_WORDS:
            return DECLINE  # fail-closed — an unrecognised type-scope
        return [EffectSpec("activation_prohibition", {"affects": group_selector(False, {"card_type": card_type})})]
    return None


def static_equip_activation_discount(ctx: StaticContext) -> StaticResult:
    text = ctx.text
    m = EQUIP_ACTIVATION_DISCOUNT_RE.fullmatch(text)
    if m is not None:
        params = {
            "scope": "activation", "attach_kind": "equip", "generic": int(m.group("n")),
        }
        slot = (m.group("slot") or "").strip().lower()
        if slot == "of other equipment":
            params["other_equipment"] = True
        elif slot == "that target enchanted creature":
            params["if_targets"] = [{"attached": True}]  # Strong Back: the creature this Aura is attached to
        elif slot:
            params["targets_source"] = True
        return [EffectSpec("cost_reduction", params)]
    return None


def _equip_per(phrase: str) -> "Optional[str | dict]":
    """The unit of an equip line's "for each <X>": the self-cost phrase table first (the selector names an equip discount has
    always carried), then the activation clause's own closed table."""
    if phrase.strip().lower() == "other equipment you control":
        return "other_permanents_you_control_of_subtype_equipment"  # Plate Armor: never counts the source itself
    selector = self_cost_per(phrase)
    return selector if selector is not None else activation_cost_reduction_selector(phrase)


def static_equip_self_discount(ctx: StaticContext) -> StaticResult:
    m = EQUIP_SELF_COST_CLAUSE_RE.fullmatch(ctx.text)
    if m is None:
        return None
    change = parse_ability_cost_clause(m.group("amount"), m.group("dir"), m.group("tail"), _equip_per)
    # A coloured discount, or a count of chosen targets, is not something this static reads (fail closed).
    if change is None or "colored" in change or "min_matching_targets" in change:
        return DECLINE
    params: dict[str, Any] = {
        "scope": "activation", "attach_kind": "equip", "self_only": True, "generic": change["generic_per"],
    }
    for key, name in (("increase", "increase"), ("count_selector", "per"), ("active_if", "active_if"),
                      ("if_targets", "if_targets"), ("per_target_value", "per_target_value")):
        if key in change:
            params[name] = change[key]
    return [EffectSpec("cost_reduction", params)]


def static_activation_cost_reduction_type(ctx: StaticContext) -> StaticResult:
    text = ctx.text
    m = ACTIVATION_COST_REDUCTION_TYPE_RE.fullmatch(text)
    if m is not None:
        card_type = singularize(m.group("word").lower())
        if card_type not in CARD_TYPE_WORDS:
            return DECLINE  # fail-closed — an unrecognised type-scope
        params = {
            "scope": "activation",
            "affects": group_selector(True, {"card_type": card_type}),
            "generic": int(m.group("n")),
        }
        if m.group("floor"):
            params["min_total"] = int(m.group("floor"))
        return [EffectSpec("cost_reduction", params)]
    return None


# PAR-256 (RULE 601.2f / 602.2b): scoped activated-ability cost modifiers. "<keyword> abilities [of <group>] [you activate]
# cost {N} less/more to activate" (Fluctuator, Boom Scholar, Dragonkin Berserker, Eidolon of Obstruction), "activated
# abilities of <group> cost {N|X} less/more to activate" (Heartstone, Agatha of the Vile Cauldron, Embalmer's Tools), with
# an optional "for each <count>" / ", where X is <amount>" magnitude and a "can't reduce the mana in that cost to less
# than N mana" floor (RULE 118.7). The group, kind and activator axes are parsed apart below, so a new printing that
# recombines them needs no new row.
_ABILITY_COST_MODIFIER_RE = re.compile(
    r"(?P<kind>activated|[a-z]+(?:-[a-z]+)?) abilities(?: of (?P<group>.+?))?(?P<you> you activate)?"
    r" cost \{(?P<n>\d+|x)\} (?P<dir>less|more) to activate"
    r"(?: for each (?P<per>.+?))?(?:, where x is (?P<xphrase>.+?))?\.?"
    r"(?:\s*this effect can'?t reduce the mana in that cost to less than \{?(?P<floor>\d+)\}? mana\.?)?",
    re.IGNORECASE,
)
# "<keyword> costs [you pay | your opponents pay] cost {N} less/more." (Catalyst Stone, Memory Crystal, Warbringer,
# Inquisitive Glimmer): the one keyword cost (RULE 702.34 flashback, 702.27 buyback, 702.109 dash, 709.5e unlock).
_KEYWORD_COST_MODIFIER_RE = re.compile(
    r"(?P<kw>flashback|buyback|dash|unlock) costs(?: (?P<payer>you pay|your opponents pay))?"
    r" cost \{(?P<n>\d+)\} (?P<dir>less|more)\.?",
    re.IGNORECASE,
)
#: Ability kinds `continuous.activation_cost_changes` can tell apart, plus ninjutsu, whose cost is a keyword cost the
#: engine pays through its own action (`CombatMixin.ninjutsu`).
_ABILITY_COST_KINDS: frozenset[str] = frozenset({"cycling", "boast", "exhaust", "power-up", "loyalty"})
_KEYWORD_COST_NINJUTSU = "ninjutsu"
_SOURCE_POWER_SELECTOR = "source_power"  # `continuous.count_selector`'s name for the static source's own power
_GROUP_SUFFIXES: tuple[tuple[str, dict[str, Any]], ...] = (
    (" that target ~", {"targets_source": True}),
    (" you control", {"controller": "you"}),
    (" your opponents control", {"controller": "opponents"}),
    (" in your graveyard", {"zone": "graveyard"}),
)
#: A subtype (not a card type) a group noun may name: Equipment is an artifact subtype (RULE 205.3g).
_GROUP_SUBTYPE_NOUNS: frozenset[str] = frozenset({"equipment"})


def _ability_group(text: Optional[str]) -> "Optional[tuple[dict[str, Any], bool]]":
    """The ``of <group>`` phrase of a scoped activation modifier -> ``(source_group, targets_source)``, or ``None``
    when any word is outside the closed vocabulary (fail-closed)."""
    group: dict[str, Any] = {}
    targets_source = False
    text = (text or "").strip().lower()
    if not text:
        return {}, False
    changed = True
    while changed:
        changed = False
        for suffix, params in _GROUP_SUFFIXES:
            if text.endswith(suffix):
                text = text[: -len(suffix)]
                changed = True
                if "targets_source" in params:
                    targets_source = True
                else:
                    group.update(params)
    if text.startswith("other "):
        group["other"] = True
        text = text[len("other "):]
    if group.get("zone") == "graveyard":
        if not text.endswith(" cards"):
            return None
        text = text[: -len(" cards")]  # "creature cards in your graveyard": a card type, one word
    elif text.endswith(" tokens"):
        group["token"] = True
        text = text[: -len(" tokens")]
    elif text.startswith("nontoken "):
        # MEC-138 (RULE 111.1): "nontoken Rebels" -- a printed card or a copy, never a token.
        group["nontoken"] = True
        text = text[len("nontoken "):]
    colour, _, rest = text.partition(" ")
    if colour in COLOR_LETTERS and rest:
        group["color"] = COLOR_LETTERS[colour]  # RULE 105.1: "white enchantments"
        text = rest
    noun = text if text in _GROUP_SUBTYPE_NOUNS else singularize(text)
    if noun in _GROUP_SUBTYPE_NOUNS or noun in SUBTYPES:
        group["subtype"] = noun
    elif noun in CARD_TYPE_WORDS and " " not in noun:
        if noun != "permanent":
            group["card_type"] = noun
    else:
        return None
    group.setdefault("controller", "any")
    return group, targets_source


#: "Activated abilities of enchanted creature cost {3} more to activate." (Oppressive Rays): the permanent the source is
#: attached to (`continuous.activation_cost_changes`' ``attached_permanent`` scope, the Power Artifact shape).
_ATTACHED_ABILITY_COST_RE = re.compile(
    r"activated abilities of (?:enchanted|equipped) (?P<noun>[a-z]+) cost \{(?P<n>\d+)\} (?P<dir>less|more) to activate\.?",
    re.IGNORECASE,
)
#: "Abilities your opponents activate that target a Merfolk you control cost {2} more to activate." (Kopala): a modifier
#: judged on the chosen targets (RULE 601.2c precedes 601.2f) and the activating player, whoever's ability it is.
_TARGETING_ABILITY_COST_RE = re.compile(
    r"abilities (?P<who>your opponents|you) activate that target (?P<what>.+?) cost \{(?P<n>\d+)\} (?P<dir>less|more) to activate\.?",
    re.IGNORECASE,
)
#: "The first activated ability of an artifact you activate each turn costs {2} less to activate." (Tezzeret, Betrayer of
#: Flesh): the first one this turn, a mana ability included (RULE 605.1a).
_FIRST_ABILITY_COST_RE = re.compile(
    r"the first activated ability of an? (?P<noun>[a-z]+) you activate each turn costs \{(?P<n>\d+)\} (?P<dir>less|more) to activate\.?",
    re.IGNORECASE,
)


def _scoped_cost_modifier(m: "re.Match[str]", params: dict[str, Any]) -> StaticResult:
    """The shared tail of the three narrow ability-cost rows: the amount and its direction."""
    params = {"scope": "activation", **params, "generic": int(m.group("n"))}
    if m.group("dir").lower() == "more":
        params["increase"] = True
    return [EffectSpec("cost_reduction", params)]


def _other_ability_cost_modifier(text: str) -> StaticResult:
    attached = _ATTACHED_ABILITY_COST_RE.fullmatch(text)
    if attached is not None:
        if singularize(attached.group("noun").lower()) not in CARD_TYPE_WORDS:
            return DECLINE
        return _scoped_cost_modifier(attached, {"affects": "attached_permanent"})
    targeting = _TARGETING_ABILITY_COST_RE.fullmatch(text)
    if targeting is not None:
        phrase = re.sub(r"^an? ", "", targeting.group("what").strip().lower())
        parsed = parse_object_phrase(phrase)
        if parsed is None or parsed[1] == "not_you":
            return DECLINE
        # "a Merfolk you control" is read from the controller of the static's source (RULE 109.5), not the activator's.
        alternative = {**parsed[0], **({"controller": "source_controller"} if parsed[1] else {})}
        return _scoped_cost_modifier(targeting, {
            "activator": "opponents" if targeting.group("who").lower().startswith("your opp") else "you",
            "if_targets": [alternative],
        })
    first = _FIRST_ABILITY_COST_RE.fullmatch(text)
    if first is not None:
        card_type = first.group("noun").lower()
        if card_type not in CARD_TYPE_WORDS or card_type == "permanent":
            return DECLINE
        return _scoped_cost_modifier(first, {
            "activator": "you", "first_each_turn": True, "source_group": {"card_type": card_type, "controller": "any"},
        })
    return None


def static_ability_cost_modifier(ctx: StaticContext) -> StaticResult:
    other = _other_ability_cost_modifier(ctx.text)
    if other is not None:
        return other
    m = _ABILITY_COST_MODIFIER_RE.fullmatch(ctx.text)
    if m is None:
        return None
    kind = m.group("kind").lower()
    increase = m.group("dir").lower() == "more"
    floor = m.group("floor")
    if floor is not None and increase:
        return DECLINE  # a floor only bounds a reduction
    activated = kind == "activated"
    if not activated and kind != _KEYWORD_COST_NINJUTSU and kind not in _ABILITY_COST_KINDS:
        return None
    if activated and m.group("you"):
        return None
    parsed_group = _ability_group(m.group("group"))
    if parsed_group is None:
        return DECLINE
    group, targets_source = parsed_group
    params: dict[str, Any] = {}
    if m.group("n").lower() == "x":
        if not m.group("xphrase") or m.group("per"):
            return DECLINE
        xphrase = m.group("xphrase").strip().lower()
        # "where X is ~'s power" (Agatha of the Vile Cauldron): the modifier source's own derived power (RULE 613).
        amount = _SOURCE_POWER_SELECTOR if xphrase == "~'s power" else parse_amount_phrase(xphrase)
        if amount is None:
            return DECLINE
        params.update({"generic": 1, "per": amount})
    else:
        params["generic"] = int(m.group("n"))
        if m.group("xphrase"):
            return DECLINE
        if m.group("per"):
            per = parse_count_phrase(m.group("per"))
            if per is None:
                return DECLINE
            params["per"] = per
    if increase:
        params["increase"] = True
    if kind == _KEYWORD_COST_NINJUTSU:
        if group or not m.group("you") or floor is not None:
            return DECLINE
        params.update({"scope": "keyword_cost", "keyword": kind, "payer": "you"})
        return [EffectSpec("cost_reduction", params)]
    params["scope"] = "activation"
    if not activated:
        params["ability_kind"] = kind
    if m.group("you"):
        params["activator"] = "you"
    if group:
        params["source_group"] = group
    if targets_source:
        params["targets_source"] = True
    if floor is not None:
        params["min_total"] = int(floor)
    return [EffectSpec("cost_reduction", params)]


# RULE 118.9: "You may pay {0} rather than pay the <equip|cycling|power-up> cost of the first <kind> ability you activate
# [each turn | during each of your turns]" (Bruenor Battlehammer, Forge Anew, Kili the Resourceful, Gavi, Nest Warden,
# Advancing the Spirit) and "... rather than pay cycling costs" (New Perspectives). Paying {0} is never worse than the
# printed cost, so it reads as a scoped activation modifier that sets that cost to zero (`first_each_turn` bounds it to the
# first such activation this turn); an "as long as" lead-in is the shared conditional-static wrapper, not part of this row.
_PAY_ZERO_ACTIVATION_RE = re.compile(
    r"you may pay \{0\} rather than pay (?:the (?P<kind>equip|cycling|power-up) cost of the first "
    r"(?:(?P<ability>equip|power-up) ability|card) you (?:activate|cycle)(?P<when> each turn| during each of your turns)"
    r"|(?P<all>cycling) costs)\.?",
    re.IGNORECASE,
)


def static_pay_zero_activation_cost(ctx: StaticContext) -> StaticResult:
    m = _PAY_ZERO_ACTIVATION_RE.fullmatch(ctx.text)
    if m is None:
        return None
    kind = (m.group("kind") or m.group("all")).lower()
    params: dict[str, Any] = {"scope": "activation", "ability_kind": kind, "activator": "you", "generic": 1, "set_to_zero": True}
    if m.group("when"):
        params["first_each_turn"] = True
        if "your turns" in m.group("when"):
            params["active_if"] = {"kind": "your_turn"}
    return [EffectSpec("cost_reduction", params)]


# MEC-138 (RULE 601.2f / 602.2b): "activated abilities of <group> cost an additional \"sacrifice a <type>\" to activate"
# (Brutal Suppression) and "mana abilities of ~ cost an additional N life to activate" (Thran Portal): a non-mana cost
# added to the matching abilities. The activator pays it, like any other part of the cost.
_ADDITIONAL_ACTIVATION_COST_RE = re.compile(
    r"(?P<kind>activated|mana) abilities of (?P<group>.+?) cost an additional"
    r" (?:\"sacrifice an? (?P<sac>[a-z]+)\"|(?P<life>\d+) life) to activate\.?",
    re.IGNORECASE,
)
_SELF_GROUP = "~"
#: The permanent types an additional "sacrifice a <type>" cost may name (the engine's `_matches_sacrifice_type` words).
_ADDITIONAL_SACRIFICE_TYPES: frozenset[str] = frozenset({"land", "creature", "artifact", "enchantment"})


#: "Spells cost an additional \"sacrifice a Swamp\" to cast for each black mana symbol in their mana costs." and the
#: "Activated abilities cost an additional ... to activate for each black mana symbol in their activation costs." sibling
#: (Drought): every spell / every activated ability, one extra slot per symbol of the colour in the cost being paid.
_PER_SYMBOL_ADDITIONAL_RE = re.compile(
    r"(?:(?P<spells>spells) cost an additional \"sacrifice an? (?P<sac_s>[a-z]+)\" to cast"
    r"|activated abilities cost an additional \"sacrifice an? (?P<sac_a>[a-z]+)\" to activate)"
    r" for each (?P<color>white|blue|black|red|green) mana symbol in their (?:mana|activation) costs\.?",
    re.IGNORECASE,
)
#: The basic land types a counted "sacrifice a <type>" may name (RULE 205.3i).
_BASIC_LAND_TYPES: frozenset[str] = frozenset({"plains", "island", "swamp", "mountain", "forest"})
_COLOR_SYMBOL_LETTERS = {"white": "W", "blue": "U", "black": "B", "red": "R", "green": "G"}


def _per_symbol_additional_cost(text: str) -> StaticResult:
    m = _PER_SYMBOL_ADDITIONAL_RE.fullmatch(text)
    if m is None:
        return None
    word = (m.group("sac_s") or m.group("sac_a")).lower()
    if word not in _BASIC_LAND_TYPES:
        return DECLINE
    additional = {"sacrifice": word, "per_symbol": _COLOR_SYMBOL_LETTERS[m.group("color").lower()]}
    if m.group("spells"):
        return [EffectSpec("cost_reduction", {"scope": "cast_additional", "additional_cost": additional})]
    return [EffectSpec("cost_reduction", {"scope": "activation", "additional_cost": additional, "source_group": {}})]


def static_additional_activation_cost(ctx: StaticContext) -> StaticResult:
    m = _ADDITIONAL_ACTIVATION_COST_RE.fullmatch(ctx.text)
    if m is None:
        return _per_symbol_additional_cost(ctx.text) or _additional_loyalty_cost(ctx.text)
    mana_only = m.group("kind").lower() == "mana"
    group_text = m.group("group").strip().lower()
    if group_text == _SELF_GROUP:
        group: dict[str, Any] = {"self_only": True, "controller": "any"}  # "of ~": only the source's own abilities
    elif mana_only:
        return DECLINE
    else:
        parsed = _ability_group(group_text)
        if parsed is None or parsed[1] or not parsed[0]:
            return DECLINE
        group = parsed[0]
    if m.group("sac"):
        sacrifice = m.group("sac").lower()
        if sacrifice not in _ADDITIONAL_SACRIFICE_TYPES:
            return DECLINE
        additional: dict[str, Any] = {"sacrifice": sacrifice}
    else:
        additional = {"pay_life": int(m.group("life"))}
        if additional["pay_life"] <= 0:
            return DECLINE
    params: dict[str, Any] = {"scope": "activation", "additional_cost": additional, "source_group": group}
    if mana_only:
        params["mana_abilities_only"] = True  # RULE 605.1a: a mana ability is an activated ability, so "activated" covers both
    return [EffectSpec("cost_reduction", params)]


#: "Planeswalkers' loyalty abilities you activate cost an additional [+1] to activate." (Carth the Lion): one more loyalty
#: counter on each loyalty ability the controller activates (RULE 606.4, 601.2f), an additional cost of the abilities of the
#: planeswalkers the source's controller controls.
_ADDITIONAL_LOYALTY_COST_RE = re.compile(
    r"planeswalkers' loyalty abilities you activate cost an additional \[\+(?P<n>\d+)\] to activate\.?", re.IGNORECASE,
)


def _additional_loyalty_cost(text: str) -> StaticResult:
    m = _ADDITIONAL_LOYALTY_COST_RE.fullmatch(text)
    if m is None or int(m.group("n")) <= 0:
        return None
    return [EffectSpec("cost_reduction", {
        "scope": "activation", "additional_cost": {"loyalty": int(m.group("n"))},
        "source_group": {"card_type": "planeswalker", "controller": "you"},
    })]


#: "Plotting cards from your hand costs {2} less." (Doc Aurlock), "Foretelling cards from your hand costs {1} less and can
#: be done on any player's turn." (Cosmos Charger), "All morph costs cost {2} more." (Exiled Doomsayer): the cost of the
#: special action or of turning a card face up, as a keyword cost (RULE 702.170 plot, 702.143 foretell, 702.37 morph).
_KEYWORD_ACTION_COST_RE = re.compile(
    r"(?:(?P<verb>plotting|foretelling) cards from your hand costs? \{(?P<n>\d+)\} less(?P<any_turn> and can be done on any player's turn)?"
    r"|all (?P<morph>morph) costs cost \{(?P<m>\d+)\} more)\.?",
    re.IGNORECASE,
)
_ACTION_KEYWORDS = {"plotting": "plot", "foretelling": "foretell"}


#: RULE 702.37 / 702.168: "Disguise {5}{R}. This cost is reduced by {1} for each instant and sorcery card in your graveyard."
#: (Fugitive Codebreaker): the keyword line, then a reduction of that one cost, kept on the card itself (RULE 708.2: read off
#: the face-up characteristics while it is face down, `continuous.keyword_cost_changes`).
_KEYWORD_SELF_REDUCTION_RE = re.compile(
    r"(?P<kw>disguise|morph|megamorph) (?:\{[^}]+\})+\. this cost is reduced by \{(?P<n>\d+)\} for each (?P<per>[^.]+)\.?",
    re.IGNORECASE,
)


def static_keyword_cost_modifier(ctx: StaticContext) -> StaticResult:
    own = _KEYWORD_SELF_REDUCTION_RE.fullmatch(ctx.text)
    if own is not None:
        per = self_cost_per(own.group("per"))
        if per is None:
            return DECLINE
        keyword = "morph" if own.group("kw").lower() == "megamorph" else own.group("kw").lower()
        return [EffectSpec("cost_reduction", {
            "scope": "keyword_cost", "keyword": keyword, "self_only": True, "payer": "you",
            "generic": int(own.group("n")), "per": per,
        })]
    action = _KEYWORD_ACTION_COST_RE.fullmatch(ctx.text)
    if action is not None:
        if action.group("morph"):
            return [EffectSpec("cost_reduction", {
                "scope": "keyword_cost", "keyword": "morph", "generic": int(action.group("m")), "payer": "any",
                "increase": True,
            })]
        keyword = _ACTION_KEYWORDS[action.group("verb").lower()]
        if action.group("any_turn") and keyword != "foretell":
            return DECLINE  # RULE 702.170a: plot stays a sorcery-speed action
        params: dict[str, Any] = {
            "scope": "keyword_cost", "keyword": keyword, "generic": int(action.group("n")), "payer": "you",
        }
        if action.group("any_turn"):
            params["any_turn"] = True
        return [EffectSpec("cost_reduction", params)]
    m = _KEYWORD_COST_MODIFIER_RE.fullmatch(ctx.text)
    if m is None:
        return None
    payer = (m.group("payer") or "").lower()
    params: dict[str, Any] = {
        "scope": "keyword_cost", "keyword": m.group("kw").lower(), "generic": int(m.group("n")),
        "payer": {"you pay": "you", "your opponents pay": "opponents"}.get(payer, "any"),
    }
    if m.group("dir").lower() == "more":
        params["increase"] = True
    return [EffectSpec("cost_reduction", params)]


def static_self_cost_reduction_where_x(ctx: StaticContext) -> StaticResult:
    text = ctx.text
    m = SELF_COST_REDUCTION_WHERE_X_RE.fullmatch(text)
    if m is not None:

        selector = parse_amount_phrase(m.group("phrase"))
        if selector is not None:
            params = {"affects": "self", "generic": 1, "per": selector}
            if m.group("this_way"):
                # "…to cast this way" (the Visions flashback cycle): only when cast from the graveyard.
                params["active_if"] = {"kind": "source_in_graveyard"}
            return [EffectSpec("cost_reduction", params)]
    return None


def static_self_cost_reduction_for_each(ctx: StaticContext) -> StaticResult:
    text = ctx.text
    m = SELF_COST_REDUCTION_FOR_EACH_RE.fullmatch(text)
    if m is not None:
        selector = self_cost_per(m.group("phrase"))
        if selector is None or not (m.group("n") or m.group("symbols")):
            return None
        params: dict[str, Any] = {"affects": "self", "generic": int(m.group("n") or 0), "per": selector}
        symbols = re.findall(r"[WUBRG]", m.group("symbols").upper())
        if symbols:
            if len(set(symbols)) != 1:
                return DECLINE  # `colored` on a self static is one colour
            params["colored"] = {symbols[0]: len(symbols)}  # RULE 601.2f: removes that colour's pips only, once per unit
        return [EffectSpec("cost_reduction", params)]
    return None


#: RULE 102.2: "an opponent cast 2 or more spells this turn" (Ertai's Scorn) is one opponent's own tally of
#: `GameState.spells_cast_this_turn`. Read only as a cost gate: as a free-cast condition the same words belong to the
#: per-player key the cast-line rows already use (Mindbreak Trap).
_OPPONENT_CAST_GATE_RE = re.compile(
    rf"an opponent (?:has )?cast (?P<n>{NUMBER_WORD_PATTERN}) or more spells this turn", re.IGNORECASE,
)


def _cost_gate(text: str) -> "Optional[dict[str, Any]]":
    """"if <condition>" / "during <window>" of a self cost modifier → its params, or ``None`` (fail closed)."""
    word, _, rest = text.strip().partition(" ")
    if word.lower() == "during":
        window = COST_GATE_WINDOWS.get(rest.strip().lower())
        return None if window is None else {"active_if": window}
    rest = re.sub(r"^long as ", "", rest, flags=re.I)  # "as long as"
    criteria = targets_reduction_criteria(rest)
    if criteria is not None:
        return {"reduce_if_targets": criteria}
    opponent_cast = _OPPONENT_CAST_GATE_RE.fullmatch(rest.strip())
    if opponent_cast is not None:
        return {"active_if": {"kind": "spells_cast_this_turn", "scope": "opponents",
                              "min": number_value(opponent_cast.group("n").lower())}}
    gate = parse_target_gate(rest)  # RULE 601.2c precedes 601.2f: the open target vocabulary the ability side shares
    if gate is not None:
        return gate
    condition = static_condition(rest)
    return None if condition is None else {"active_if": condition}


#: "...less to cast if you control an artifact and {1} less to cast if you control an enchantment." (Assassin's Ink) and
#: "...if you control a Spirit. It also costs {1} less to cast if you control an enchantment." (Geistlight Snare): two
#: independent self cost modifiers in one clause, each a whole sentence of the single-modifier reader.
_SECOND_COST_MODIFIER_RE = re.compile(
    r"^(?P<first>this spell costs .+? to cast if .+?)(?:\. it also costs| and) (?P<second>(?:\{[^}]+\})+ (?:less|more) to cast if .+)$",
    re.IGNORECASE,
)


#: "If your life total is less than your starting life total, this spell costs {X} less to cast, where X is the
#: difference." (Shadow of Mortality): the condition is the amount's own floor, so it is one named count.
_LIFE_DIFFERENCE_RE = re.compile(
    r"if your life total is less than your starting life total, this spell costs \{x\} less to cast, where x is the difference",
    re.IGNORECASE,
)


#: "This spell costs 3 life more to cast for each target." (Phyrexian Purge): an additional life cost scaled by the number of
#: targets chosen (RULE 601.2c precedes 601.2f), paid with the other costs (RULE 118.4).
_LIFE_PER_TARGET_RE = re.compile(r"this spell costs (?P<n>\d+) life more to cast for each target")


def static_self_cost_gated(ctx: StaticContext) -> StaticResult:
    """RULE 601.2f: "This spell costs <amount> less / more to cast <gate>", the gate before or after the amount."""
    life = _LIFE_PER_TARGET_RE.fullmatch(ctx.text.strip().rstrip("."))
    if life is not None:
        return [EffectSpec("cost_reduction", {"affects": "self", "generic": 0, "life": int(life.group("n")),
                                              "increase": True, "per_target": True})]
    if _LIFE_DIFFERENCE_RE.fullmatch(ctx.text.strip().rstrip(".")):
        return [EffectSpec("cost_reduction", {"affects": "self", "generic": 1, "per": "starting_life_above_life_total"})]
    two = _SECOND_COST_MODIFIER_RE.fullmatch(ctx.text.strip().rstrip("."))
    if two is not None:
        halves = [
            static_self_cost_gated(replace(ctx, text=sentence))
            for sentence in (two.group("first"), "this spell costs " + two.group("second"))
        ]
        if any(not isinstance(half, list) for half in halves):
            return DECLINE  # one unrecognised half must not leave the other half applying alone
        return [spec for half in halves for spec in half]
    m = SELF_COST_GATED_RE.fullmatch(ctx.text)
    if m is None or bool(m.group("lead")) == bool(m.group("tail")) or not (m.group("n") or m.group("symbols")):
        return None
    gate = _cost_gate(m.group("lead") or m.group("tail"))
    if gate is None:
        return DECLINE  # an unrecognised condition must not discount unconditionally
    params: dict[str, Any] = {"affects": "self", "generic": int(m.group("n") or 0)}
    symbols = re.findall(r"[WUBRG]", m.group("symbols").upper())
    if symbols:
        if len(set(symbols)) != 1 or m.group("dir").lower() == "more":
            return DECLINE  # `colored` on a self static is one colour, and only a discount
        params["colored"] = {symbols[0]: len(symbols)}
    if m.group("dir").lower() == "more":
        params["increase"] = True
    return [EffectSpec("cost_reduction", {**params, **gate})]


def static_extra_land_drop(ctx: StaticContext) -> StaticResult:
    text = ctx.text
    m = EXTRA_LAND_DROP_RE.fullmatch(text)
    if m is not None:
        affects = "each_player" if m.group("subject").lower() == "each player" else "you"
        return [EffectSpec("extra_land_drop", {"affects": affects, "count": count_of(m.group("n"))})]
    return None
