from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _sphinx_of_the_second_sun() -> list[AbilitySpec]:
    """Flying
    At the beginning of each of your postcombat main phases, there is an additional beginning phase after this phase.
    (The beginning phase includes the untap, upkeep, and draw steps.)

    -- PAR-342. RULE 500.8: the same `additional_beginning_phase` request Cyclonus, Cybertronian Fighter queues (it is
    inserted directly after the phase in progress, here the postcombat main phase). The trigger head is the
    ``main2`` step-begin of the controller's own turn (Megatron, Tyrant's "each of your postcombat main phases"); an
    extra postcombat main phase of that turn begins the same step and triggers again.
    """
    return [
        AbilitySpec(
            "triggered", [EffectSpec("additional_beginning_phase", {})],
            trigger={"event": EventType.STEP_BEGIN, "filter": {"step": "main2"}, "phase_relation": "you"},
            raw_text="at the beginning of each of your postcombat main phases, there is an additional beginning "
                     "phase after this phase.",
        ),
    ]


register("Sphinx of the Second Sun", _sphinx_of_the_second_sun)
