from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _neurok_transmuter() -> list[AbilitySpec]:
    """{U}: Target creature becomes an artifact in addition to its other types until end of turn.
    {U}: Until end of turn, target artifact creature becomes blue and isn't an artifact.

    The first ability is the parser's own reading. The second removes the artifact type (layer 4) and sets the color
    blue (layer 5); the target must be an artifact creature when targeted.
    """
    return [
        AbilitySpec(
            "activated",
            [EffectSpec("grant_until", {
                "duration": "end_of_turn",
                "static": {"type": "type_change", "params": {"add_types": ["artifact"]}},
                "target_kind": {"pools": [{"object": "permanent", "zone": "battlefield",
                                           "honours": ["color", "mana_value", "creature_filter"],
                                           "emit_controller": True, "terms": [{"types": ["creature"]}]}]},
            })],
            cost={"text": "{U}"},
        ),
        AbilitySpec(
            "activated",
            [EffectSpec("grant_until", {
                "duration": "end_of_turn",
                "static": {"type": "type_change", "params": {"remove_types": ["artifact"]}},
                "extra_statics": [{"type": "color_change", "params": {"colors": ["U"], "set": True}}],
                "target_kind": {"pools": [{"object": "permanent", "zone": "battlefield",
                                           "honours": ["color", "mana_value", "creature_filter"],
                                           "emit_controller": True, "terms": [{"types": ["creature"]}]}]},
                # RULE 115.2: legal only against an artifact creature (the filter narrows the creature pool).
                "creature_filter": {"card_type": "artifact"},
            })],
            cost={"text": "{U}"},
        ),
    ]


register("Neurok Transmuter", _neurok_transmuter)
