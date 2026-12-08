"""Player-event trigger heads → one composed grammar (PAR-119).

"Whenever `<a player | an opponent | you>` `<verb phrase>` `<tail>`": who acts is a scope,
what they do is a row of one verb table, and the tails ("during your turn", "for the first
time each turn", "in a turn") are the shared `trigger_context` ones. A new event or phrase is
a table entry, not a regex per actor × verb. Only what the older per-verb rows decline reaches
here. Pure — no `game/` imports.
"""

from __future__ import annotations

import re
from typing import Any, Optional

from .characteristic_phrase import parse_object_phrase
from .spell_phrase import parse_spell_phrase
from .trigger_context import PHASE_TAILS, consume

#: Actor words → the condition that scopes the acting player. "You" keeps the long-standing
#: ``{"subject": "you"}``; the others are ``{"subject": "player", "scope": …}``
#: (`effect_binder._subject_condition`).
_ACTORS: dict[str, dict[str, Any]] = {
    "you": {"subject": "you"},
    "an opponent": {"subject": "player", "scope": "not_you"},
    "each opponent": {"subject": "player", "scope": "not_you"},
    "a player": {"subject": "player", "scope": "any"},
    # RULE 303.4m: a Curse is attached to a *player*; only that player's events count (`binding.core._subject_condition`
    # reads the Aura's live ``attached_to`` against the acting player). "Enchanted opponent" is the same predicate.
    "enchanted player": {"subject": "player", "scope": "enchanted"},
    "enchanted opponent": {"subject": "player", "scope": "enchanted"},
}

#: Verb phrase (after the actor, either conjugation) → `EventType`.
_VERBS: dict[str, str] = {
    "scry": "SCRY", "surveil": "SURVEIL",
    "gain life": "LIFE_GAINED", "gains life": "LIFE_GAINED",
    "lose life": "LIFE_LOST", "loses life": "LIFE_LOST",
    "cycle a card": "CYCLED", "cycles a card": "CYCLED",
    "cycle another card": "CYCLED", "cycles another card": "CYCLED",
    "play a land": "LAND_PLAYED", "plays a land": "LAND_PLAYED",
    # RULE 602.2 (PAR-236, Neerdiv): the activated ability's source was in the activator's graveyard.
    "draw a card": "DRAW", "draws a card": "DRAW",
    "proliferate": "PROLIFERATED", "proliferates": "PROLIFERATED",
    "attack": "PLAYER_ATTACKED", "attack a player": "PLAYER_ATTACKED",
    "clash": "CLASHED", "win a clash": "WON_CLASH", "clash and win": "WON_CLASH",
    "collect evidence": "COLLECTED_EVIDENCE", "forage": "FORAGED",
    # RULE 700.17: a player chose one or more modes for a spell or ability (`RulesEngine._face_dilemma`).
    "face a dilemma": "FACED_DILEMMA", "faces a dilemma": "FACED_DILEMMA",
    # RULE 309.6 (PAR-207): the last room's ability resolved and the dungeon card leaves the game
    # (`variant_systems_mixin.complete_dungeon`, one `DUNGEON_COMPLETED` per completion).
    "complete a dungeon": "DUNGEON_COMPLETED", "completes a dungeon": "DUNGEON_COMPLETED",
    # RULE 701.20 / 104.3 (PAR-207): a library was shuffled (`SHUFFLE`) / a player lost the game (`PLAYER_LOST`).
    "shuffle your library": "SHUFFLE", "shuffles their library": "SHUFFLE",
    "lose the game": "PLAYER_LOST", "loses the game": "PLAYER_LOST",
    # RULE 701.23: a library search (`RulesEngine._request_search` fires `LIBRARY_SEARCHED` keyed by ``player_id``).
    "search their library": "LIBRARY_SEARCHED", "searches their library": "LIBRARY_SEARCHED",
    "search your library": "LIBRARY_SEARCHED",
    # RULE 706 (PAR-147): "roll a die" is per die (`DIE_RESULT`, one event for each kept die);
    # "roll one or more dice" is per roll instruction (`DICE_ROLLED`).
    "roll a die": "DIE_RESULT", "rolls a die": "DIE_RESULT",
    "roll 1 or more dice": "DICE_ROLLED", "rolls 1 or more dice": "DICE_ROLLED",
    "discard a card": "DISCARD_CARD", "discard another card": "DISCARD_CARD",
    # RULE 702.174c (MEC-106): "whenever you give a gift" — `GIFT_GIVEN`, fired when a promised gift is given.
    "give a gift": "GIFT_GIVEN", "gives a gift": "GIFT_GIVEN",
    # RULE 709.5i (MEC-111): "whenever you fully unlock a Room" — a Room got its second unlocked designation.
    "fully unlock a room": "ROOM_FULLY_UNLOCKED", "fully unlocks a room": "ROOM_FULLY_UNLOCKED",
    # RULE 700.13: targeting an opponent or their objects fires this existing player event.
    "commit a crime": "CRIME_COMMITTED", "commits a crime": "CRIME_COMMITTED",
}
_COMPOUND_VERBS: dict[str, list[str]] = {
    "scry or surveil": ["SCRY", "SURVEIL"],
    "surveil or scry": ["SURVEIL", "SCRY"],
    "cycle or discard a card": ["CYCLED", "DISCARD_CARD"],
    "cycle or discard another card": ["CYCLED", "DISCARD_CARD"],
    "discard or cycle a card": ["DISCARD_CARD", "CYCLED"],
    "discard or cycle another card": ["DISCARD_CARD", "CYCLED"],
    # RULE 119.1 / 603.2: gaining life and losing life are separate events; either one triggers the ability
    # (Moonstone Harbinger, Wax-Wane Witness).
    "gain or lose life": ["LIFE_GAINED", "LIFE_LOST"],
    "lose or gain life": ["LIFE_LOST", "LIFE_GAINED"],
    # RULE 305.1 / 601.2a: "play" a card is playing a land or casting a spell (PAR-286: Null Profusion, Recycle, Juju Bubble).
    "play a card": ["LAND_PLAYED", "SPELL_CAST"],
}
_PLAY_OR_CAST_FROM_EXILE = "play a land from exile or cast a spell from exile"
_PLAY_LAND_NOT_FROM_HAND = "play a land from anywhere other than your hand"
_PLAY_LAND_STATUS = re.compile(r"^plays? an? (?P<q>nonbasic|basic) land$")
PLAYED_LAND_BASIC_STATUS_KEY = "played_land_basic_status"
_GRAVEYARD_ABILITY = "activate an ability of a card in your graveyard"
#: Trigger keys read by the binder: the played land / activated ability's origin (PAR-236).
NOT_FROM_HAND_KEY = "not_played_from_hand"
SOURCE_OWNED_BY_YOU_KEY = "source_owned_by_you"
_ORDINALS = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5}
_NTH_DRAW = re.compile(
    rf"^(?:draw|draws) (?:your|their) (?P<n>{'|'.join(_ORDINALS)}) card (?:each turn|in a turn)$"
)
_ONCE = "for the first time each turn"
#: RULE 706 (PAR-286): "you roll your third die each turn" (Resolute Veggiesaur), "you roll a natural 20" (Critical Hit).
_NTH_DIE = re.compile(rf"^rolls? (?:your|their) (?P<n>{'|'.join(_ORDINALS)}) die each turn$")
NATURAL_TWENTY = 20  # a natural 20 is the highest face of a twenty-sided die (the d20 of the D&D-flavoured cards)
_NATURAL_TWENTY = re.compile(rf"^rolls? a natural {NATURAL_TWENTY}$")
_DRAW_EXCEPT = re.compile(
    r"^(?:draw|draws) a card except the first (?P<n>\d+|one) "
    r"(?:they|you) draw in each of (?:their|your) draw steps$"
)
_DAMAGE_DEALT_TO_YOU = re.compile(r"^(?P<kind>combat |noncombat )?damage is dealt to you$")
_DAMAGE = re.compile(r"^(?:are|is) dealt (?P<kind>combat |noncombat )?damage$")
#: RULE 700.14 (MEC-107): "you expend 4" — the running spend crossed N. The engine fires one
#: `EXPEND` per N crossed, so the threshold is an exact-match ``filter`` on ``amount``.
_EXPEND = re.compile(r"^expends? (?P<n>\d+)$")
#: RULE 705 (PAR-151): "you win a coin flip" / "a player loses a coin flip" — one `COIN_FLIP` per flip
#: (`RulesEngine.coin_flip`), whose ``won`` payload the head filters on.
_COIN_FLIP_RESULT = re.compile(r"^(?P<res>win|wins|lose|loses) a coin flip$")
#: RULE 706 (PAR-147): "you roll a 6" / "a 4 or higher [on a die]" / "a 1 or 2" / "a die's highest natural
#: result" — one `DIE_RESULT` per kept die, filtered on its natural result (``event_minimums`` /
#: ``event_maximums`` bound the range, an exact ``die_result`` pins a single face).
_DIE_RESULT_HEAD = re.compile(
    r"^rolls? an? (?:(?P<lo>\d+)(?: or (?P<cmp>higher|more|greater|lower|less|fewer|(?P<hi>\d+)))?"
    r"(?: on a die)?|die'?s highest natural result)$"
)
#: "you tap an untapped creature an opponent controls" (Hylda of the Icy Crown, Icewrought Sentry, Solitary Sanctuary).
_TAP_UNTAPPED = re.compile(r"^tap an untapped (?P<type>creature|artifact|land) an opponent controls$")
#: Trigger key read by the binder: the `TAPPED` event's tapper is this ability's controller (ENG-63).
TAPPER_IS_YOU_KEY = "tapper_is_you"
_MANA_TAP = re.compile(r"^taps? (?:an?|another) (?P<object>.+) for mana$")

_PLAYER_ATTACKS = re.compile(r"^attacks?(?: with (?P<n>\d+) or more creatures)?$")
#: "attacks you", "attacks enchanted player [with N or more creatures]", "attacks 1 of your opponents",
#: "attacks 1 or more of your opponents" — a player attack with the *defender* named (RULE 508.1).
_PLAYER_ATTACKS_DEFENDER = re.compile(
    r"^attacks? (?:(?P<you>you)|(?P<enchanted>enchanted player)|(?P<opponents>(?P<one>1|1 or more) of your opponents))"
    r"(?: with (?P<n>\d+) or more creatures)?$"
)
#: The trigger keys `binding/core.py` reads off a `PLAYER_ATTACKED` / `ATTACKERS_DECLARED` event for each defender.
_DEFENDER_KEYS = {
    "you": {"defender_is_you": True},
    "enchanted": {"defender_is_enchanted_player": True},
    "opponents": {"defender_is_opponent": True},
}

#: RULE 709.5h (MEC-111): the placeholder door of "When you unlock *this door*" — the binder substitutes the
#: half the ability is printed on (`game/rooms.py`), which the line itself cannot know.
THIS_DOOR = "this"

_HEAD = re.compile(r"^(?P<actor>you|an opponent|each opponent|a player|enchanted player|enchanted opponent)\s+(?P<rest>.+)$")


#: The bare verb of "whenever you attack" (RULE 508.3d); "attack a player" is the per-player form (RULE 508.3e).
_BARE_ATTACK_VERB = "attack"


def _is_bare_you_attack(phrase: str, actor: str) -> bool:
    return actor == "you" and phrase == _BARE_ATTACK_VERB


def _once_per_declaration(phrase: str, event: str, actor: str) -> str:
    """RULE 508.3d: "Whenever you attack" triggers once when one or more of your creatures are declared as
    attackers, however many defenders they name -- `ATTACKERS_DECLARED`, not `PLAYER_ATTACKED`'s once per
    defender (that is RULE 508.3e, "whenever you attack a player")."""
    return "ATTACKERS_DECLARED" if _is_bare_you_attack(phrase, actor) else event


def _declaration_keys(phrase: str, actor: str, trigger: dict[str, Any]) -> dict[str, Any]:
    if _is_bare_you_attack(phrase, actor):
        return {**trigger, "attackers_declared": {"filter": {"card_type": "creature"}, "min": 1}}
    return trigger


#: RULE 701.5a: the `SPELL_COUNTERED` heads. "A spell or ability you control counters a spell" (Lullmage Mentor) keys
#: the event's countering controller (`player_id`, the "you" subject); "a spell you've cast is countered" (Multani's
#: Presence) keys the countered spell's own controller, whoever countered it, through its own trigger gate.
_COUNTERS_A_SPELL = "a spell or ability you control counters a spell"
_YOUR_SPELL_COUNTERED = re.compile(r"^a spell you(?:'ve| have)? cast is countered$")
#: Trigger key read by the binder: the countered spell's controller is this ability's controller (RULE 701.5a).
COUNTERED_SPELL_IS_YOURS_KEY = "countered_spell_is_yours"
#: RULE 707.10: "you copy an instant spell" (Kalamax) -- a `SPELL_COPIED`, with the copied spell's own object filter.
_COPY_A_SPELL = re.compile(r"^you copy (?P<phrase>an? .+ spell)$")
#: RULE 702.33b: "a player kicks a spell" is "a player casts a kicked spell" (Saproling Infestation).
_KICK_A_SPELL = re.compile(r"^(?:kick|kicks) a spell$")


def parse_player_event_head(cond: str) -> Optional[tuple[str, dict[str, Any], dict[str, Any]]]:
    """``(event, condition, trigger keys)`` for a player-event head, or ``None``."""
    cond = cond.strip().lower()
    if cond == _COUNTERS_A_SPELL:
        return "SPELL_COUNTERED", {"subject": "you"}, {}
    if _YOUR_SPELL_COUNTERED.fullmatch(cond):
        return "SPELL_COUNTERED", {"subject": "global"}, {COUNTERED_SPELL_IS_YOURS_KEY: True}
    copied = _COPY_A_SPELL.fullmatch(cond)
    if copied is not None:
        keys = parse_spell_phrase(copied.group("phrase"))
        if keys is None or set(keys) - {"spell_filter"}:
            return None  # a cast-context key (origin, ordinal ...) is not a property of a copy
        return "SPELL_COPIED", {"subject": "you"}, keys
    if cond == "the ring tempts you":
        return "RING_TEMPTED", {"subject": "you"}, {}
    if cond == "you unlock this door":
        # Scoped to the Room itself (only its own unlocked half carries the ability) and to the printed door.
        return "DOOR_UNLOCKED", {"subject": "self"}, {"filter": {"door": THIS_DOOR}}
    if cond.startswith("you're "):
        cond = "you are " + cond[len("you're "):]
    # "whenever combat damage is dealt to you" (Risona) — the passive spelling of "you're dealt combat damage".
    passive = _DAMAGE_DEALT_TO_YOU.fullmatch(cond)
    if passive is not None:
        cond = f"you are dealt {passive.group('kind') or ''}damage"
    m = _HEAD.match(cond)
    if m is None:
        return None
    condition = dict(_ACTORS[m.group("actor")])
    rest = m.group("rest").strip()
    trigger: dict[str, Any] = {}
    if rest.endswith(" " + _ONCE):
        trigger["limit"] = True
        rest = rest[: -len(_ONCE) - 1].strip()
    if _KICK_A_SPELL.fullmatch(rest):
        return "SPELL_CAST", condition, {**trigger, "spell_filter": {"kicked": True}}
    if m.group("actor") == "you" and rest == _PLAY_OR_CAST_FROM_EXILE:
        # RULE 305.1 / 601.2a: both `LAND_PLAYED` and `SPELL_CAST` stamp ``from_exile`` (Pia Nalaar, Consul of Revival).
        return ["LAND_PLAYED", "SPELL_CAST"], condition, {**trigger, "filter": {"from_exile": True}}
    if m.group("actor") == "you" and rest in _COMPOUND_VERBS:
        return _COMPOUND_VERBS[rest], condition, trigger
    if m.group("actor") == "you" and re.fullmatch(r"behold(?: an?\s+\w+)?", rest):
        return "BEHELD", condition, trigger
    for phrase, keys in PHASE_TAILS:
        if rest.endswith(" " + phrase):
            trigger.update(keys)
            rest = rest[: -len(phrase) - 1].strip()
            break
    if m.group("actor") == "you" and rest in _COMPOUND_VERBS and trigger:
        # "whenever you gain or lose life during your turn": the compound verb keeps its phase tail.
        return _COMPOUND_VERBS[rest], condition, trigger
    excluded = _DRAW_EXCEPT.fullmatch(rest)
    if excluded:
        n = excluded.group("n")
        trigger["skip_first_draws_in_draw_step"] = 1 if n == "one" else int(n)
        return "DRAW", condition, trigger
    damage = _DAMAGE.fullmatch(rest)
    if damage:
        condition["recipient"] = True
        trigger["filter"] = {"is_player": True}
        if damage.group("kind"):
            trigger["filter"]["combat"] = damage.group("kind").strip() == "combat"
        return "DAMAGE", condition, trigger
    attacks = _PLAYER_ATTACKS.fullmatch(rest)
    if attacks and m.group("actor") != "you":
        # "whenever a player attacks [with N or more creatures]" (Avatar Roku, Aurelia): once per declaration by that
        # player (RULE 508.1), not once per defender as `PLAYER_ATTACKED` would fire.
        spec: dict[str, Any] = {"filter": {"card_type": "creature"}, "min": int(attacks.group("n") or 1)}
        return "ATTACKERS_DECLARED", condition, {"attackers_declared": spec}
    defended = _PLAYER_ATTACKS_DEFENDER.fullmatch(rest)
    if defended and m.group("actor") != "you":
        kind = next(k for k in _DEFENDER_KEYS if defended.group(k))
        keys = dict(_DEFENDER_KEYS[kind])
        n = int(defended.group("n") or 1)
        if defended.group("one") == "1 or more":
            # Once per declaration, however many of the opponents it names: `ATTACKERS_DECLARED`
            # (its event lists every attacked player) rather than `PLAYER_ATTACKED`'s once-per-defender.
            return "ATTACKERS_DECLARED", condition, {
                **keys, "attackers_declared": {"filter": {"card_type": "creature"}, "min": n},
            }
        if n > 1:
            keys["attackers_at_least"] = n
        return "PLAYER_ATTACKED", condition, {**trigger, **keys}
    coin = _COIN_FLIP_RESULT.fullmatch(rest)
    if coin:
        trigger["filter"] = {"won": coin.group("res").startswith("win")}
        return "COIN_FLIP", condition, trigger
    die = _DIE_RESULT_HEAD.fullmatch(rest)
    if die:
        if die.group("lo") is None:
            trigger["filter"] = {"highest": True}
        elif die.group("cmp") is None:
            trigger["filter"] = {"die_result": int(die.group("lo"))}
        elif die.group("hi") is not None:
            lo, hi = sorted((int(die.group("lo")), int(die.group("hi"))))
            if hi - lo != 1:
                return None  # "a 1 or 3" is not one contiguous range
            trigger["filter"] = {"event_minimums": {"die_result": lo}, "event_maximums": {"die_result": hi}}
        elif die.group("cmp") in ("higher", "more", "greater"):
            trigger["filter"] = {"event_minimums": {"die_result": int(die.group("lo"))}}
        else:
            trigger["filter"] = {"event_maximums": {"die_result": int(die.group("lo"))}}
        return "DIE_RESULT", condition, trigger
    expend = _EXPEND.fullmatch(rest)
    if expend:
        trigger["filter"] = {"amount": int(expend.group("n"))}
        return "EXPEND", condition, trigger
    mana = _MANA_TAP.fullmatch(rest)
    if mana:
        parsed = parse_object_phrase(mana.group("object"))
        if parsed is None or parsed[1] is not None:
            return None
        controller = "you" if condition["subject"] == "you" else condition["scope"]
        return "TAPPED_FOR_MANA", {
            "subject": "group", "controller": controller, "filter": parsed[0],
            "other": rest.startswith("tap another ") or rest.startswith("taps another "),
        }, trigger
    tap = _TAP_UNTAPPED.fullmatch(rest)
    if tap is not None and m.group("actor") == "you":
        # RULE 701.26a (ENG-63): "you tap" = the controller of the tapping effect / the player paying the tap
        # cost (`TAPPED.tapper_id`); "untapped" is implicit (only an untapped -> tapped transition fires `TAPPED`);
        # "an opponent controls" scopes the tapped permanent's controller, not the tapper.
        return "TAPPED", {"subject": "group", "type": tap.group("type"), "controller": "not_you"}, {
            **trigger, TAPPER_IS_YOU_KEY: True,
        }
    nth_die = _NTH_DIE.fullmatch(rest)
    if nth_die is not None:
        trigger["is_nth_die_rolled_this_turn"] = _ORDINALS[nth_die.group("n")]
        return "DIE_RESULT", condition, trigger
    natural = _NATURAL_TWENTY.fullmatch(rest)
    if natural is not None:
        # "a natural 20": the d20's own face, before any modifier (RULE 706.4); one `DIE_RESULT` per kept die.
        trigger["filter"] = {"natural_result": NATURAL_TWENTY, "sides": NATURAL_TWENTY}
        return "DIE_RESULT", condition, trigger
    nth = _NTH_DRAW.match(rest)
    if nth is not None:
        trigger["is_nth_draw_this_turn"] = _ORDINALS[nth.group("n")]
        return "DRAW", condition, trigger
    if m.group("actor") == "you" and rest == _PLAY_LAND_NOT_FROM_HAND:
        # RULE 305.1 / 601.2a: playing a land from anywhere other than the hand (Shadow of the Goblin).
        trigger[NOT_FROM_HAND_KEY] = True
        return "LAND_PLAYED", condition, trigger
    land_status = _PLAY_LAND_STATUS.fullmatch(rest)
    if land_status is not None:
        # RULE 205.4a: "plays a nonbasic land" (Hidden Herd) -- `LAND_PLAYED` filtered on the land's supertype.
        trigger[PLAYED_LAND_BASIC_STATUS_KEY] = "nonbasic" if land_status.group("q") == "nonbasic" else "basic"
        return "LAND_PLAYED", condition, trigger
    if rest == _GRAVEYARD_ABILITY:
        trigger["filter"] = {"from_zone": "graveyard"}
        trigger[SOURCE_OWNED_BY_YOU_KEY] = True
        return "ACTIVATED_ABILITY", condition, trigger
    for phrase, event in _VERBS.items():
        if rest == phrase:
            return _once_per_declaration(phrase, event, m.group("actor")), condition, _declaration_keys(
                phrase, m.group("actor"), trigger,
            )
    for phrase, event in _VERBS.items():
        if rest.startswith(phrase + " "):
            tail = rest[len(phrase):].strip()
            if tail:
                phase, left = consume(tail, PHASE_TAILS)
                if phase is None or left:
                    return None
                trigger.update(phase)
            return _once_per_declaration(phrase, event, m.group("actor")), condition, _declaration_keys(
                phrase, m.group("actor"), trigger,
            )
    return None
