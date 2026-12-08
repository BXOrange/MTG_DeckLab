from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: RULE 104.2a: "eight or more artifacts with the same name as one another".
_SAME_NAME_ARTIFACTS_FOR_THE_WIN = 8


def _mechanized_production() -> list[AbilitySpec]:
    """Enchant artifact you control
    At the beginning of your upkeep, create a token that's a copy of enchanted artifact. Then if you control eight or
    more artifacts with the same name as one another, you win the game.

    -- PAR-336. The Aura keyword and the copy half are the parser's own claims (`copy_permanent` over the attached
    permanent). The win is a conditional `win_game` after the copy in the same resolution (RULE 608.2c, the "Then
    if" reads the board the copy just changed) over `control_same_name_at_least` (Endless Atlas's predicate).
    """
    return [
        AbilitySpec("keyword", [], keyword={"name": "enchant", "quality": "artifact", "controller": "you"},
                    raw_text="enchant artifact you control"),
        AbilitySpec(
            "triggered",
            [
                EffectSpec("copy_permanent", {"target_kind": "attached_permanent"}),
                EffectSpec("win_game", {}, condition={
                    "kind": "control_same_name_at_least", "card_type": "artifact",
                    "min": _SAME_NAME_ARTIFACTS_FOR_THE_WIN,
                }),
            ],
            trigger={"event": EventType.STEP_BEGIN, "filter": {"step": "upkeep"}, "phase_relation": "you"},
        ),
    ]


register("Mechanized Production", _mechanized_production)
