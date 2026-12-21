"""Turn-history conditions → `event_this_turn` (ENG-47 / PAR-120).

"If a creature you controlled died this turn", "if you gained life this turn",
"if two or more nonland permanents entered the battlefield under your control this
turn", "if you haven't cast a spell from your hand this turn". Each is *the head of a
trigger, in the past tense, asked over the turn's event log*: the subject is the same
noun phrase (`characteristic_phrase`) and the event the same one the triggered
ability of that shape watches, so the condition is a trigger-shaped dict that the
engine evaluates with the binder's own predicate against the turn-stamped
`GameState.event_log` (`static_conditions` kind ``event_this_turn``) — no hand-kept
`*_this_turn` tracker per phrase. Anything unrecognised returns ``None``. Pure — no
`game/` imports.
"""

from __future__ import annotations

import re
from typing import Any, Optional

from .characteristic_phrase import parse_object_phrase
from .clause_reading import STANDALONE, ClauseReading
from .count_phrase import NUMBER_WORD_PATTERN, number_value
from .object_trigger_head import parse_object_trigger_head
from .spell_phrase import parse_spell_phrase

_THIS_TURN = re.compile(r"\s+this turn$")
_THIS_COMBAT = re.compile(r"\s+this combat$")
#: ``event_this_turn``'s ``scope`` for a combat-phase window (`static_conditions.EVENT_SCOPE_COMBAT`).
COMBAT_SCOPE = "combat"
#: RULE 506.1 "if ~ attacked or blocked this combat" (Daredevil Dragster, Kjeldoran Home Guard, the Clockwork
#: cycle) — the source's own declarations in the combat phase in progress.
_SELF_COMBAT_ROLE = re.compile(r"^(?:~|it) (?P<role>attacked or blocked|attacked|blocked)$")
#: "~ and at least two other creatures attacked this combat" (Kytheon) — the source plus N other attackers.
_SELF_AND_OTHERS_ATTACKED = re.compile(r"^~ and at least (?P<n>\d+) other creatures attacked$")
_COMBAT_ROLE_EVENTS: dict[str, "str | list[str]"] = {
    "attacked or blocked": ["ATTACKS", "BLOCKS"], "attacked": "ATTACKS", "blocked": "BLOCKS",
}

#: Past-tense object verb → the event it names.
_OBJECT_VERBS: list[tuple[str, str]] = [
    ("entered the battlefield", "ENTERS_BATTLEFIELD"),
    ("left the battlefield", "LEAVES_BATTLEFIELD"),
    ("entered", "ENTERS_BATTLEFIELD"),
    ("attacked", "ATTACKS"),
    ("blocked", "BLOCKS"),
    ("died", "DIES"),
    ("fought", "FIGHTS"),
]
_CONTROL_TAILS = [
    (" under your control", "you"),
    (" under an opponent's control", "not_you"),
]
#: "you <verb>" with no object: the player events that carry only the player.
_PLAYER_VERBS: dict[str, "str | list[str]"] = {
    "gained life": "LIFE_GAINED", "gain life": "LIFE_GAINED",
    "lost life": "LIFE_LOST", "lose life": "LIFE_LOST",
    "gained or lost life": ["LIFE_GAINED", "LIFE_LOST"],
    "attacked": "PLAYER_ATTACKED", "attack": "PLAYER_ATTACKED",
    "played a land": "LAND_PLAYED", "play a land": "LAND_PLAYED",
    "committed a crime": "CRIME_COMMITTED", "commit a crime": "CRIME_COMMITTED",
    # RULE 701.25: "as long as you've surveilled this turn" (Darkblade Agent) -- the SURVEIL event "whenever you surveil" reads.
    "surveilled": "SURVEIL", "surveil": "SURVEIL",
}
#: RULE 706.6: "you've rolled 3 or more dice this turn" (The Space Family Goblinson) -- only kept dice count, one `DIE_RESULT`
#: event each, the event "whenever you roll a die" reads.
_ROLLED_DICE = re.compile(r"^rolled (?:(?P<n>\d+) or more dice|a die|one or more dice)$")
#: "an opponent was dealt noncombat damage this turn" (Whiplash Wordsmith): the `DAMAGE` trigger shape of "whenever a source
#: deals noncombat damage to an opponent" (RULE 120.2: combat damage is dealt in combat, anything else is noncombat).
_OPPONENT_DEALT_NONCOMBAT = re.compile(r"^an opponent was dealt noncombat damage$")
_NONCOMBAT_DAMAGE_TO_OPPONENT = {
    "event": "DAMAGE",
    "condition": {"subject": "group", "controller": "any", "other": False, "recipient_is_opponent": True},
    "filter": {"combat": False, "is_player": True},
}
_YOU_CONTROL_THAT = re.compile(r"^you control (?P<object>(?:an?|\d+ or more) .+?) that (?P<verb>[a-z ]+)$")
_NEGATION = re.compile(r"^you (?:haven't|didn't|have not|did not) ")
_YOU = re.compile(r"^you(?:'ve| have)? ")
_OTHER_SUBJECT = re.compile(r"^(?P<who>an opponent|a player) ")


def _quantity(text: str) -> Optional[tuple[Optional[int], Optional[int], str]]:
    """Leading quantity words → ``(min, max, rest)``; ``None`` when there are none."""
    m = re.match(rf"^(?P<n>{NUMBER_WORD_PATTERN}) or more ", text)
    if m:
        return number_value(m.group("n")), None, text[m.end():]
    m = re.match(r"^(?:a|an|one or more) ", text)
    if m:
        return 1, None, text[m.end():]
    m = re.match(r"^no ", text)
    if m:
        return None, 0, text[m.end():]
    return None


def _condition(trigger: dict[str, Any], low: Optional[int], high: Optional[int]) -> dict[str, Any]:
    out: dict[str, Any] = {"kind": "event_this_turn", "trigger": trigger}
    if low is not None:
        out["min"] = low
    if high is not None:
        out["max"] = high
    return out


def _object_event(text: str) -> Optional[dict[str, Any]]:
    """``[<quantity>] <object phrase> <past verb> [under whose control]`` → a condition."""
    # RULE 603.2 reading of "another": a permanent other than the ability's source (Bristlebane Outrider, Swordsworn
    # Cavalier); the predicate's ``other`` flag excludes the source's own entering event.
    other = text.startswith("another ")
    quantity = _quantity(("a " + text[len("another "):]) if other else text)
    if quantity is None:
        return None
    low, high, rest = quantity
    rest = rest.replace(" you controlled", " you control")
    for verb, event in _OBJECT_VERBS:
        marker = f" {verb}"
        cut = rest.find(marker)
        if cut < 0:
            continue
        subject, tail = rest[:cut], rest[cut + len(marker):]
        if tail == "":
            control = None
        else:
            control = next((scope for text_, scope in _CONTROL_TAILS if tail == text_), False)
            if control is False:
                return None
        parsed = parse_object_phrase(subject, plural=True)
        if parsed is None:
            return None
        filt, controller = parsed
        if control is not None:
            if controller is not None:
                return None
            controller = control
        group: dict[str, Any] = {
            "subject": "group", "controller": controller or "any", "other": other,
        }
        if filt:
            group["filter"] = filt
        return _condition({"event": event, "condition": group}, low, high)
    return None


def _singular_object(rest: str) -> Optional[str]:
    """A plural object phrase ("clues", "creatures") back to its singular words — only
    for a phrase the noun grammar reads, else ``None``."""
    if parse_object_phrase(rest, plural=True) is None:
        return None
    singular = rest[:-1] if rest.endswith("s") else rest
    return singular if parse_object_phrase(singular) is not None else rest


#: Who a turn-history sentence is about: "you've cast ...", "an opponent cast ...", "a player cast ..." (RULE 102.2). The
#: cast trigger's own subject condition (`segmenter.trigger_heads.cast_spell_trigger_condition`) and the head noun
#: `parse_object_trigger_head` reads for the sacrifice / discard events.
_SUBJECTS: dict[str, tuple[dict[str, Any], str]] = {
    "you": ({"subject": "you"}, "you"),
    "an opponent": ({"subject": "group", "controller": "not_you"}, "an opponent"),
    "a player": ({"subject": "group"}, "a player"),
}
#: The present-tense verbs of the turn-history past tenses `_player_event` reads for a discard / sacrifice.
_PRESENT_VERBS = {"discarded": "discard", "sacrificed": "sacrifice", "cycled or discarded": "cycle or discard"}


def _player_event(text: str, negated: bool, who: str = "you") -> Optional[dict[str, Any]]:
    """``<who> <verb> …`` (already stripped of the subject and any negation) → a condition."""
    subject_condition, head_subject = _SUBJECTS[who]
    if who != "you" and (negated or not re.match(r"^(?:cast|sacrificed|discarded) ", text)):
        return None  # only the opponent / any-player readings the cost and count phrases print
    if text in ("created a token", "create a token"):
        # A token is created under its creator's control, so "you created a token" is "a token
        # entered the battlefield under your control" (a token put onto the battlefield for
        # someone else's benefit is the one place these differ — none in the pool).
        condition = _object_event("a token entered the battlefield under your control")
        if condition is not None and negated:
            condition.pop("min", None)
            condition["max"] = 0
        return condition
    if text in ("played a card from exile", "play a card from exile"):
        # A spell cast *or* a land played from exile — two events, so a turn tally rather than a trigger shape.
        out: dict[str, Any] = {"kind": "cards_played_from_exile_this_turn"}
        out["max" if negated else "min"] = 0 if negated else 1
        return out
    if text in _PLAYER_VERBS:
        trigger = {"event": _PLAYER_VERBS[text], "condition": {"subject": "you"}}
        return _condition(trigger, None if negated else 1, 0 if negated else None)
    rolled = _ROLLED_DICE.match(text) if who == "you" else None
    if rolled is not None:
        low = int(rolled.group("n") or 1)
        high = None
        trigger = {"event": "DIE_RESULT", "condition": {"subject": "you"}}
        return _condition(trigger, None if negated else low, 0 if negated else high)
    m = re.match(r"^cast (?P<rest>.+)$", text)
    if m is not None:
        # "another spell": a spell other than the one this condition belongs to ("this spell costs {2} less
        # to cast if you've cast another spell this turn", "…, draw a card" on a resolving spell). The
        # filter's own reference is that spell, so the cast being asked about never counts itself.
        another = m.group("rest").startswith("another ")
        quantity = _quantity(re.sub(r"^another ", "a ", m.group("rest")))
        if quantity is None:
            return None
        low, high, rest = quantity
        singular = re.sub(r"\bspells\b", "spell", rest)
        keys = parse_spell_phrase(f"a {singular}") if re.search(r"\bspell\b", singular) else None
        if keys is None:
            return None
        if another:
            keys = {**keys, "spell_filter": {**keys.get("spell_filter", {}), "not_reference": True}}
        trigger = {"event": "SPELL_CAST", "condition": dict(subject_condition), **keys}
        return _condition(trigger, None if negated else low, 0 if negated else high)
    m = re.match(r"^(?P<verb>cycled or discarded|discarded|sacrificed) (?P<rest>.+)$", text)
    if m is not None:
        quantity = _quantity(m.group("rest"))
        if quantity is None:
            return None
        low, high, rest = quantity
        present = _PRESENT_VERBS[m.group("verb")]
        if who != "you":
            present = present + "s"  # "a player sacrifices a permanent"
        singular = _singular_object(rest)
        head = parse_object_trigger_head(f"{head_subject} {present} a {singular}") if singular else None
        if head is None:
            return None
        trigger = {"event": head.event, "condition": head.condition, **head.trigger}
        return _condition(trigger, None if negated else low, 0 if negated else high)
    m = re.match(r"^attack with (?P<rest>.+)$", text)
    if m is not None and negated:
        quantity = _quantity(m.group("rest"))
        if quantity is None:
            return None
        singular = _singular_object(quantity[2])
        head = parse_object_trigger_head(f"a {singular} you control attacks") if singular else None
        if head is None:
            return None
        return _condition({"event": head.event, "condition": head.condition}, None, 0)
    return None


def _combat_condition(text: str) -> Optional[dict[str, Any]]:
    """A "… this combat" phrase (``text`` already stripped of it) → a combat-scoped ``event_this_turn``."""
    role = _SELF_COMBAT_ROLE.match(text)
    if role is not None:
        trigger = {"event": _COMBAT_ROLE_EVENTS[role.group("role")], "condition": {"subject": "self"}}
        return {**_condition(trigger, 1, None), "scope": COMBAT_SCOPE}
    others = _SELF_AND_OTHERS_ATTACKED.match(text)
    if others is not None:
        mine = {"event": "ATTACKS", "condition": {"subject": "self"}}
        rest = {"event": "ATTACKS", "condition": {
            "subject": "group", "controller": "you", "other": True, "filter": {"card_type": "creature"},
        }}
        return {"kind": "all", "conditions": [
            {**_condition(mine, 1, None), "scope": COMBAT_SCOPE},
            {**_condition(rest, int(others.group("n")), None), "scope": COMBAT_SCOPE},
        ]}
    return None


_ANY_DISCARD_GATE = re.compile(r"(?:an opponent|a player) discarded an? cards?")


def parse_history_condition(text: str, *, tally: bool = False) -> Optional[dict[str, Any]]:
    """A "… this turn" condition phrase → an ``event_this_turn`` condition, or ``None``.

    ``tally`` also reads sentences about "an opponent" / "a player" -- only for a count ("for each spell your opponents
    have cast"), where the events of all of them add up. As a *condition* "an opponent cast 2 or more spells" means one
    opponent did, which a total over the event log cannot tell, so those stay with the per-player kinds."""
    text = text.strip().lower().rstrip(".")
    in_combat = _THIS_COMBAT.sub("", text)
    if in_combat != text:
        return _combat_condition(in_combat)
    stripped = _THIS_TURN.sub("", text)
    if stripped == text:
        return None
    if _OPPONENT_DEALT_NONCOMBAT.fullmatch(stripped):
        return _condition(dict(_NONCOMBAT_DAMAGE_TO_OPPONENT), 1, None)
    controlled = _YOU_CONTROL_THAT.match(stripped)
    if controlled is not None:
        # "you control a creature that fought" is "a creature you control fought".
        stripped = f"{controlled.group('object')} you control {controlled.group('verb')}"
    negation = _NEGATION.match(stripped)
    if negation is not None:
        return _player_event(stripped[negation.end():], negated=True)
    if _YOU.match(stripped):
        return _player_event(_YOU.sub("", stripped, count=1), negated=False)
    # PAR-342 (Tinybones, Trinket Thief): "an opponent discarded a card this turn" is a gate of at least one, which a
    # total over every opponent's discards answers exactly (unlike "cast 2 or more", which needs one player's tally).
    other = _OTHER_SUBJECT.match(stripped) if (tally or _ANY_DISCARD_GATE.fullmatch(stripped)) else None
    if other is not None:
        return _player_event(stripped[other.end():], negated=False, who=other.group("who"))
    return _object_event(stripped)


#: "<object> that <past verb> [under your control] this turn" / "<object> you've <past verb> this turn" -- the counted
#: noun of a "for each" amount, the relative clause turned back into the sentence the history conditions read.
_COUNT_THAT_RELATIVE = re.compile(r"^(?P<object>.+?) that (?P<rest>(?:died|entered|attacked|blocked|left)\b.*)$")
#: PAR-292 M6: "land you had enter the battlefield under your control this turn" (Emergent Sequence) is the counted noun
#: of the same entry event the "that entered the battlefield under your control" relative reads.
_COUNT_YOU_HAD_ENTER = re.compile(r"^(?P<object>.+?) you had enter the battlefield under your control$")
#: PAR-284: a spell count may name where the spell was cast from ("spell you've cast this turn from anywhere other
#: than your hand", Surge of Brilliance), read as the spell phrase's own origin qualifier.
_COUNT_YOUVE_RELATIVE = re.compile(
    r"^(?P<object>[a-z-]+(?: [a-z-]+)*?) you've (?P<verb>cycled or discarded|discarded|cast|sacrificed)"
    r"(?P<origin> from anywhere other than your hand)?$"
)
#: "spell your opponents have cast this turn" (Delightful Discovery), "other spell cast this turn" (Thrasta: any player),
#: "permanent sacrificed this turn" (The Balrog: any player) -- the counted noun of someone else's turn history.
_COUNT_OPPONENTS_HAVE = re.compile(r"^(?P<object>[a-z-]+(?: [a-z-]+)*?) your opponents have (?P<verb>cast|sacrificed)$")
_COUNT_ANY_PLAYER = re.compile(r"^(?P<other>other )?(?P<object>[a-z-]+(?: [a-z-]+)*?) (?P<verb>cast|sacrificed)$")
#: "instant and sorcery spell" is the union ("an instant or sorcery spell"): a spell is never both (RULE 205.2a).
_AND_TYPE_UNION_RE = re.compile(r"\b(instant|sorcery|creature|artifact|enchantment) and (instant|sorcery|creature|artifact|enchantment)\b")
#: "creature [card] put into your graveyard from the battlefield this turn" (Asmira, Fresh Meat): the owner-scoped
#: dies trigger head, tallied.
_COUNT_PUT_INTO_GRAVEYARD = re.compile(r"^(?P<object>.+?) put into your graveyard from the battlefield$")
#: The filter keys an event's last-known snapshot answers (RULE 608.2h). A state that is read off the live object
#: ("tapped", counters, attachments) is not the state it had when the event happened, so such a phrase stays open.
_COUNT_EVENT_FILTER_KEYS = frozenset({"card_type", "subtype", "subtype_any", "nontoken", "token", "color", "negate"})
_ARTICLE_FOR = {"a": "a", "e": "an", "i": "an", "o": "an", "u": "an"}


def _with_article(noun_phrase: str) -> str:
    return f"{_ARTICLE_FOR.get(noun_phrase[:1], 'a')} {noun_phrase}"


def parse_history_count(phrase: str) -> Optional[dict[str, Any]]:
    """The noun phrase of "for each <phrase>" read over this turn's event log (RULE 608.2h: re-measured when the
    ability resolves) -> the trigger-shaped predicate `event_count` counts, or ``None``.

    "creature that died this turn" is "a creature died this turn"; "card you've discarded this turn" is "you've
    discarded a card this turn". The condition's own ``min`` is dropped: it is a tally, not a gate.
    """
    text = re.sub(r"^the (?:total )?number of ", "", phrase.strip().lower().rstrip("."))
    text = re.sub(r"( this turn)( from anywhere other than your hand)$", r"\2\1", text)  # origin before the window
    if not _THIS_TURN.search(text):
        return None
    body = _THIS_TURN.sub("", text)
    relative = _COUNT_THAT_RELATIVE.match(body)
    youve = _COUNT_YOUVE_RELATIVE.match(body)
    graveyard = _COUNT_PUT_INTO_GRAVEYARD.match(body)
    if graveyard is not None:
        noun = _singular_object(graveyard.group("object")) or graveyard.group("object")
        head = parse_object_trigger_head(f"{_with_article(noun)} is put into your graveyard from the battlefield")
        if head is None or head.event != "DIES":
            return None
        return _snapshot_filters_only({"event": head.event, "condition": head.condition, **head.trigger})
    if relative is not None:
        noun = _singular_object(relative.group("object")) or relative.group("object")
        sentence = f"{_with_article(noun)} {relative.group('rest')} this turn"
    elif (had := _COUNT_YOU_HAD_ENTER.match(body)) is not None:
        noun = _singular_object(had.group("object")) or had.group("object")
        sentence = f"{_with_article(noun)} entered the battlefield under your control this turn"
    elif (opponents := _COUNT_OPPONENTS_HAVE.match(body)) is not None:
        noun = opponents.group("object")
        sentence = f"an opponent {opponents.group('verb')} {_with_article(_singular_object(noun) or noun)} this turn"
    elif (anyone := _COUNT_ANY_PLAYER.match(body)) is not None and youve is None:
        noun = anyone.group("object")
        article = "another" if anyone.group("other") else _ARTICLE_FOR.get(noun[:1], "a")
        sentence = f"a player {anyone.group('verb')} {article} {_singular_object(noun) or noun} this turn"
    elif youve is not None:
        noun = youve.group("object")
        origin = youve.group("origin") or ""
        if youve.group("verb") == "cast":
            noun = _AND_TYPE_UNION_RE.sub(r"\1 or \2", noun)
        if noun.startswith("other "):
            sentence = f"you've {youve.group('verb')} another {_singular_object(noun[6:]) or noun[6:]}{origin} this turn"
        else:
            sentence = f"you've {youve.group('verb')} {_with_article(_singular_object(noun) or noun)}{origin} this turn"
    else:
        return None
    condition = parse_history_condition(sentence, tally=True)
    if condition is None or condition.get("kind") != "event_this_turn" or "max" in condition:
        return None
    return _snapshot_filters_only(condition["trigger"])


#: PAR-284 milestone 23 / RULE 603.6c: the cards put into *another player's* graveyard this turn -- "the number of cards
#: that were put into target player's graveyard from their library this turn" (Cruel Calculations), "nonland card in that
#: player's graveyard that was put there from the battlefield this turn" (Wreck Hunter).
_ARRIVAL_ORIGINS = {"their library": "library", "the battlefield": "battlefield"}
_GRAVEYARD_ARRIVAL_COUNT_RE = re.compile(
    r"^(?:the number of )?(?P<noun>(?:[a-z-]+ )?cards?) "
    r"(?:that (?:was|were) put into (?P<who>target player|target opponent|that player)'s graveyard from (?P<origin>their library|the battlefield)"
    r"|in (?P<who2>that player)'s graveyard that (?:was|were) put there from (?P<origin2>their library|the battlefield))"
    r" this turn$"
)


def parse_graveyard_arrival_count(phrase: str) -> Optional[tuple[str, dict[str, Any]]]:
    """``(player phrase, trigger)`` of a count of the cards that arrived in one named player's graveyard this turn from
    one origin zone, the trigger read for that player as "you" (the caller substitutes them: ``event_count`` with
    ``of``), or ``None``. The graveyard owner is the event's group-subject key (`EventType.PUT_INTO_GRAVEYARD`)."""
    m = _GRAVEYARD_ARRIVAL_COUNT_RE.match(phrase.strip().lower().rstrip("."))
    if m is None:
        return None
    noun = _singular_object(m.group("noun")) or m.group("noun")
    head = parse_object_trigger_head(f"{_with_article(noun)} is put into your graveyard")
    if head is None or head.event != "PUT_INTO_GRAVEYARD" or head.trigger:
        return None
    origin = _ARRIVAL_ORIGINS[m.group("origin") or m.group("origin2")]
    trigger = {"event": head.event, "condition": head.condition, "filter": {"from_zone": origin}}
    return (m.group("who") or m.group("who2")), trigger


def _snapshot_filters_only(trigger: dict[str, Any]) -> Optional[dict[str, Any]]:
    """``trigger`` unless its object filter asks about live state an event snapshot does not carry."""
    filt = (trigger.get("condition") or {}).get("filter") or {}
    return trigger if set(filt) <= _COUNT_EVENT_FILTER_KEYS else None


#: PAR-284 milestone 18 / RULE 122.1: "+1/+1 counter you've put on creatures under your control this turn" (Iridescent
#: Hornbeetle) -- the `COUNTER` events the player's own effects caused on creatures they control, summed by amount
#: (`event_count` ``sum_amount``): "put" is the placing of counters, not a count of the creatures that carry them.
_COUNTERS_PUT_ON_OWN_CREATURES = re.compile(
    r"^(?P<kind>\+1/\+1|-1/-1) counters? you've put on creatures under your control this turn$"
)


def parse_counters_put_count(phrase: str) -> Optional[dict[str, Any]]:
    """The noun phrase of "for each +1/+1 counter you've put on creatures under your control this turn" -> the
    trigger-shaped `COUNTER` predicate to sum, or ``None``."""
    m = _COUNTERS_PUT_ON_OWN_CREATURES.match(phrase.strip().lower().rstrip("."))
    if m is None:
        return None
    return {
        "event": "COUNTER",
        "condition": {"subject": "group", "controller": "you", "other": False},
        "filter": {"kind": m.group("kind"), "recipient_is_creature": True, "by_you": True},
    }


#: PAR-284 milestone 19 / RULE 120.3: "the damage dealt to your opponents this turn" (Notorious Throng), "the amount of
#: damage dealt to it this turn" (Tangled Colony), "the damage dealt to you so far this turn by artifacts" (Reverse
#: Polarity) -- the `DAMAGE` events of the turn aimed at that recipient, summed by amount (`event_count`
#: ``sum_amount``) with the same trigger-shaped predicate "whenever <recipient> is dealt damage" reads. Only these
#: recipients and source groups are modeled; a source qualifier beyond a bare card type ("by other sources named ~",
#: "by a source") is not.
_DAMAGE_TAKEN_RE = re.compile(
    r"^(?:the )?(?:amount of )?damage dealt to (?P<who>~|it|you|your opponents|each opponent) "
    r"(?:so far )?this turn(?: by (?P<by>artifact|creature|land|enchantment)s)?$"
)
_DAMAGE_RECIPIENTS: dict[str, dict[str, Any]] = {
    "you": {"subject": "you", "recipient": True},
    "your opponents": {"subject": "player", "scope": "not_you", "recipient": True},
}


def parse_damage_taken_count(phrase: str, *, reading: ClauseReading = STANDALONE) -> Optional[dict[str, Any]]:
    """The noun phrase of a "damage dealt to <recipient> this turn" amount -> the `DAMAGE` trigger predicate to sum,
    or ``None``. ``~`` / "it" name the host only under a self-subject head (``reading.self_subject``)."""
    m = _DAMAGE_TAKEN_RE.match(phrase.strip().lower().rstrip("."))
    if m is None:
        return None
    who = m.group("who")
    if who in ("~", "it"):
        if not reading.self_subject or m.group("by"):
            return None
        return {"event": "DAMAGE", "condition": {"subject": "self", "recipient": True}, "filter": {}}
    if who == "each opponent":
        who = "your opponents"
    recipient = dict(_DAMAGE_RECIPIENTS[who])
    if m.group("by"):
        if who != "you":
            return None
        return {
            "event": "DAMAGE",
            "condition": {"subject": "group", "controller": "any", "other": False,
                          "filter": {"card_type": m.group("by")}, "recipient_is_you": True},
            "filter": {"is_player": True},
        }
    return {"event": "DAMAGE", "condition": recipient, "filter": {"is_player": True}}
