"""ENG-72: deterministic sample boards and the `legal_targets` snapshot over every target kind.

The snapshot is what ``tests/data/eng72_target_golden.json.gz`` was recorded from, at the commit before ``legal_targets``
began to dispatch on structure.  `tests/test_eng72_target_frames.py` re-computes it and requires it unchanged.

The board is built to give every object class of every frame something to match and something to miss: creatures of
every colour class, tapped / attacking / blocking / token / legendary / hexproof / Human / Werewolf ones on both sides,
artifacts (Equipment attached, Vehicle, Spacecraft, token, named Incubator), enchantments (an attached Aura, a Saga),
lands (basic, nonbasic, Mountain, Forest), planeswalkers, battles, a Room, a haunted creature, graveyard and exile
contents on several seats, a suspended card, spells of every type and abilities on the stack, and four seats (one
eliminated).  Every object has a unique name, so a result is a list of names.
"""

from __future__ import annotations

import re
from typing import Any, Optional

from mtg_analyzer.game.game_engine import GameEngine
from mtg_analyzer.models.cards.card import Card
from mtg_analyzer.models.game.game_object import GameObject, Zone
from mtg_analyzer.models.game.game_state import GameState, StackItem
from mtg_analyzer.models.game.player import Player
from mtg_analyzer.models.mana.mana_cost import ManaCost

CONTROLLER = "p1"
SEATS = ("p1", "p2", "p3", "p4")
ELIMINATED_SEAT = "p4"

#: ``(name, type line, mana cost, controller, extras)``: the battlefield.  Extras are attribute assignments.
_BATTLEFIELD: tuple[tuple[str, str, str, str, dict[str, Any]], ...] = (
    ("Mine Bear", "Creature — Bear", "{1}{G}", "p1", {}),
    ("Mine Elf Tapped", "Creature — Elf Druid", "{G}", "p1", {"tapped": True}),
    ("Mine Legend", "Legendary Creature — Human Wizard", "{1}{U}{R}", "p1", {}),
    ("Mine Golem", "Artifact Creature — Golem", "{4}", "p1", {}),
    ("Mine Wolf", "Creature — Werewolf", "{2}{R}", "p1", {}),
    ("Mine Hexproof", "Creature — Dryad", "{2}{G}", "p1", {"keywords": ["Hexproof"]}),
    ("Mine Rock", "Artifact", "{2}", "p1", {}),
    ("Mine Token Rock", "Artifact", "", "p1", {"is_token": True}),
    ("Mine Sword", "Artifact — Equipment", "{3}", "p1", {"attach": "Mine Bear"}),
    ("Mine Loose Sword", "Artifact — Equipment", "{1}", "p1", {}),
    ("Mine Vehicle", "Artifact — Vehicle", "{3}", "p1", {}),
    ("Mine Ship", "Artifact — Spacecraft", "{2}", "p1", {}),
    ("Incubator", "Token Artifact — Incubator", "", "p1", {"is_token": True}),
    ("Mine Idea", "Enchantment", "{1}{W}", "p1", {}),
    ("Mine Aura", "Enchantment — Aura", "{1}{U}", "p1", {"attach": "Opp Bear"}),
    ("Mine Saga", "Enchantment — Saga", "{2}{B}", "p1", {}),
    ("Mine Plains", "Basic Land — Plains", "", "p1", {}),
    ("Mine Forest", "Basic Land — Forest", "", "p1", {}),
    ("Mine Mountain", "Basic Land — Mountain", "", "p1", {}),
    ("Mine Cavern", "Land", "", "p1", {}),
    ("Mine Walker", "Legendary Planeswalker — Jace", "{2}{U}{U}", "p1", {"counters": {"loyalty": 4}}),
    ("Mine Room", "Enchantment — Room", "{2}{R}", "p1", {}),
    ("Opp Bear", "Creature — Bear", "{1}{G}", "p2", {}),
    ("Opp Attacker", "Creature — Soldier", "{W}", "p2", {"attacking": True}),
    ("Opp Blocker", "Creature — Wall", "{1}{W}", "p2", {"blocking_name": "Mine Bear"}),
    ("Opp Multicolor", "Creature — Dragon", "{R}{G}{W}", "p2", {}),
    ("Opp Colorless", "Artifact Creature — Construct", "{6}", "p2", {}),
    ("Opp Human", "Creature — Human Soldier", "{2}{W}", "p2", {"tapped": True}),
    ("Opp Haunted", "Creature — Spirit", "{1}{B}", "p2", {}),
    ("Opp Shroud", "Creature — Illusion", "{1}{U}", "p2", {"keywords": ["Shroud"]}),
    ("Opp Hexproof", "Creature — Dryad", "{G}", "p2", {"keywords": ["Hexproof"]}),
    ("Opp Rock", "Artifact", "{1}", "p2", {}),
    ("Opp Sword", "Artifact — Equipment", "{2}", "p2", {"attach": "Opp Bear"}),
    ("Opp Vehicle", "Artifact — Vehicle", "{4}", "p2", {}),
    ("Opp Idea", "Enchantment", "{2}{W}", "p2", {}),
    ("Opp Island", "Basic Land — Island", "", "p2", {}),
    ("Opp Cavern", "Land", "", "p2", {}),
    ("Opp Forest", "Basic Land — Forest", "", "p2", {}),
    ("Opp Walker", "Planeswalker — Chandra", "{2}{R}{R}", "p2", {"counters": {"loyalty": 5}}),
    ("Opp Battle", "Battle — Siege", "{3}{R}", "p2", {"counters": {"defense": 4}}),
    ("Third Bear", "Creature — Bear", "{G}", "p3", {}),
    ("Third Rock", "Artifact", "{3}", "p3", {}),
    ("Third Cavern", "Land", "", "p3", {}),
    ("Third Walker", "Planeswalker — Ajani", "{1}{W}{W}", "p3", {"counters": {"loyalty": 3}}),
    ("Time Rock", "Artifact", "{2}", "p3", {"counters": {"time": 2}}),
    # Owned by p1 but controlled by p2 (an exchange): separates "you control" from "you own".
    ("Stolen Bear", "Creature — Bear", "{2}{G}", "p2", {"owner": "p1"}),
)

#: ``(name, type line, mana cost, owner, extras)``: graveyards and exile.
_GRAVEYARDS: tuple[tuple[str, str, str, str, dict[str, Any]], ...] = (
    ("GY1 Creature", "Creature — Bear", "{1}{G}", "p1", {}),
    ("GY1 Legend", "Legendary Creature — Human Soldier", "{2}{W}", "p1", {}),
    ("GY1 Zombie", "Creature — Zombie", "{1}{B}", "p1", {}),
    ("GY1 Rebel", "Creature — Rebel", "{W}", "p1", {}),
    ("GY1 Mercenary", "Creature — Mercenary", "{R}", "p1", {}),
    ("GY1 Dragon", "Creature — Dragon", "{4}{R}{R}", "p1", {}),
    ("GY1 Assassin", "Legendary Artifact Creature — Assassin", "{3}", "p1", {}),
    ("GY1 Doctor", "Creature — Time Lord Doctor", "{2}{U}", "p1", {}),
    ("GY1 Artifact", "Artifact", "{2}", "p1", {}),
    ("GY1 Equipment", "Artifact — Equipment", "{1}", "p1", {}),
    ("GY1 Vehicle", "Artifact — Vehicle", "{3}", "p1", {}),
    ("GY1 Spacecraft", "Artifact — Spacecraft", "{4}", "p1", {}),
    ("GY1 Enchantment", "Enchantment", "{1}{W}", "p1", {}),
    ("GY1 Aura", "Enchantment — Aura", "{1}{U}", "p1", {}),
    ("GY1 Saga", "Enchantment — Saga", "{2}{B}", "p1", {}),
    ("GY1 Land", "Land", "", "p1", {}),
    ("GY1 Basic", "Basic Land — Swamp", "", "p1", {}),
    ("GY1 Walker", "Legendary Planeswalker — Liliana", "{3}{B}{B}", "p1", {}),
    ("GY1 Battle", "Battle — Siege", "{3}{R}", "p1", {}),
    ("GY1 Instant", "Instant", "{U}", "p1", {}),
    ("GY1 Sorcery", "Sorcery", "{2}{R}", "p1", {}),
    ("GY1 Cycler", "Sorcery", "{1}{G}", "p1", {"oracle": "Cycling {2}"}),
    ("GY1 Kindred", "Kindred Instant — Goblin", "{1}{B}", "p1", {}),
    ("GY2 Creature", "Creature — Elf", "{G}", "p2", {}),
    ("GY2 Artifact", "Artifact", "{3}", "p2", {}),
    ("GY2 Land", "Land", "", "p2", {}),
    ("GY2 Instant", "Instant", "{R}", "p2", {}),
    ("GY2 Walker", "Planeswalker — Gideon", "{2}{W}{W}", "p2", {}),
    ("GY2 Legend", "Legendary Creature — Elf Warrior", "{1}{G}{G}", "p2", {}),
    ("GY3 Creature", "Creature — Cat", "{1}{W}", "p3", {}),
    ("GY3 Enchantment", "Enchantment", "{2}", "p3", {}),
    ("GY3 Sorcery", "Sorcery", "{1}{B}", "p3", {}),
    ("GY4 Creature", "Creature — Rat", "{B}", "p4", {}),  # an eliminated seat: living_players skips it
)

#: Every first-seat graveyard card again for the second and third seat, so each scope has every type to match or miss.
_GRAVEYARDS = _GRAVEYARDS + tuple(
    (name.replace("GY1", f"GY{seat[1]}x"), type_line, cost, seat, extras)
    for seat in ("p2", "p3") for name, type_line, cost, owner, extras in _GRAVEYARDS if owner == "p1"
)

_EXILE: tuple[tuple[str, str, str, str, dict[str, Any]], ...] = (
    ("EX1 Creature", "Creature — Bear", "{1}{G}", "p1", {}),
    ("EX2 Creature", "Creature — Elf", "{G}", "p2", {}),
    ("EX2 FaceDown", "Creature — Elf", "{G}", "p2", {"face_down_in_exile": True}),
    ("EX3 Land", "Land", "", "p3", {}),
    ("EX3 Suspended", "Creature — Beast", "{3}{G}", "p3", {"suspended": True}),
    ("EX4 Creature", "Creature — Rat", "{B}", "p4", {}),
)

#: ``(name, type line, mana cost, controller)``: spells on the stack.
_SPELLS: tuple[tuple[str, str, str, str], ...] = (
    ("Spell Mine Creature", "Creature — Elf", "{1}{G}", "p1"),
    ("Spell Mine Instant", "Instant", "{U}", "p1"),
    ("Spell Opp Sorcery", "Sorcery", "{2}{R}", "p2"),
    ("Spell Opp Creature", "Creature — Goblin", "{R}", "p2"),
    ("Spell Third Artifact", "Artifact", "{3}", "p3"),
    ("Spell Opp Land Aura", "Enchantment — Aura", "{1}{W}", "p2"),
)

#: ``(description, controller, source name, category)``: abilities on the stack.
_ABILITIES: tuple[tuple[str, str, str, str], ...] = (
    ("Mine activated", "p1", "Mine Rock", "activated_ability"),
    ("Opp activated", "p2", "Opp Rock", "activated_ability"),
    ("Opp triggered", "p2", "Opp Bear", "triggered_ability"),
    ("Third triggered", "p3", "Third Bear", "triggered_ability"),
)


def card(name: str, type_line: str, cost: str, **extra: Any) -> Card:
    is_creature = "Creature" in type_line
    return Card(
        id=name, name=name, type_line=type_line, mana_cost_string=cost,
        converted_mana_cost=ManaCost.parse(cost).converted_mana_cost if cost else 0,
        is_creature=is_creature, is_land="Land" in type_line,
        is_instant="Instant" in type_line, is_sorcery="Sorcery" in type_line,
        power=2 if is_creature else None, toughness=2 if is_creature else None,
        oracle_text=extra.pop("oracle", ""), keywords=extra.pop("keywords", None),
        is_legendary="Legendary" in type_line.split("—")[0],
    )


def _object(entry, zone: Zone, owner: str) -> GameObject:
    name, type_line, cost, _holder, extras = entry
    obj = GameObject(card(name, type_line, cost, **{k: v for k, v in extras.items() if k in ("oracle", "keywords")}),
                     owner_id=owner, zone=zone)
    obj.summoning_sick = False
    return obj


class Board:
    """A built board: ``engine``, ``state`` and every object by its (unique) name."""

    def __init__(self) -> None:
        self.engine = GameEngine.new_game(
            [(seat, seat.upper(), [card("Filler", "Creature — Bear", "{1}")] * 3) for seat in SEATS],
            starting_life=20, starting_hand=0)
        self.state: GameState = self.engine.state
        self.by_name: dict[str, GameObject] = {}
        self._fill()

    def _fill(self) -> None:
        state = self.state
        for entry in _BATTLEFIELD:
            name, _type_line, _cost, holder, extras = entry
            obj = _object(entry, Zone.BATTLEFIELD, extras.get("owner", holder))
            obj.controller_id = holder
            obj.tapped = bool(extras.get("tapped"))
            obj.is_token = bool(extras.get("is_token"))
            obj.intrinsic_keywords = {word.lower() for word in extras.get("keywords", ())}
            state.add_to_battlefield(obj)
            obj.counters = dict(extras.get("counters") or {})
            self.by_name[name] = obj
        for entry in _BATTLEFIELD:
            name, extras = entry[0], entry[4]
            obj = self.by_name[name]
            if "attach" in extras:
                obj.attached_to = self.by_name[extras["attach"]].instance_id
            if extras.get("attacking"):
                obj.attacking = True
            if "blocking_name" in extras:
                obj.blocking = self.by_name[extras["blocking_name"]].instance_id
        self.by_name["Mine Bear"].attacking = True  # the creature "Opp Blocker" blocks
        for entry in _GRAVEYARDS:
            obj = _object(entry, Zone.GRAVEYARD, entry[3])
            state.player_by_id(entry[3]).graveyard.append(obj)
            self.by_name[entry[0]] = obj
        for entry in _EXILE:
            obj = _object(entry, Zone.EXILE, entry[3])
            if entry[4].get("face_down_in_exile"):
                obj.face_down_in_exile = True
            if entry[4].get("suspended"):
                obj.counters = {"time": 2}
                obj.parametric_keywords = {"suspend": {"cost": "{G}", "time": 2}}
            state.player_by_id(entry[3]).exile.append(obj)
            self.by_name[entry[0]] = obj
        haunter = _object(("Haunter", "Creature — Spirit", "{1}{B}", "p2", {}), Zone.EXILE, "p2")
        haunter.haunting_instance_id = self.by_name["Opp Haunted"].instance_id
        haunter.haunting_incarnation = self.by_name["Opp Haunted"].zone_incarnation
        state.player_by_id("p2").exile.append(haunter)
        self.by_name["Haunter"] = haunter
        for name, type_line, cost, holder in _SPELLS:
            obj = _object((name, type_line, cost, holder, {}), Zone.STACK, holder)
            state.stack.append(StackItem("spell", holder, obj=obj, description=name))
            self.by_name[name] = obj
        for description, holder, source_name, category in _ABILITIES:
            state.stack.append(StackItem(
                "ability", holder, source=self.by_name[source_name], description=description, category=category))
        state.player_by_id(ELIMINATED_SEAT).has_lost = True
        # "target player who was dealt combat damage by ~ this turn": Mine Bear connected with p2.
        from mtg_analyzer.models.game.events import EventType, GameEvent

        state.fire_event(GameEvent(EventType.DAMAGE, source_id=self.by_name["Mine Bear"].instance_id, target_id="p2",
                                   is_player=True, combat=True, amount=2))
        self.by_name["GY1 Creature"].attacking = True
        self.by_name["GY2 Creature"].attacking = True  # a graveyard card carrying a stale combat flag, as the old filter reads it
        self.by_name["GY3 Creature"].blocking = self.by_name["Mine Bear"].instance_id
        state.active_player_index = 0

    def with_source(self, name: Optional[str]) -> Optional[GameObject]:
        return self.by_name[name] if name else None


def attachment_source(board: Board, keyword: str, params: dict[str, Any]) -> GameObject:
    """A fresh permanent of p1's whose own attach keyword (RULE 702.6 / 702.67 / 702.151 / 303.4) restricts ``permanent``."""
    obj = _object(("Host-" + keyword, "Artifact", "{1}", CONTROLLER, {}), Zone.BATTLEFIELD, CONTROLLER)
    obj.controller_id = CONTROLLER
    obj.parametric_keywords = {keyword: params}
    return obj


# --- the snapshot ---------------------------------------------------------------------------------------------------

#: Spec qualifiers a kind may honour or ignore; each variant is one `TargetSpec` keyword set.
VARIANTS: dict[str, dict[str, Any]] = {
    "base": {},
    "exclude_source": {"exclude_source": True},
    "red": {"color": "R"},
    "green_or_white": {"colors": ("G", "W")},
    "mv_max_2": {"max_mana_value": 2},
    "mv_min_3": {"min_mana_value": 3},
    "mv_exact_3": {"exact_mana_value": 3},
    "filter_attacking": {"creature_filter": {"attacking": True}},
    "filter_bear": {"creature_filter": {"subtype": "bear"}},
    "filter_artifact": {"creature_filter": {"card_type": "artifact"}},
    "subtype_zombie": {"subtype": "zombie"},
    "no_legendary": {"exclude_legendary": True},
    "active_player": {"active_player_only": True},
    "life_relation": {"player_relation": {"measure": "life", "relation": "more", "margin": 1}},
    "scoped_p3": {"scoped_player_id": "p3"},
    "antecedent": {"prior_target_antecedent": True},
    "spell_noncreature": {"spell_filter": {"noncreature": True}},
    "spell_instant_sorcery": {"spell_filter": {"card_types": ["instant", "sorcery"]}},
    "stack_source_artifact": {"stack_source_filter": {"card_types": ["artifact"]}},
}
#: The variants a graveyard-family kind is run with (the other qualifiers are not read by that family).
GRAVEYARD_VARIANTS = ("base", "exclude_source", "red", "mv_max_2", "mv_min_3", "subtype_zombie", "no_legendary", "filter_bear")

#: The generated graveyard family (`<scope>_graveyard_<card class>`): run with fewer variants, as it reads fewer qualifiers.
GRAVEYARD_FAMILY = re.compile(r"^(graveyard|any_graveyard|opponent_graveyard|defending_graveyard|that_player_graveyard)_")

#: Context: ``(source name or None, trigger event or None)``.
CONTEXTS: dict[str, tuple[Optional[str], Optional[dict[str, Any]]]] = {
    "none": (None, None),
    "source_bear": ("Mine Bear", None),
    "source_blocker": ("Opp Blocker", None),
    "event_defending_p2": ("Mine Bear", {"defending_player_id": "p2", "player_id": "p2"}),
    "event_damaged_p3": ("Mine Bear", {"is_player": True, "target_id": "p3", "amount": 2, "mana_value": 3}),
}
#: Kinds that are a relation to the ability's own source (RULE 509): a target requirement always has one.
NEEDS_SOURCE = frozenset({"creature_source_is_blocking", "creature_blocking_source"})
GRAVEYARD_CONTEXTS = ("none", "source_bear", "event_defending_p2", "event_damaged_p3")
#: ``permanent`` is restricted by its source's own attach keyword (RULE 702.6a / 702.67a / 702.151a / 303.4).
ATTACH_SOURCES: dict[str, tuple[str, dict[str, Any]]] = {
    "equip": ("equip", {}),
    "fortify": ("fortify", {}),
    "reconfigure": ("reconfigure", {}),
    **{f"enchant_{label}": ("enchant", params) for label, params in (
        ("creature", {"quality": "creature"}), ("creature_you", {"quality": "creature", "controller": "you"}),
        ("creature_opp", {"quality": "creature", "controller": "not_you"}), ("artifact", {"quality": "artifact"}),
        ("land", {"quality": "land"}), ("enchantment", {"quality": "enchantment"}),
        ("planeswalker", {"quality": "planeswalker"}), ("permanent", {"quality": "permanent"}),
        ("empty", {"quality": ""}), ("creature_or_vehicle", {"quality": "creature or vehicle"}),
        ("non_human", {"quality": "non-human creature"}), ("graveyard", {"quality": "creature card in a graveyard"}),
        ("unknown", {"quality": "gadget"}))},
}


def label(board: Board, option: dict[str, Any]) -> str:
    """One offered target as a stable string: player id, ability description, or object name (plus ``#controller``)."""
    if "player_id" in option:
        return f"@{option['player_id']}"
    if "stack_id" in option:
        return f"ability:{option['name']}"
    suffix = f"#{option['controller_id']}" if "controller_id" in option else ""
    return f"{option['name']}{suffix}"


def _offered(board: Board, kind: str, variant: str, source: Optional[GameObject], event) -> list[str]:
    from mtg_analyzer.game.targeting import TargetSpec, legal_targets

    spec = TargetSpec(kind=kind, **VARIANTS[variant])
    try:
        options = legal_targets(board.state, CONTROLLER, spec, source, event)
    except Exception as error:  # a crash is part of the behaviour being pinned
        return [f"!{type(error).__name__}"]
    return [label(board, option) for option in options]


def scenarios(kinds):
    """Yield ``(kind, variant, context, source name or attach label)`` in a fixed order."""
    for kind in sorted(kinds):
        family = bool(GRAVEYARD_FAMILY.match(kind))
        for variant in (GRAVEYARD_VARIANTS if family else VARIANTS):
            for context in (GRAVEYARD_CONTEXTS if family else CONTEXTS):
                if context == "none" and kind in NEEDS_SOURCE:
                    continue  # reads the source's own combat assignment; the old branch raised on no source
                yield kind, variant, context, ""
        if kind == "permanent":
            for variant in ("base", "exclude_source", "red", "mv_max_2"):
                for attach in ATTACH_SOURCES:
                    yield kind, variant, "none", attach


def snapshot(kinds) -> dict[str, Any]:
    """``{"lists": [...unique result lists...], "matrix": [list id per scenario, in `scenarios` order]}``."""
    board = Board()
    board.state.player_by_id("p2").life = 25  # for the life-relation variant
    lists: list[list[str]] = []
    index: dict[tuple[str, ...], int] = {}
    matrix: list[int] = []
    for kind, variant, context, attach in scenarios(kinds):
        if attach:
            keyword, params = ATTACH_SOURCES[attach]
            source, event = attachment_source(board, keyword, params), None
        else:
            source_name, event = CONTEXTS[context]
            source = board.with_source(source_name)
        found = tuple(_offered(board, kind, variant, source, event))
        if found not in index:
            index[found] = len(lists)
            lists.append(list(found))
        matrix.append(index[found])
    return {"lists": lists, "matrix": matrix}
