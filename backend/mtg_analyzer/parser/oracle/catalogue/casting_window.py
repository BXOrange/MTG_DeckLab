"""PAR-167: the casting window after an exile clause -- "Exile the top N cards of your library. Until end of turn,
you may cast spells from among them [without paying their mana costs]." (Narset, Enlightened Master; Dream
Pillager-, Eager Flameguide- and Hostage Taker-shaped bodies).

The pair is parsed as one clause so the pronoun ("that card", "them", "the exiled cards") can only ever name what the
first sentence exiled; the first sentence is handed back to the caller's ``match_clause`` (any exile clause the
catalogue already reads, restricted to the exiling effect types) and only the second sentence is parsed here, along
its independent axes:

* **pool** -- one card ("that card", "it") or the whole batch ("them", "the exiled cards"), narrowed to "`<type>`
  spells" / "a `<type>` spell [with mana value N or less] from among them";
* **verb** -- cast (spells only) or play (lands too);
* **cost** -- normal, "without paying its mana cost" (RULE 118.9), or the any-colour / any-type mana rider (RULE 605.1a);
* **permission** -- no window word is a one-resolution offer (RULE 608.2g); "this turn" / "until end of turn", "until
  the end of your next turn" and "for as long as it remains exiled" are windows.

Pure data in, `EffectSpec`s out (no ``game/`` imports: the security boundary).
"""

from __future__ import annotations

import re
from typing import Callable, Optional

from ..spec import EffectSpec
from .characteristic_phrase import parse_object_phrase
from .clause_reading import EXILE_POOL
from .count_phrase import parse_count_phrase
from .duration_phrase import CONDITIONAL_DURATION_PATTERN, condition_phrase

#: First-sentence effect types that really exile cards this resolution (`GameContext.exiled_objects`).
_EXILING_TYPES = frozenset({"exile_top_of_library", "exile", "exile_random_graveyard_card"})

_WINDOW = (
    r"this turn|until (?:the )?end of turn|until the end of your next turn|until your next end step|until your next upkeep|during your next turn|"
    rf"for as long as (?:(?:that card|they|it) remain(?:s)? exiled|{CONDITIONAL_DURATION_PATTERN})"
)
_PLURAL_POOL = r"them|those cards|the exiled cards|those exiled cards|cards exiled this way|the cards exiled this way"
#: PAR-214: "the exiled card" names the one card of a single-card exile as plainly as "that card" does.
_SINGULAR_POOL = r"that card|it|the exiled card|that exiled card"
#: "`<type>` spells" words -> the `combat.matches_object_filter` fragment they mean.
_TYPE_FILTERS: dict[str, dict] = {
    "creature": {"card_type": "creature"},
    "noncreature": {"without_card_type": "creature"},
    "artifact": {"card_type": "artifact"},
    # PAR-292 M23 (Herald of Amity): "an Aura spell" -- Aura is an enchantment subtype (RULE 303.4), not a card type.
    "aura": {"subtype": "aura"},
    "instant": {"card_type": "instant"},
    "sorcery": {"card_type": "sorcery"},
    "instant or sorcery": {"card_type_any": ["instant", "sorcery"]},
    "instant and sorcery": {"card_type_any": ["instant", "sorcery"]},
    "instant and/or sorcery": {"card_type_any": ["instant", "sorcery"]},
    "permanent": {"card_type_any": ["artifact", "battle", "creature", "enchantment", "planeswalker"]},
}
_TYPE_WORD = "|".join(sorted(map(re.escape, _TYPE_FILTERS), key=len, reverse=True))
#: PAR-292 M23: "cast up to two sorcery spells from among them": the count words a casting window caps its casts with.
_UP_TO_WORDS = {"one": 1, "two": 2, "three": 3}
_UP_TO_WORD = r"\d+|" + "|".join(_UP_TO_WORDS)
#: PAR-292 M23, RULE 401.4 / 608.2c: "[Then] put the rest | the exiled cards not cast this way on the bottom of your
#: library in a random order." behind a resolution-local window over your own exiled cards.
_REST_TO_BOTTOM = (
    r"(?:\.\s+(?:then )?put (?:the rest|the exiled cards not cast this way|the cards not cast this way) "
    r"on the bottom of your library in a random order)"
)
_WILD_TAIL = (
    r"(?P<wild>,? and (?:you may spend mana as though it were mana of any (?P<wild_what>color|type) to cast "
    r"(?:that|those) spells?|mana of any (?P<wild_what2>color|type) can be spent to cast (?:(?:that|those) spells?|it|them)))"
)

#: RULE 118.9: "If you cast a spell this way, pay life equal to its mana value rather than pay its mana cost" -- the
#: alternative cost a temporary play window can carry (Inside Information, Xander's Pact, Nashi).
LIFE_PAYMENT_RIDER = (
    r"if you cast a spell this way, pay life equal to (?:its|that spell's) mana value rather than pay(?:ing)? its mana cost"
)

_CAST_PAIR_RE = re.compile(
    r"(?P<exile>(?:exile|mill|reveal|target (?:player|opponent) mills|each opponent (?:mills|exiles)) [^.]+?)(?:\.\s+|, then (?:you may )?)"
    # PAR-214: "If it's a Goblin or an artifact card, you may play it this turn." -- for a one-card pool the condition
    # on the card is the pool's filter (nothing else is in the pool to be told apart from it).
    r"(?:if (?:it(?:'s| is)|that card is) (?:an? )?(?P<cond>[^,.]+?)(?: card)?, )?"
    rf"(?:(?P<pre>{_WINDOW}), )?(?:you may )?(?:(?P<look>look at and) )?(?P<verb>cast|play) "
    r"(?:"
    rf"(?P<singular>{_SINGULAR_POOL})"
    rf"|(?P<plural>{_PLURAL_POOL})"
    r"|(?:(?P<quant>an?|any number of|up to (?P<upto>" + _UP_TO_WORD + r")) )?(?:(?P<type>" + _TYPE_WORD + r") )?(?P<spell>spells?)"
    r"(?: with mana value (?P<cap>\d+|x) or less)? "
    rf"from among (?:{_PLURAL_POOL})"
    r")"
    r"(?P<free_before> without paying (?:its|their) mana costs?)?"
    rf"(?P<post> (?:{_WINDOW}))?"
    r"(?P<free> without paying (?:its|their) mana costs?)?"
    rf"(?:{_WILD_TAIL})?"
    # RULE 118.9 (Inside Information, Xander's Pact): the rider substitutes life equal to the spell's mana value.
    rf"(?:\.\s+(?P<life>{LIFE_PAYMENT_RIDER}))?"
    # PAR-325 (Radiant Scrollwielder, Storm of Memories): RULE 614.1 "If [a|that] spell [cast this way] would be put into
    # [a|your] graveyard, exile it instead." -- the replacement belongs to the one spell the window lets be cast.
    r"(?:\.\s+(?P<instead>if (?:a|that) spell(?: cast this way)? would be put into (?:a|your) graveyard, exile it instead))?"
    rf"(?P<bottom>{_REST_TO_BOTTOM})?"
    r"\.?",
    re.IGNORECASE,
)


#: PAR-292 M26, RULE 701.20 / 406.3: "Look at the top card of <that / each player's> library, then exile it [them] face down."
#: The look is private to the exiler and the exile is face down, so the pair reads as the face-down top exile it ends in.
_LOOK_THEN_EXILE_RE = re.compile(
    r"^look at the top card of (?P<library>[^.,]+?'s library)(?:,| and) (?:then )?exile (?:it|those cards) face down(?=\.)",
    re.IGNORECASE,
)


def parse_exile_cast_window(
    text: str, match_clause: Callable[..., Optional[list[EffectSpec]]],
) -> Optional[list[EffectSpec]]:
    """An exile, mill or single-card reveal plus its play window; unknown axes fail closed."""
    text = _LOOK_THEN_EXILE_RE.sub(lambda lead: f"exile the top card of {lead.group('library')} face down", text.strip())
    m = _CAST_PAIR_RE.fullmatch(text.strip())
    if m is None:
        return None
    is_reveal = m.group("exile").lower() == "reveal the top card of your library"
    exile = ([EffectSpec("reveal_top", {"whose": "you"})] if is_reveal
             else match_clause(m.group("exile")))
    if not exile or len(exile) != 1 or exile[0].type not in _EXILING_TYPES | {"mill", "reveal_top"}:
        return None
    # A face-down exile is only the top exile of a library (RULE 406.3): it is the exiler who may look at it. Several
    # cards ("exile the top two cards of target opponent's library face down", Expensive Taste) read only with the
    # explicit "look at and play" right; a bare "cast spells from among them" over a face-down batch stays refused.
    if exile[0].params.get("face_down") and (
        exile[0].type != "exile_top_of_library" or exile[0].params.get("position", "top") != "top"
        or (exile[0].params.get("count", 1) != 1 and not m.group("look"))
    ):
        return None
    # "You may look at and play those cards" (RULE 406.3): the look is the exiler's own right over its face-down exile, so
    # it needs a face-down pool to say anything.
    if m.group("look") and not exile[0].params.get("face_down"):
        return None
    is_mill = exile[0].type == "mill"
    # The PAR-163 window row already owns "[until the end of your next turn,] you may play/cast that card [...]" after
    # an exile clause; keep its spec rather than restating it here.
    earlier = match_clause(text.strip()[len(m["exile"]):].lstrip(". ").rstrip("."))
    # PAR-169: only for an exile that leaves its cards as the previous clause's referent (`ExileEffect`); a library
    # exile (`exile_top_of_library`) records exact zone visits instead, which `cast_window_exiled_pool` reads.
    if (not is_mill and not is_reveal and earlier and len(earlier) == 1 and earlier[0].type == "grant_play_window_previous_exiled"
            and exile[0].type != "exile_top_of_library"):
        return [exile[0], earlier[0]]
    window = (m.group("pre") or "").strip(), (m.group("post") or "").strip()
    if window[0] and window[1]:
        return None  # one window phrase only
    word = window[0] or window[1]
    verb = m.group("verb").lower()
    if m["free"] and m["free_before"]:
        return None
    free = bool(m["free"] or m["free_before"])
    wild = m.group("wild_what") or m.group("wild_what2")
    if free and wild:
        return None
    params: dict = {}
    if verb == "cast":
        params["only_spells"] = True
    if m.group("instead"):
        # Only a cast spell can be "put into a graveyard"; a played land never is. One card, one spell.
        if verb != "cast" or not m.group("singular"):
            return None
        params["exile_instead"] = True
    # A singular pronoun must name exactly one produced card.
    single = (is_reveal or (is_mill and exile[0].params.get("count") == 1
                           and not exile[0].params.get("selector"))
              or (not is_mill and _exiles_one_card(exile[0])))
    if m.group("singular") and not single:
        return None
    card_filter: dict = {}
    any_number = False
    if m.group("cond"):
        # Only a single exiled card can be "it"; a pool-wide condition is not a filter on any card among many.
        if not m.group("singular") or not single:
            return None
        condition = parse_object_phrase(m.group("cond").lower() + " card")
        if condition is None or condition[1] is not None:
            return None
        card_filter.update(condition[0])
    if m.group("type"):
        card_filter.update(_TYPE_FILTERS[m.group("type").lower()])
    if m.group("cap"):
        card_filter["max_mana_value"] = "x" if m.group("cap").lower() == "x" else int(m.group("cap"))
    quant = (m.group("quant") or "").lower()
    up_to = None
    if m.group("upto"):
        raw = m.group("upto").lower()
        up_to = _UP_TO_WORDS.get(raw) or int(raw)
        if up_to < 1:
            return None
    if m.group("spell"):
        # "a spell" is one cast, a bare "spells" / "any number of spells" is the whole selection.
        if (m.group("spell").lower() == "spell") != (quant in ("a", "an") or up_to == 1):
            return None
    if quant == "any number of" or (m.group("spell") or "").lower() == "spells":
        any_number = True
    one_of = quant in ("a", "an") or up_to == 1
    if not word:
        # RULE 608.2g: no duration word -- offer spells and land plays only during this resolution.
        params["resolution_local"] = True
        if any_number or (m.group("plural") and not one_of):
            params["any_number"] = True
        if up_to is not None and up_to > 1:
            params["max_casts"] = up_to  # RULE 608.2g: "up to two" is the most casts this resolution offers
    else:
        if one_of or up_to:
            return None  # "a spell" from a window cannot be limited to one cast
        lowered = word.lower()
        if lowered in ("this turn", "until end of turn", "until the end of turn"):
            params["same_turn_only"] = True
        elif lowered.startswith("for as long as"):
            condition = condition_phrase(lowered[len("for as long as "):])
            if condition:
                # A pronoun here names the exile pool, never a battlefield object.
                if condition.get("of") == "affected" or condition.get("kind") in ("source_attached_to_affected", "captured_player_is_monarch"):
                    return None
                params.update(duration="for_as_long_as", condition=condition)
            else:
                params["standing"] = True
        elif lowered in ("until your next end step", "until your next upkeep", "during your next turn"):
            params["duration"] = {"until your next end step": "your_next_end_step",
                "until your next upkeep": "your_next_upkeep", "during your next turn": "during_your_next_turn"}[lowered]
        # "until the end of your next turn" is the effect's default window.
    if is_mill or is_reveal:
        if word.lower().startswith("for as long as"):
            return None  # "remains exiled" cannot describe these pools.
        if is_reveal and not m.group("singular"):
            return None
        params["pool_zone"] = "library" if is_reveal else "graveyard"
    if m.group("bottom"):
        # Only the own-library top exile's batch is "the rest": a milled, revealed or windowed pool has no such tail.
        if (exile[0].type != "exile_top_of_library" or exile[0].params.get("player_selector") != "controller"
                or exile[0].params.get("position", "top") != "top" or not params.get("resolution_local")):
            return None
        params["rest_to_bottom"] = True
    if exile[0].params.get("face_down"):
        params["face_down_pool"] = True  # the window names the cards that very exile turned face down (RULE 406.3)
    if card_filter:
        params["card_filter"] = card_filter
    if m.group("life"):
        # A windowed grant only: a resolution-local offer has no per-card permission to carry the alternative cost, and
        # the rider replaces the mana cost, which "without paying" / "instead" riders already settle differently.
        if params.get("resolution_local") or free or m.group("instead") or is_mill or is_reveal:
            return None
        params["life_payment"] = True
    if free:
        params["free"] = True
    if wild:
        params["mana_wildcard"] = wild.lower()
    return [exile[0], EffectSpec("cast_window_exiled_pool", params)]


_PLURAL_PRONOUN_RE = re.compile(rf"\b(?:{_PLURAL_POOL})\b")
_TRAILING_SPELL_KIND_RE = re.compile(rf" if it(?:'s| is) an? (?P<type>{_TYPE_WORD}) spell$", re.IGNORECASE)


def parse_pick_cast_window(
    sentence: str, match_clause: Callable[..., Optional[list[EffectSpec]]],
) -> Optional[list[EffectSpec]]:
    """PAR-292 M12: the casting window after a dig's exile pick ("... you may exile a creature card from among them. ...
    Until end of turn, you may cast the exiled card [without paying its mana cost]") -- the same pair grammar as
    `parse_exile_cast_window` with a one-card synthetic exile in front, whose pool is the ONE card the pick exiled
    (`from_previous`: `GameContext.previous_targets`, RULE 400.7). Only a singular pronoun reads (the pick is one card)."""
    if _PLURAL_PRONOUN_RE.search(sentence):
        return None  # a one-card pick has no "them" / "those cards" to cast
    producer = EffectSpec("exile_top_of_library", {"count": 1, "player_selector": "controller"})

    def synthetic(clause: str) -> Optional[list[EffectSpec]]:
        return [producer] if clause == "exile the batch" else None

    # "..., you may cast it if it's a creature spell" (Vivien, Champion of the Wilds): the trailing condition narrows what
    # the one card may be cast as, i.e. the window's card filter (a card that is not a creature spell is never castable).
    trailing = _TRAILING_SPELL_KIND_RE.search(sentence)
    if trailing is not None:
        sentence = sentence[:trailing.start()]
    specs = parse_exile_cast_window("exile the batch. " + sentence, synthetic)
    if specs is None or len(specs) != 2 or specs[1].type != "cast_window_exiled_pool":
        return None
    window = specs[1]
    if trailing is not None:
        if window.params.get("card_filter") or not window.params.get("only_spells"):
            return None
        return [EffectSpec("cast_window_exiled_pool", {
            **window.params, "from_previous": True, "card_filter": dict(_TYPE_FILTERS[trailing.group("type").lower()]),
        })]
    if window.params.get("pool_zone") or window.params.get("any_number") or window.params.get("linked"):
        return None
    return [EffectSpec("cast_window_exiled_pool", {**window.params, "from_previous": True})]


def _exiles_one_card(spec: EffectSpec) -> bool:
    """Whether the exile clause moves exactly one card ("that card" would name it)."""
    if spec.type == "exile_top_of_library":
        return (
            spec.params.get("count") == 1
            # "that player's library" (PAR-292 M26) is one resolved player (`player` operand), as a target is.
            and (spec.params.get("player_selector") in ("controller", "target") or spec.params.get("player") is not None)
            and spec.params.get("position", "top") == "top"
        )
    params = spec.params
    return not params.get("selector") and params.get("count", 1) == 1 and not params.get("any_number")


# --- the free cast from your hand / graveyard, one resolution --------------------------------------------------

_COLOR_LETTERS = {"white": "W", "blue": "U", "black": "B", "red": "R", "green": "G"}
#: "`<type>` spell(s)/card(s)" words -> the `card_query` fragment they mean.
CARD_TYPE_CRITERIA: dict[str, dict] = {
    "sorcery": {"type": "sorcery"},
    "instant": {"type": "instant"},
    "instant or sorcery": {"type": ["instant", "sorcery"]},
    "instant and/or sorcery": {"type": ["instant", "sorcery"]},
    "artifact": {"type": "artifact"},
    "creature": {"type": "creature"},
    "noncreature": {"without_type": "creature"},
    "permanent": {"type": ["artifact", "battle", "creature", "enchantment", "land", "planeswalker"]},
}
CARD_TYPE_WORD = "|".join(sorted(map(re.escape, CARD_TYPE_CRITERIA), key=len, reverse=True))
#: A mana-value cap: "N or less", "X or less" (with a trailing "where x is …"), "less than or equal to <amount>" and
#: the exact "equal to <amount>"; the amount is "that damage" or any quantity `count_phrase.parse_amount_phrase` reads.
_AMOUNT_PHRASE = r"that damage|(?:the|twice|\d+ plus) [a-z0-9+/'{} ,~-]+?"
_MV_CAP = (
    r"(?:(?P<lit>\d+) or less|(?P<xcap>x) or less|less than or equal to (?P<le>" + _AMOUNT_PHRASE + r")"
    r"|equal to (?P<eq>" + _AMOUNT_PHRASE + r"))"
)
#: The same grammar with its groups anonymous: it appears twice in the clause pattern (before and after the zone) and
#: is re-read with names by `parse_free_cast_zone`.
_MV_CAP_ANON = re.sub(r"\(\?P<\w+>", "(?:", _MV_CAP)
_MV_CAP_RE = re.compile(_MV_CAP, re.IGNORECASE)
_FREE_CAST_ZONE_RE = re.compile(
    r"(?:you may )?cast (?:(?P<quant>an?|any number of) )?(?:(?P<color>white|blue|black|red|green) )?"
    rf"(?:(?P<type>{CARD_TYPE_WORD}) )?(?P<noun>spells?|cards?)"
    rf"(?: with mana value (?P<cap_a>{_MV_CAP_ANON}))? from your (?P<zone>hand|graveyard)"
    rf"(?: with mana value (?P<cap_b>{_MV_CAP_ANON}))? without paying (?:its|their) mana costs?"
    r"(?:, where x is (?P<xamt>[^.]+))?\.?",
    re.IGNORECASE,
)
_TRIGGER_AMOUNT = {"kind": "trigger_event", "field": "amount"}


def parse_free_cast_zone(
    text: str, parse_amount: Callable[[str], object],
) -> Optional[list[EffectSpec]]:
    """"[You may] cast `<a / any number of>` `<type>` spell(s) from your hand/graveyard [with mana value `<cap>`] without
    paying its mana cost" as one resolution's `free_cast_from_hand` offer (RULE 608.2g, 118.9)."""
    m = _FREE_CAST_ZONE_RE.fullmatch(text.strip())
    if m is None:
        return None
    quant = (m.group("quant") or "").lower()
    noun = m.group("noun").lower()
    if (noun.endswith("s")) == (quant in ("a", "an")):
        return None  # "a spell" / "any number of spells": the noun's number must agree with the quantity
    if m.group("quant") is None:
        return None  # a bare plural does not specify how many resolution-local casts to offer
    cap_a, cap_b = m.group("cap_a"), m.group("cap_b")
    if cap_a and cap_b:
        return None
    zone = m.group("zone").lower()
    params: dict = {"zones": [zone], "during_resolution": True}
    criteria: dict = {}
    if m.group("type"):
        criteria.update(CARD_TYPE_CRITERIA[m.group("type").lower()])
    if m.group("color"):
        criteria["color"] = _COLOR_LETTERS[m.group("color").lower()]
    if m.group("noun").lower().startswith("card") and zone == "hand":
        return None  # a card in hand is cast as a spell; the "card" wording is the graveyard's
    if criteria:
        params["card_criteria"] = criteria
    if quant == "any number of":
        params["arm_all"] = True
    cap = cap_a or cap_b
    if cap:
        cm = _MV_CAP_RE.fullmatch(cap)
        if cm is None:
            return None
        if cm.group("lit"):
            params["max_mana_value"] = int(cm.group("lit"))
        elif cm.group("xcap"):
            amount = parse_amount(m.group("xamt") or "")
            if not amount:
                return None
            params["max_mana_value_amount"] = {"kind": "count_selector", "selector": amount}
        else:
            phrase = (cm.group("le") or cm.group("eq")).lower()
            if phrase == "that damage":
                params["max_mana_value_amount"] = dict(_TRIGGER_AMOUNT)
            else:
                amount = parse_amount(phrase)
                if not amount:
                    return None
                params["max_mana_value_amount"] = {"kind": "count_selector", "selector": amount}
            if cm.group("eq"):
                params["exact_mana_value"] = True
    if m.group("xamt") and not (cap and _MV_CAP_RE.fullmatch(cap).group("xcap")):
        return None
    return [EffectSpec("free_cast_from_hand", params)]


# --- "until end of turn, you may play lands and cast spells from your graveyard" ---------------------------------

#: The player-scoped turn window `graveyard_play_permission_this_turn` stamps (lands and spells both), and the
#: turn-long "would be put into your graveyard from anywhere, exile it instead" replacement that usually rides along.
_GRAVEYARD_PLAY_WINDOW_RE = re.compile(
    r"(?:(?P<pre>until end of turn), )?(?:you may )?play lands and cast spells from your graveyard"
    r"(?P<post> (?:until end of turn|this turn))?"
    r"(?:\.?\s*(?P<redirect>if a card would be put into your graveyard from anywhere this turn, "
    r"exile (?:that card|it) instead))?\.?",
    re.IGNORECASE,
)
_GRAVEYARD_REDIRECT_RE = re.compile(
    r"if a card would be put into your graveyard from anywhere this turn, exile (?:that card|it) instead\.?",
    re.IGNORECASE,
)


_GRAVEYARD_CAST_POOL_RE = re.compile(
    r"(?:(?P<pre>until end of turn), )?(?:you may )?cast "
    rf"(?:(?P<type>{CARD_TYPE_WORD}|instant and sorcery) )?spells from (?P<scope>your|any) graveyard"
    r"(?P<post> (?:until end of turn|this turn))?"
    r"(?P<free> without paying their mana costs)?"
    r"(?:\.\s*if a spell cast this way would be put into a graveyard, (?P<rider>exile it instead))?\.?",
    re.IGNORECASE,
)


def parse_graveyard_play_window(text: str) -> Optional[list[EffectSpec]]:
    """The turn-long graveyard play permission (and its exile replacement) or the replacement alone."""
    stripped = text.strip()
    pool = _GRAVEYARD_CAST_POOL_RE.fullmatch(stripped)
    if pool:
        if bool(pool.group("pre")) == bool(pool.group("post")):
            return None
        params = {"any_graveyard": pool.group("scope").lower() == "any"}
        kind = pool.group("type")
        if kind:
            params["spell_criteria"] = dict(CARD_TYPE_CRITERIA[
                "instant or sorcery" if kind.lower() == "instant and sorcery" else kind.lower()
            ])
        if pool.group("free"):
            return None  # free dynamic pools need a cost override, not only a zone permission
        if pool.group("rider"):
            params["exile_if_would_be_put_into_graveyard"] = True
        return [EffectSpec("graveyard_cast_pool_this_turn", params)]
    if _GRAVEYARD_REDIRECT_RE.fullmatch(stripped):
        return [EffectSpec("graveyard_redirect_to_exile_this_turn", {})]
    m = _GRAVEYARD_PLAY_WINDOW_RE.fullmatch(stripped)
    if m is None or bool(m.group("pre")) == bool(m.group("post")):
        return None  # exactly one window phrase: without one the permission is a standing static, not this turn's
    specs = [EffectSpec("graveyard_play_permission_this_turn", {})]
    if m.group("redirect"):
        specs.append(EffectSpec("graveyard_redirect_to_exile_this_turn", {}))
    return specs


# --- "exile cards from the top of your library until you exile a nonland card. You may cast that card ..." -------

DIG_PREDICATES: dict[str, dict] = {
    "a nonland": {"without_type": "land"},
    "an instant or sorcery": {"type": ["instant", "sorcery"]},
    "a creature": {"type": "creature"},
    "an artifact": {"type": "artifact"},
    # PAR-292 M20 (Plargg, Dean of Chaos): the comma list is two plain qualifiers, not an alternative.
    "a nonlegendary, nonland": {"without_type": "land", "nonlegendary": True},
}
#: PAR-292 M20: the dug card's quality may also be a mana-value cap ("a nonland card with mana value 3 or less", Treasure
#: Keeper); the closed table above keeps its own spelling so every earlier parse is unchanged.
_DIG_CAST_PREDICATE = (
    "(?P<pred>" + "|".join(map(re.escape, DIG_PREDICATES)) + r")(?: card with mana value (?P<cap>\d+) or less)?"
)
_DIG_CAST_RE = re.compile(
    r"(?P<who>exile|reveal|target opponent exiles|that player exiles) cards from the top of (?P<lib>your|their) library "
    r"until (?:you|they) (?P<verb>exile|reveal) " + _DIG_CAST_PREDICATE + r"(?: card)?\.\s+"
    r"(?:(?:(?P<window>until end of turn), )?(?:you may )?cast (?:that card|the exiled card) "
    r"without paying its mana cost"
    # PAR-261 (Exploratory Mission): "you may play that card this turn" -- the own-library hit stays in exile under
    # the ordinary this-turn play permission (lands included, mana cost paid).
    r"|(?P<play>you may play that card this turn))\.?"
    # PAR-292 M20, RULE 401.4: "Then <that player> puts the exiled cards that weren't cast this way on the bottom of
    # <their | that | your> library in a random order." The hit (when not cast) goes down with the rest.
    r"(?:\s+(?:then )?(?:that player )?puts? (?:all )?(?:the )?(?P<restword>exiled|revealed) cards "
    r"(?:that weren't|not) cast this way on the bottom of (?P<owner>your|their|that) library in a random order\.?)?",
    re.IGNORECASE,
)


def parse_dig_cast_free(text: str, *, event_player: bool = False) -> Optional[list[EffectSpec]]:
    """The exile-until dig whose hit its digger / the controller may cast for free: during this resolution
    (RULE 608.2g) or, with "until end of turn", through the free cast window; an uncast hit stays exiled, or, with the
    printed "put the exiled cards that weren't cast this way on the bottom ... in a random order", goes to the bottom of
    the dug library with the rest. ``event_player`` reads "that player exiles" as the firing event's player (the
    caller proved the clause sits under a trigger that names one)."""
    m = _DIG_CAST_RE.fullmatch(text.strip())
    if m is None:
        return None
    who = m.group("who").lower()
    that_player = who.startswith("that")
    if that_player != event_player:
        return None
    opponent = who.startswith("target") or that_player
    if opponent != (m.group("lib").lower() == "their") or (who == "reveal") != (m.group("verb").lower() == "reveal"):
        return None  # "exile ... your library" / "<they> exile ... their library" / "reveal ... you reveal" only
    if m.group("play") and opponent:
        return None  # only the digger's own "you may play that card" is the play-window grammar
    tail = m.group("restword") is not None
    if (who == "reveal") and (not tail or m.group("restword").lower() != "revealed"):
        return None  # a bare reveal leaves the rest where it was: not this dig
    if tail and (m.group("restword").lower() == "revealed") != (who == "reveal"):
        return None
    if tail and (m.group("owner").lower() == "your") == opponent:
        return None  # the bottom is the dug library: "your" for the own dig, "their" / "that" for another player's
    criteria = dict(DIG_PREDICATES[m.group("pred").lower()])
    if m.group("cap"):
        if m.group("pred").lower() not in ("a nonland", "a nonlegendary, nonland"):
            return None
        criteria["max_mana_value"] = int(m.group("cap"))
    params: dict = {
        "criteria": criteria,
        "hit_destination": ("play_window" if m.group("play")
                            else "cast_free_window" if m.group("window") else "cast_during_resolution"),
        "rest_destination": "exile", "uncast_hit": "stay",
    }
    if tail:
        if m.group("window") or m.group("play"):
            return None
        params.update(rest_destination="library_bottom_random", uncast_hit="library_bottom")
    if that_player:
        # The row stamps the `event_player_events` marker, so the gate keeps this only under a damage head naming a player.
        params.update(digger="event_player", caster="controller")
    elif opponent:
        params.update(digger="facing", caster="controller", target_kind="opponent")
    elif m.group("window"):
        return None  # a window over one's own dig is the pool-window grammar's, with its own pool
    if who == "reveal":
        params["reveal"] = True  # RULE 701.20a vs 406.1: a revealing dig leaves the cards in the library (BUG-81)
    return [EffectSpec("dig_until", params)]


# --- "Exile target <card> from a graveyard. Copy it. You may cast the copy [without paying its mana cost]." -------

_COPY_CAST_RE = re.compile(
    # PAR-325: "[Mill N cards, then] exile <a card | N cards> at random from your graveyard. [Choose <a card phrase> from
    # among them and] copy it." (Wondrous Crucible, Capricious Hellraiser).
    r"(?P<exile>(?:mill (?P<mill>\d+) cards?, then )?exile [^.]+?)"
    r"(?: and copy (?:it|that card)|\.\s+(?:choose (?P<pick>[^.]+?) from among them and )?copy (?:it|that card))"
    r"(?:\.\s+|, then )"
    r"(?:you may )?cast the copy(?P<free> without paying its mana cost)?\.?",
    re.IGNORECASE,
)


def parse_exile_copy_cast(
    text: str, exile_clause: Callable[[str], Optional[list[EffectSpec]]],
) -> Optional[list[EffectSpec]]:
    """An exile of one targeted graveyard card, then a copy of it cast during this resolution (RULE 707.12, 608.2g):
    `copy_imprinted_card`'s ``from_previous`` mode, free or at normal cost."""
    linked = parse_linked_copy_cast(text, exile_clause)
    if linked is not None:
        return linked
    m = _COPY_CAST_RE.fullmatch(text.strip())
    if m is None:
        return None
    if m.group("mill") or "at random" in m.group("exile"):
        return _random_exile_copy_cast(m, exile_clause)
    if m.group("pick"):
        return None  # a pick "from among them" needs the random exile's pool
    exile = exile_clause(m.group("exile"))
    if not exile or len(exile) != 1 or exile[0].type != "exile" or not exile[0].params.get("target_kind"):
        return None
    if exile[0].params.get("selector") or exile[0].params.get("count", 1) != 1:
        return None  # one targeted card: "copy it" names exactly that card
    params: dict = {"from_previous": True}
    if not m.group("free"):
        params["free"] = False
    return [exile[0], EffectSpec("copy_imprinted_card", params)]


def _random_exile_copy_cast(
    m: re.Match[str], exile_clause: Callable[[str], Optional[list[EffectSpec]]],
) -> Optional[list[EffectSpec]]:
    """PAR-325: a seeded random graveyard exile (`exile_random_graveyard_card`, optionally after "mill N cards, then"),
    then a copy of the exiled card -- or of the one noncreature/nonland-style pick "from among them" -- cast free or at
    normal cost during this resolution (RULE 707.12, 608.2g). `copy_imprinted_card`'s ``from_latest_exiled`` mode."""
    prefix: list[EffectSpec] = []
    exile_text = m.group("exile")
    if m.group("mill"):
        mill_text, _, exile_text = exile_text.partition(", then ")
        prefix = exile_clause(mill_text) or []
        if len(prefix) != 1 or prefix[0].type != "mill":
            return None
    exile = exile_clause(exile_text)
    if not exile or len(exile) != 1 or exile[0].type != "exile_random_graveyard_card":
        return None
    params: dict = {"from_latest_exiled": True}
    if m.group("pick"):
        pick = parse_object_phrase(re.sub(r"^an? ", "", m.group("pick").lower()))
        if pick is None or pick[1] is not None or not pick[0]:
            return None  # an unreadable pick fails closed
        params["card_filter"] = pick[0]
    elif exile[0].params.get("count", 1) != 1:
        return None  # "copy it" names exactly one card; several exiled need the explicit pick
    if not m.group("free"):
        params["free"] = False
    return [*prefix, exile[0], EffectSpec("copy_imprinted_card", params)]


#: PAR-325 (Arcane Bombardment): "Exile <a card> at random from your graveyard. Then copy each card exiled with ~. You may
#: cast any number of the copies without paying their mana costs." -- the linked pool (RULE 607.2a) is every card this
#: source has exiled, not only this resolution's, so the exile is tracked and the copy effect reads the link.
_LINKED_COPY_CAST_RE = re.compile(
    r"(?P<exile>exile [^.]+? at random from your graveyard)\.\s+then copy each card exiled with ~\.\s+"
    r"you may cast any number of the copies(?P<free> without paying their mana costs)?\.?", re.IGNORECASE)


def parse_linked_copy_cast(
    text: str, exile_clause: Callable[[str], Optional[list[EffectSpec]]],
) -> Optional[list[EffectSpec]]:
    m = _LINKED_COPY_CAST_RE.fullmatch(text.strip())
    if m is None or not m.group("free"):
        return None
    exile = exile_clause(m.group("exile"))
    if not exile or len(exile) != 1 or exile[0].type != "exile_random_graveyard_card":
        return None
    return [EffectSpec(exile[0].type, {**exile[0].params, "track_exiled_with": True}),
            EffectSpec("copy_imprinted_card", {"from_linked_exile": True, "any_number": True})]


# RULE 607.2a: unlike a pronoun, this pool explicitly names the source's linked cards.
_LINKED_PLAY_RE = re.compile(
    # PAR-336 (Valgavoth, Terror Eater): the standing form's turn gate, "During your turn, you may play cards exiled with ~."
    r"(?:(?P<turn>during your turn), )?"
    rf"(?:(?P<pre>{_WINDOW}), )?(?:you may )?(?P<verb>cast|play) "
    r"(?:(?P<quant>an?|any number of) )?(?:(?P<type>(?:(?!\bfrom\b)[^.,])+?) )?"
    r"(?P<noun>cards?|spells?|lands?)"
    r"(?: from among (?:the )?cards)? (?P<own>you own )?exiled with (?:~|it)"
    r"(?P<free_before> without paying (?:its|their) mana costs?)?"
    rf"(?P<post> (?:{_WINDOW}))?"
    r"(?P<free> without paying (?:its|their) mana costs?)?"
    rf"(?:{_WILD_TAIL})?"
    # RULE 118.9: the life-payment rider of a standing permission ("... pay life equal to its mana value rather than ...").
    rf"(?:\.\s+(?P<life>{LIFE_PAYMENT_RIDER}))?\.?", re.IGNORECASE,
)


def parse_linked_play(text: str, *, static: bool = False) -> Optional[list[EffectSpec]]:
    text = re.sub(r"^(you may )?play lands and cast spells from among (?:the )?cards exiled with ",
                  r"\1play cards exiled with ", text.strip(), flags=re.I)
    m = _LINKED_PLAY_RE.fullmatch(text)
    if m is None or (m['pre'] and m['post']):
        return None
    word = (m['pre'] or m['post'] or '').strip().lower()
    if static and word:
        return None
    if (m['turn'] or m['life']) and (not static or m['turn'] and word):
        return None  # the turn gate and the life rider are the standing permission's; one window phrase only
    noun, quant = m['noun'].lower(), (m['quant'] or '').lower()
    if noun.endswith('s') == (quant in ('a', 'an')):
        return None
    if static and quant:
        return None
    if m['free'] and m['free_before']:
        return None
    if (m['free'] or m['free_before']) and m['wild']:
        return None
    filt = {}
    if m['type']:
        parsed = parse_object_phrase(m['type'].lower() + ' cards', plural=True)
        if parsed is None or parsed[1] is not None:
            return None
        filt = parsed[0]
    params = {'linked': True}
    if m['own']:
        params['own_only'] = True
    if filt:
        params['card_filter'] = filt
    if m['verb'].lower() == 'cast' or noun.startswith('spell'):
        params['only_spells'] = True
    if noun.startswith('land'):
        params['only_lands'] = True
    if m['free'] or m['free_before']:
        params['free'] = True
    if m['wild']:
        params['mana_wildcard'] = (m['wild_what'] or m['wild_what2']).lower()
    if m['life']:
        if params.get('only_lands') or params.get('free') or params.get('mana_wildcard'):
            return None  # the rider replaces the mana cost: it excludes a free cast and a land play
        params['life_payment'] = True
    if m['turn']:
        params['active_if'] = {'kind': 'your_turn'}
    if static:
        params.pop('linked')  # the marker is read for the resolution-local pool windows only, never by the static
        return [EffectSpec('linked_exile_permission', params)]
    if not word:
        params['resolution_local'] = True
        params['any_number'] = noun.endswith('s')
    else:
        if quant in ('a', 'an'):
            return None  # a single-use window needs an explicit shared use counter
        if word.startswith('for as long as'):
            params['standing'] = True
        elif word != 'until the end of your next turn':
            params['same_turn_only'] = True
    return [EffectSpec('cast_window_exiled_pool', params)]


def parse_exile_followup(text, reading):
    """A pronoun needs an actual preceding exile producer, never a bare 'it'."""
    pools = [ref for ref in reading.referents if ref.kind == EXILE_POOL]
    if len(pools) != 1:
        return None
    producer = EffectSpec('exile_top_of_library', {
        'count': 2 if pools[0].group else 1, 'player_selector': 'controller',
    })
    def synthetic(clause):
        return [producer] if clause == 'exile the batch' else None
    specs = parse_exile_cast_window('exile the batch. ' + text, synthetic)
    return specs[1:] if specs else None


_LINKED_MOVE_RE = re.compile(
    r"(?:return|put) (?P<quant>an?|all|each|the) (?P<what>.+?) exiled with (?:~|it) "
    r"(?:(?:to|into) (?P<hand>their owners?' hands|its owner's hand|their owner's hand)"
    r"|(?:to|into) (?P<graveyard>their owners?' graveyards|its owner's graveyard|their owner's graveyard)"
    r"|(?:to|onto) the battlefield(?P<tapped> tapped)?(?: under (?P<control>your|their owners?'|its owner's) control)?)\.?",
    re.I,
)


def parse_linked_move(text):
    m = _LINKED_MOVE_RE.fullmatch(text.strip())
    if m is None:
        return None
    singular = m['quant'] in ('a', 'an')
    noun_plural = m['what'].split()[-1] == 'cards'
    if singular == noun_plural:
        return None
    selector = parse_count_phrase(m['what'] + ' exiled with ~')
    if selector is None or not selector.get('linked_exile') or selector.get('filter', {}).get('not_reference'):
        return None
    params = {'destination': 'hand' if m['hand'] else 'graveyard' if m['graveyard'] else 'battlefield'}
    if selector.get('filter'):
        params['card_filter'] = selector['filter']
    if not singular:
        params['all_cards'] = True
    if params['destination'] == 'battlefield' and m['control'] in (None, 'your'):
        params['under_your_control'] = True
    if m['tapped']:
        params['tapped'] = True
    return [EffectSpec('linked_exile_move', params)]
