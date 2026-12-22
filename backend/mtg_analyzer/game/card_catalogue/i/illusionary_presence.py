from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register
from ...source_relative_filter import LANDWALK_OF_CHOSEN_TYPE


def _illusionary_presence() -> list[AbilitySpec]:
    """Cumulative upkeep {U}
    At the beginning of your upkeep, choose a land type. This creature gains landwalk of the chosen type until end of turn.

    MEC-198. Cumulative upkeep (RULE 702.24) comes from the keyword catalogue, independent of this registry. The upkeep
    trigger asks for *any* land type (``land_type``, RULE 305.6 / 205.3i -- not a supertype such as snow, per the 2005
    ruling) as it resolves (RULE 608.2d) and grants ``landwalk_granted`` of it until end of turn (RULE 702.14, 613.1f).
    """
    return [
        AbilitySpec(
            "triggered",
            [EffectSpec("seq", {"effects": [
                {"type": "choose_for_source", "params": {"kind": "land_type"}},
                {"type": "combat_restriction_this_turn", "params": {
                    "restriction": {"kind": "landwalk_granted", "landwalk": LANDWALK_OF_CHOSEN_TYPE}}},
            ]})],
            trigger={"event": EventType.STEP_BEGIN, "filter": {"step": "upkeep"}, "phase_relation": "you"},
        ),
    ]


register("Illusionary Presence", _illusionary_presence)
