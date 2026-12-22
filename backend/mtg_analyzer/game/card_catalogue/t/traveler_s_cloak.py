from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register
from ...source_relative_filter import LANDWALK_OF_CHOSEN_TYPE


def _traveler_s_cloak() -> list[AbilitySpec]:
    """Enchant creature
    As this Aura enters, choose a land type.
    When this Aura enters, draw a card.
    Enchanted creature has landwalk of the chosen type.

    MEC-198. Enchant comes from the keyword catalogue. The as-enters pick (RULE 601.2b, any land type, RULE 305.6; `choose_basic_land_type_on_enter` with `any_land_type`) is
    stored on the Aura (`GameObject.chosen_land_type`); the standing ``landwalk_granted`` restriction on the host reads it
    live (`source_relative_filter.resolve_source_relative_entry`), so it ends with the Aura (RULE 702.14, 613.1f).
    """
    return [
        AbilitySpec("enter_replacement", [EffectSpec("choose_basic_land_type_on_enter", {"any_land_type": True})]),
        AbilitySpec(
            "triggered", [EffectSpec("draw", {"count": 1})],
            trigger={"event": EventType.ENTERS_BATTLEFIELD, "condition": {"subject": "self"}},
        ),
        AbilitySpec("static", [EffectSpec("combat_restriction", {
            "kind": "landwalk_granted", "landwalk": LANDWALK_OF_CHOSEN_TYPE, "affects": "attached_permanent"})]),
    ]


register("Traveler's Cloak", _traveler_s_cloak)
