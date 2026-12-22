from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register
from ...source_relative_filter import LANDWALK_OF_CHOSEN_TYPE


def _giant_slug() -> list[AbilitySpec]:
    """{5}: At the beginning of your next upkeep, choose a basic land type. This creature gains landwalk of the chosen
    type until the end of that turn.

    MEC-198. RULE 603.7: resolving the activation only arms a delayed trigger (controller scope, so it is the *activating*
    player's next upkeep, whoever controls the Slug then -- the 2004 ruling). When that delayed ability resolves, the
    type is chosen (RULE 608.2d, `choose_for_source`, basic types only) and the Slug gains ``landwalk_granted`` of it
    until end of turn (RULE 702.14, 613.1f; `combat._landwalk_slugs`).
    """
    return [
        AbilitySpec(
            "activated",
            [EffectSpec("create_delayed_trigger", {
                "step": "upkeep", "scope": "controller",
                "effects": [{"type": "seq", "params": {"effects": [
                    {"type": "choose_for_source", "params": {"kind": "basic_land_type"}},
                    {"type": "combat_restriction_this_turn", "params": {
                        "restriction": {"kind": "landwalk_granted", "landwalk": LANDWALK_OF_CHOSEN_TYPE}}},
                ]}}],
                "description": "Giant Slug: Landwalk eines gewählten Standardland-Typs",
            })],
            cost={"text": "{5}"},
        ),
    ]


register("Giant Slug", _giant_slug)
