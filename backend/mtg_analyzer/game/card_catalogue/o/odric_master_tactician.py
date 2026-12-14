from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _odric_master_tactician() -> list[AbilitySpec]:
    """First strike
    Whenever Odric and at least three other creatures attack, you choose which creatures block this combat and how those
    creatures block.

    — MEC-182 (RULE 509.1). First strike is the RULE 702 keyword. The head is Legion Loyalist's battalion shape with
    ``min`` 3; the body is `choose_blocks_this_turn` (every opponent's declaration is made by Odric's controller until the
    turn ends -- the combat it was announced in -- while RULE 509.1a-c legality still binds the chosen blocks).
    """
    return [
        AbilitySpec(
            "triggered",
            [EffectSpec("choose_blocks_this_turn", {})],
            trigger={
                "event": EventType.ATTACKERS_DECLARED, "condition": {"subject": "you"},
                "attackers_declared": {
                    "filter": {"card_type": "creature"}, "min": 3, "other": True, "includes_source": True,
                },
            },
        ),
    ]


register("Odric, Master Tactician", _odric_master_tactician)
