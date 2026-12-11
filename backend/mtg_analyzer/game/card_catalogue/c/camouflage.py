from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _camouflage() -> list[AbilitySpec]:
    """Cast this spell only during your declare attackers step.
    This turn, instead of declaring blockers, each defending player chooses any number of creatures they control and divides
    them into a number of piles equal to the number of attacking creatures for whom that player is the defending player.
    Creatures those players control that can block additional creatures may likewise be put into additional piles. Assign
    each pile to a different one of those attacking creatures at random. Each creature in a pile that can block the creature
    that pile is assigned to does so. (Piles can be empty.)

    `block_by_piles_this_turn` switches the step: `declare_blockers` is refused and `declare_block_piles` (offered in
    `legal_actions`, answered by bots with empty piles) builds the piles, assigns them with the seeded RNG and applies the
    blocks that are legal (PAR-330)."""
    return [
        AbilitySpec(
            "spell_effect", [EffectSpec("block_by_piles_this_turn", {})],
            cast_timing_restriction={"step": "declare_attackers", "your_turn": True},
        ),
    ]


register("Camouflage", _camouflage)
