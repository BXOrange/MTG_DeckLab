"""PAR-299: the standing "you may pay `<cost>` rather than pay the mana cost for `<spells>` you cast" grant (RULE 118.9).

Fist of Suns / Jodah / Leyline of Mutation ({W}{U}{B}{R}{G}), Rooftop Storm (Zombie creature spells for {0}),
Runeforge Champion (Rune spells for {1}), Kentaro ({X} = the spell's mana value), and the once-per-turn siblings
As Foretold, Darksteel Monolith, Dragon's Smile, Tlincalli Hunter. One grammar, three axes: which spells (a
`card_query` criteria dict through `library_permission.spell_criteria`), where the spell is cast from, and how often.
Anything outside the closed vocabulary below returns ``None`` and the line stays unclaimed. Pure data in,
`EffectSpec`s out -- no ``game/`` imports (the security boundary)."""

from __future__ import annotations

import re
from typing import Optional

from ..spec import EffectSpec
from .library_permission import spell_criteria

_GRANT_RE = re.compile(
    r"(?P<once>once (?:each turn|during each of your turns), )?"
    r"you may pay (?P<cost>(?:\{[a-z0-9]+\})+) rather than pay the mana cost for (?:an? )?(?P<what>[a-z ]*?)\s*spells? you cast"
    r"(?: from (?P<zone>your hand|exile))?"
    r"(?: with mana value x or less, where x is the number of (?P<kind>[a-z]+) counters on ~"
    r"|(?P<is_mv>, where x is that spell's mana value))?",
    re.IGNORECASE,
)
_ZERO_COST = "{0}"
_MANA_VALUE_X = "{x}"


def parse_granted_alt_cast_cost(text: str) -> Optional[list[EffectSpec]]:
    """The `granted_alt_cast_cost` spec for a whole normalised line, or ``None``."""
    match = _GRANT_RE.fullmatch(text.strip().rstrip("."))
    if match is None:
        return None
    criteria = spell_criteria(match.group("what"))
    if criteria is None:
        return None
    cost = match.group("cost").lower()
    params: dict = {}
    if match.group("is_mv"):
        if cost != _MANA_VALUE_X:
            return None
        params["mana_cost_is_mv"] = True
    elif cost == _ZERO_COST:
        params["zero_mana"] = True
    elif "x" in cost:
        return None  # an X in the granted cost needs its own announcement; only the "mana value" form is modelled
    else:
        params["mana_cost"] = cost.upper()
    if criteria:
        params["spell_criteria"] = criteria
    if match.group("kind"):
        params["max_mana_value_counter"] = match.group("kind")
    if match.group("zone"):
        params["from_hand" if match.group("zone") == "your hand" else "from_exile"] = True
    if match.group("once"):
        params["once_per_turn"] = True
        if "your turns" in match.group("once"):
            params["only_your_turn"] = True
    return [EffectSpec("granted_alt_cast_cost", params)]


_FREE_CAST_RE = re.compile(
    r"(?:(?P<once>once (?:each turn|during each of your turns)), )?you may cast (?:an? )?(?P<what>[a-z, ]*?)\s*spells? "
    r"(?P<hand>from your hand )?without paying (?:its|their) mana costs?",
    re.IGNORECASE,
)


def parse_granted_free_cast(text: str) -> Optional[list[EffectSpec]]:
    """"Once during each of your turns, you may cast `<kind>` spells from your hand without paying its mana cost."
    (Vision, Spectral Synthezoid; Zaffai and the Tempests) -> the `free_cast_permission` spec, or ``None``. PAR-299 round 4:
    the unlimited standing form "You may cast [<kind>] spells [from your hand] without paying their mana costs."
    (Omniscience, Dracogenesis) is the same spec without the once-per-turn cap."""
    match = _FREE_CAST_RE.fullmatch(text.strip().rstrip("."))
    if match is None:
        return None
    criteria = spell_criteria(match.group("what"))
    if criteria is None:
        return None
    if match.group("once") and not match.group("hand"):
        return None  # the once-per-turn forms printed so far all name the hand
    params: dict = {}
    if match.group("once"):
        params.update(once_per_turn=True)
    if match.group("hand"):
        params["from_hand"] = True
    if criteria:
        params["spell_criteria"] = criteria
    if match.group("once") and "your turns" in match.group("once"):
        params["only_your_turn"] = True
    return [EffectSpec("free_cast_permission", params)]
