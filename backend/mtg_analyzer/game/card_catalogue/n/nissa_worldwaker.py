from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.catalogue.effect_rows.search_control_attach import ANY_NUMBER_SEARCH_CAP
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _nissa_worldwaker() -> list[AbilitySpec]:
    """+1: Target land you control becomes a 4/4 Elemental creature with trample. It's still a land.
    +1: Untap up to four target Forests.
    −7: Search your library for any number of basic land cards, put them onto the battlefield, then shuffle. Those
    lands become 4/4 Elemental creatures with trample. They're still lands.

    The two +1 abilities are the parser's own readings. The −7 searches for any number (`ANY_NUMBER_SEARCH_CAP`), and
    its ``then_specs`` tail makes each fetched land (``previous_targets``, RULE 608.2c) a creature with no stated
    duration (RULE 611.2a, ``rest_of_game``), exactly like the first +1.
    """
    becomes_elemental = {
        "static": {"type": "type_change", "params": {
            "add_types": ["creature"], "power": 4, "toughness": 4, "add_subtypes": ["Elemental"]}},
        "extra_statics": [{"type": "grant_keyword", "params": {"keywords": ["trample"]}}],
    }
    return [
        AbilitySpec(
            "activated",
            [EffectSpec("grant_until", {
                "duration": "rest_of_game",
                "target_kind": {"pools": [{"object": "permanent", "zone": "battlefield", "scope": "you",
                                           "honours": ["color", "creature_filter"], "terms": [{"types": ["land"]}]}]},
                **becomes_elemental,
            })],
            cost={"loyalty": 1},
        ),
        AbilitySpec(
            "activated",
            [EffectSpec("seq", {"effects": [
                {"type": "choose_targets", "params": {
                    "kinds": ["permanent"], "count": 4, "optional": True, "creature_filter": {"subtype": "forest"}}},
                {"type": "for_each", "params": {"over": {"targets": True, "simultaneous": True}, "effects": [
                    {"type": "tap", "params": {
                        "target_kind": {"pools": [{"object": "permanent", "zone": "battlefield",
                                                   "honours": ["color", "mana_value", "creature_filter"],
                                                   "emit_controller": True, "attach_host": True}]},
                        "untap": True}}]}},
            ]})],
            cost={"loyalty": 1},
        ),
        AbilitySpec(
            "activated",
            [EffectSpec("search", {
                "criteria": {"basic": True}, "destination": "battlefield", "count": ANY_NUMBER_SEARCH_CAP,
                "then_specs": [{"type": "for_each", "params": {"over": {"previous_targets": True}, "effects": [
                    {"type": "grant_until", "params": {
                        "duration": "rest_of_game", "target_kind": "permanent",
                        "static": {"type": "type_change", "params": {
                            "affects": "self", "add_types": ["creature"], "power": 4, "toughness": 4,
                            "add_subtypes": ["Elemental"]}},
                        "extra_statics": [{"type": "grant_keyword", "params": {
                            "affects": "self", "keywords": ["trample"]}}],
                    }},
                ]}}],
            })],
            cost={"loyalty": -7},
        ),
    ]


register("Nissa, Worldwaker", _nissa_worldwaker)
