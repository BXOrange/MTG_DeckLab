"""PAR-105: the standing "you may [play `<lands>` and] cast `<spells>` from the top of your library" family
(Elven Chorus, Assemble the Players, Korlessa, Nalia de'Arnise, Errant and Giada, Madame Web, Crystal Skull,
Johann, Summoning Materia — ~35 cards sharing one skeleton and varying along three axes):

* **which spells** — a noun phrase of card types / subtypes / "noncreature" / "colorless" / "historic", a
  keyword ("with flash or flying") or a bound ("with mana value N or greater", "with power N or less"),
  read through `dig.parse_criteria` into a `card_query` criteria dict;
* **which lands** — the same for "play snow lands", "play historic lands";
* **how often** — a leading "once each turn,".

The old closed-vocabulary row in `static_handlers` keeps the five phrasings it always read; this grammar is the
general fallback. Anything outside the vocabulary — a conditional ("as long as you control …"), a rider
("if you cast a spell this way, it gains haste"), a rarity ("common spells"), an alternative cost ("by
sacrificing a nonland permanent") — returns ``None`` and the line stays unclaimed rather than losing its
restriction. Pure data in, `EffectSpec`s out — no ``game/`` imports (the security boundary).
"""

from __future__ import annotations

import re
from typing import Optional

from ..spec import EffectSpec
from .dig import parse_criteria
from .clause_hooks import static_condition

#: Words `dig.parse_criteria` would read as a subtype (and so silently never match a real card) although
#: they name something else — a rarity. Refused so the line stays unclaimed.
_NOT_A_TYPE_WORDS = frozenset({"common", "uncommon", "rare", "mythic"})

#: RULE 122.1h: the counter kind a "finality counter" rider stamps on the permanent as it enters.
FINALITY_COUNTER = "finality"

_BODY_RE = re.compile(
    # The look permission is always part of the spec (``look``), so its own spelled-out lead is redundant (PAR-336,
    # Case of the Locked Hothouse: "you may look at the top card of your library any time, and you may play lands ...").
    r"(?:you may look at the top card of your library any time, and )?"
    r"(?P<once>once each turn, |once during each of your turns, )?you may (?P<body>.+?) from the top of your library",
    re.IGNORECASE,
)
_WITH_POWER_RE = re.compile(r"(?P<head>.*?)\s*with power (?P<n>\d+) or (?P<cmp>less|greater)\Z")
_WITH_MV_RE = re.compile(r"(?P<head>.*?)\s*with mana value (?P<n>\d+) or (?P<cmp>less|greater)\Z")
_WITH_KEYWORDS_RE = re.compile(r"(?P<head>.*?)\s*with (?P<kws>[a-z]+(?: or [a-z]+)*)\Z")
#: Keyword display names `Card.keywords` carries, for the "with flash or flying" phrase.
_KEYWORD_NAMES = {
    "flash": "Flash", "flying": "Flying", "haste": "Haste", "trample": "Trample", "deathtouch": "Deathtouch",
    "lifelink": "Lifelink", "vigilance": "Vigilance", "reach": "Reach", "menace": "Menace",
}


def spell_criteria(phrase: str) -> Optional[dict]:
    """"creature", "cleric, rogue, warrior, and wizard", "instant and sorcery", "spells with flash or flying",
    "creature spells with power 2 or less" → a criteria dict; ``None`` when any part is outside the
    vocabulary. ``phrase`` is the text between "cast" and "spells"/"spell" (empty = any spell)."""
    text = phrase.strip()
    bound: dict = {}
    power = _WITH_POWER_RE.fullmatch(text)
    if power is not None:
        bound["max_power" if power.group("cmp") == "less" else "min_power"] = int(power.group("n"))
        text = power.group("head").strip()
    mv = _WITH_MV_RE.fullmatch(text)
    if mv is not None:
        bound["max_mana_value" if mv.group("cmp") == "less" else "min_mana_value"] = int(mv.group("n"))
        text = mv.group("head").strip()
    keywords: list[str] = []
    kw = _WITH_KEYWORDS_RE.fullmatch(text)
    if kw is not None:
        for word in re.split(r"\s+or\s+", kw.group("kws")):
            if word not in _KEYWORD_NAMES:
                return None
            keywords.append(_KEYWORD_NAMES[word])
        text = kw.group("head").strip()
    # "spider spells and noncreature spells": the inner "spells" is the same noun, not a type word.
    text = re.sub(r"\s*\bspells?\b", "", text).strip()
    if any(word in _NOT_A_TYPE_WORDS for word in re.findall(r"[a-z]+", text)):
        return None
    if text:
        # "X and Y spells" lists alternatives here (a spell is one kind or the other), so the "and" is an
        # "or"; `parse_criteria` refuses a literal "and".
        listed = re.sub(r",\s*and\s+|\s+and\s+", ", or ", text)
        criteria = parse_criteria(f"{listed} cards")
        if criteria is None:
            return None
    else:
        criteria = {}
    if keywords:
        keyword_alts = [{"has_keyword": name} for name in keywords]
        criteria = (
            {"or": keyword_alts} if not criteria
            else {"or": [{**criteria, **alt} for alt in keyword_alts]}
        ) if len(keyword_alts) > 1 or criteria else {"has_keyword": keywords[0]}
    return {**criteria, **bound}


def _land_criteria(phrase: str) -> Optional[dict]:
    """"lands" / "historic lands" / "snow lands" → a criteria dict over the land card (always a land)."""
    words = phrase.strip()
    if words in ("", "lands", "land"):
        return {}
    match = re.fullmatch(r"(?P<adj>[a-z]+) lands?", words)
    if match is None or match.group("adj") in _NOT_A_TYPE_WORDS:
        return None
    # The card is a land by context, so the adjective alone is the criteria ("historic" → artifact,
    # legendary or Saga; "snow" → the Snow supertype).
    return parse_criteria(f"{match.group('adj')} cards")


def parse_top_library_permission(text: str) -> Optional[list[EffectSpec]]:
    """The `top_library_permission` spec for a whole normalised line, or ``None``."""
    match = _BODY_RE.fullmatch(text.strip().rstrip("."))
    if match is None:
        return None
    body = match.group("body").strip()
    params: dict = {"look": True}
    # "play lands", "play snow lands and cast snow spells", "cast spells", "play lands and cast creature spells"
    land_part = re.match(r"play (?P<lands>(?:[a-z]+ )?lands?)(?: and |\Z)", body)
    rest = body
    if land_part is not None:
        criteria = _land_criteria(land_part.group("lands"))
        if criteria is None:
            return None
        params["play_lands"] = True
        if criteria:
            params["land_criteria"] = criteria
        rest = body[land_part.end():].strip()
    if rest:
        cast = re.fullmatch(r"cast (?:an? )?(?:(?P<kind>.*?) )?spells?(?: with (?P<with>.+))?", rest)
        if cast is None:
            return None
        phrase = " ".join(
            part for part in (cast.group("kind") or "", f"with {cast.group('with')}" if cast.group("with") else "")
            if part
        )
        criteria = spell_criteria(phrase)
        if criteria is None:
            return None
        params["cast_spells"] = True
        if criteria:
            params["spell_criteria"] = criteria
    elif land_part is None:
        return None
    if match.group("once"):
        params["once_each_turn"] = True
        if match.group("once").startswith("once during"):
            # "Once during each of your turns" (Zefram Cochrane) is only usable on its controller's own turn,
            # unlike "once each turn" (RULE 500.1): the shared legacy gate `active_player_only` reads that.
            params["active_player_only"] = True
    return [EffectSpec("top_library_permission", params)]


#: "[Once during each of your turns, ]you may cast a `<kind>` spell from your graveyard[. If a spell cast this
#: way would be put into your graveyard, exile it instead.]" (Karador, Gisa and Geralf, Danitha, Kess) — the
#: graveyard sibling of the top-of-library permission above, onto `GraveyardCastPermissionEffect`.
_GRAVEYARD_SPELLS_RE = re.compile(
    r"(?P<once>once during each of your turns, )?you may cast (?:an? )?(?P<kind>.*?) spells? "
    r"from your graveyard"
    # Arcade Gannon: the mana value cap is a counter count on the permanent.
    r"(?: with mana value less than or equal to the number of (?P<cap>[a-z]+) counters on ~)?"
    # Maestros Ascendancy: RULE 601.2b the sacrifice is an additional cost of every cast through the grant.
    r"(?: by sacrificing (?P<sac>an? (?:creature|artifact|land|permanent)) in addition to paying its other costs)?"
    r"(?P<rider>\. if a spell cast this way would be put into your graveyard, exile it instead)?"
    r"(?P<counter>\. if you cast a spell this way, that [a-z ]+ enters with a finality counter on it)?",
    re.IGNORECASE,
)
#: "You may cast this card from your graveyard[ as long as `<condition>`| if `<condition>`]." (Gravecrawler,
#: Marang River Prowler, Oathsworn Vampire, Ebondeath, The Indomitable, Skaab Ruinator) — the card's own
#: standing permission; a condition outside the `static_conditions` vocabulary leaves the line unclaimed.
_GRAVEYARD_SELF_RE = re.compile(
    r"you may cast (?:this card|~) from (?P<zone>your graveyard|exile)"
    r"(?:\. if you do, it enters with a finality counter on it"
    r"|(?: by (?P<cost>.+?) in addition to paying its other costs)?"
    r"(?P<exclusive>, but not from anywhere else)?"
    r"(?: (?:as long as|if) (?P<cond>.+))?)",
    re.IGNORECASE,
)
#: RULE 601.2b/118.8: the additional costs a self cast permission may charge ("by discarding a card and paying 3 life in
#: addition to paying its other costs", Dragon Man, Demonic Embrace, Helbrute, Quilled Greatwurm, Wickerfolk Indomitable).
#: One gerund phrase per cost, joined by ", " / " and "; the closed vocabulary below is the only text that ever reaches
#: `parse_activation_cost` (via the normalised imperative), so nothing else is read as a cost.
_SELF_PERMISSION_COST_PIECES: tuple[tuple[re.Pattern, str], ...] = tuple(
    (re.compile(pattern, re.IGNORECASE), template) for pattern, template in (
        (r"paying (\d+) life", "pay {0} life"),
        (r"discarding (an?|\d+) cards?", "discard {0} card"),
        (r"sacrificing (an? (?:artifact or creature|creature|artifact|land))", "sacrifice {0}"),
        (r"exiling another (creature|artifact|land|instant|sorcery) card from your graveyard",
         "exile another {0} card from your graveyard"),
        (r"removing (\d+) counters from among creatures you control", "remove {0} counters from among creatures you control"),
    )
)


def _self_permission_additional_cost(phrase: str) -> Optional[str]:
    """The imperative cost text (``"pay 3 life, discard 1 card"``) for a self-permission cost phrase, or ``None``."""
    pieces = [piece.strip() for piece in re.split(r",\s*(?:and\s+)?|\s+and\s+", phrase.strip())]
    imperatives: list[str] = []
    for piece in pieces:
        for pattern, template in _SELF_PERMISSION_COST_PIECES:
            match = pattern.fullmatch(piece)
            if match is None:
                continue
            arg = match.group(1).lower()
            if template.startswith("discard"):
                count = 1 if arg in ("a", "an") else int(arg)
                imperatives.append(f"discard {count} card" + ("s" if count != 1 else ""))
            else:
                imperatives.append(template.format(arg))
            break
        else:
            return None
    return ", ".join(imperatives)


def parse_graveyard_cast_permission(text: str) -> Optional[list[EffectSpec]]:
    """The `graveyard_cast_permission` / `self_graveyard_or_exile_cast_permission` spec for a whole
    normalised line, or ``None``."""
    stripped = text.strip().rstrip(".")
    own = _GRAVEYARD_SELF_RE.fullmatch(stripped)
    if own is not None:
        params: dict = {"zones": ["graveyard" if own.group("zone") == "your graveyard" else "exile"]}
        if "finality counter" in stripped:
            # RULE 122.1h: "if you do, it enters with a finality counter on it" (Storied Veteran) — the entry rider
            # of casting through this very permission.
            params["enters_with_counter"] = FINALITY_COUNTER
        if own.group("cost"):
            cost = _self_permission_additional_cost(own.group("cost"))
            if cost is None:
                return None
            params["additional_cost"] = cost
        if own.group("exclusive"):
            # RULE 601.3: the permission is the only way this card is cast -- not from hand or any other zone.
            params["exclusive"] = True
        if own.group("cond"):
            condition = static_condition(own.group("cond"))
            if condition is None:
                return None
            params["active_if"] = condition
        return [EffectSpec("self_graveyard_or_exile_cast_permission", params)]
    spells = _GRAVEYARD_SPELLS_RE.fullmatch(stripped)
    if spells is None:
        return None
    kind = (spells.group("kind") or "").strip()
    criteria = spell_criteria(kind)
    if criteria is None or (not criteria and not spells.group("once")):
        return None
    params = {"permanent_only": False, "once_per_turn": bool(spells.group("once"))}
    if spells.group("once"):
        params["only_your_turn"] = True
    if spells.group("cap"):
        params["max_mana_value_counter"] = spells.group("cap")
    if spells.group("sac"):
        params["sacrifice_type"] = spells.group("sac").split(" ", 1)[1]
    if criteria:
        params["spell_criteria"] = criteria
    if spells.group("counter"):
        params["enters_with_counter"] = FINALITY_COUNTER
    if spells.group("rider"):
        params["exile_if_would_be_put_into_graveyard"] = True
    return [EffectSpec("graveyard_cast_permission", params)]
