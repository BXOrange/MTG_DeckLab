from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _shadow_of_the_second_sun() -> list[AbilitySpec]:
    """Enchant player
    At the beginning of each of enchanted player's postcombat main phases, there is an additional beginning phase
    after this phase.

    -- PAR-342. "Enchant player" is the Aura's cast-time keyword. The trigger is Sphinx of the Second Sun's
    `additional_beginning_phase` (RULE 500.8) on the ``main2`` step-begin, gated like Tenuous Truce's "enchanted
    player's" step head (``phase_relation: "enchanted_player"``: the Aura's host, a player id in ``attached_to``,
    must be the active player). Official rulings 2024-06-07: the added phase is a full beginning phase of that
    turn after the postcombat main phase, and an extra postcombat main phase triggers it again.
    """
    return [
        AbilitySpec(
            "triggered", [EffectSpec("additional_beginning_phase", {})],
            trigger={"event": EventType.STEP_BEGIN, "filter": {"step": "main2"}, "phase_relation": "enchanted_player"},
            raw_text="at the beginning of each of enchanted player's postcombat main phases, there is an additional "
                     "beginning phase after this phase.",
        ),
    ]


register("Shadow of the Second Sun", _shadow_of_the_second_sun)
