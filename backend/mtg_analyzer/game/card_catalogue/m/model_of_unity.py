from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _model_of_unity() -> list[AbilitySpec]:
    """Whenever players finish voting, you and each opponent who voted for a choice you voted for may scry 2.
    {T}: Add one mana of any color.

    — MEC-194. `for_each` over the ``you_and_opponents_voted_alike`` vote group; each member is asked (`optional`,
    ``player="target"``, ``acting="chooser"``) and then scries 2 as themselves (RULE 701.22)."""
    return [
        AbilitySpec(
            "triggered",
            [EffectSpec("for_each", {"over": {"vote_group": "you_and_opponents_voted_alike"}, "effects": [
                {"type": "optional", "params": {"player": "target", "acting": "chooser", "effects": [
                    {"type": "scry", "params": {"count": 2}},
                ]}},
            ]})],
            trigger={"event": EventType.PLAYERS_FINISHED_VOTING},
        ),
        AbilitySpec("activated", [EffectSpec("add_mana", {"colors": ["ANY"]})], cost={"text": "{T}"}),
    ]


register("Model of Unity", _model_of_unity)
