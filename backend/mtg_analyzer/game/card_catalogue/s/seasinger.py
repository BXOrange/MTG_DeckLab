from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _seasinger() -> list[AbilitySpec]:
    """When you control no Islands, sacrifice this creature.
    You may choose not to untap this creature during your untap step.
    {T}: Gain control of target creature whose controller controls an Island for as long as you control this creature and this creature remains tapped.

    PAR-342. The first two lines are the parser's own readings. The ability is `gain_control_until_eot` with a
    ``controlled_tapped`` window (RULE 611.2b: it ends the moment you stop controlling Seasinger or it untaps, and
    never resumes), and the target restriction ``controller_controls_land_subtype`` (RULE 305.6, judged on
    announcement and again on resolution, as the official ruling says). The stolen creature stays yours if it stops
    being a creature, because the window never looks at the target's type.
    """
    return [
        AbilitySpec("triggered", [EffectSpec("sacrifice_self", {})],
                    trigger={"event": EventType.LEAVES_BATTLEFIELD, "controls_none_of_type": "island"}),
        AbilitySpec("static", [EffectSpec("no_untap_optional", {})]),
        AbilitySpec(
            "activated",
            [EffectSpec("gain_control_until_eot", {
                "target_kind": "creature", "duration": "permanent", "haste": False, "untap": False,
                "while_source": "controlled_tapped",
                "creature_filter": {"controller_controls_land_subtype": "island"},
            })],
            cost={"text": "{T}"},
        ),
    ]


register("Seasinger", _seasinger)
