from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _tamiyo_seasoned_scholar() -> list[AbilitySpec]:
    """+2: Until your next turn, whenever a creature attacks you or a planeswalker you control, it gets -1/-0 until end of turn.
    −3: Return target instant or sorcery card from your graveyard to your hand. If it's a green card, add one mana of any color.
    −7: Draw cards equal to half the number of cards in your library, rounded up. You get an emblem with "You have no maximum hand size."

    The back face of Tamiyo, Inquisitive Student, registered alone (the front is parser-claimed).
    """
    return [
        AbilitySpec(
            "activated",
            [EffectSpec("create_turn_trigger", {
                "duration": "your_next_turn",
                "trigger": {
                    "event": EventType.ATTACKS,
                    "condition": {
                        "subject": "group", "controller": "any", "other": False, "type": "creature",
                        "attacks_you_or_planeswalker": True,
                    },
                },
                "effects": [{"type": "pump", "params": {
                    "power": -1, "toughness": 0, "trigger_subject": True, "trigger_event_key": "__group_subject__",
                }}],
            })],
            cost={"loyalty": 2},
        ),
        AbilitySpec(
            "activated",
            [
                EffectSpec("return_from_graveyard", {
                    "target_kind": "graveyard_instant_or_sorcery", "destination": "hand",
                }),
                EffectSpec("add_mana", {"colors": ["ANY"]},
                           condition={"kind": "is_color", "color": "G", "of": "previous_target"}),
            ],
            cost={"loyalty": -3},
        ),
        AbilitySpec(
            "activated",
            [
                EffectSpec("draw", {"count": {
                    "kind": "resource", "resource": "library_size", "divide": 2, "round_up": True,
                }}),
                EffectSpec("create_emblem", {"ability": {
                    "ability_kind": "static",
                    "effects": [{"type": "no_max_hand_size", "params": {"affects": "you"}}],
                }}),
            ],
            cost={"loyalty": -7},
        ),
    ]


register("Tamiyo, Seasoned Scholar", _tamiyo_seasoned_scholar)
