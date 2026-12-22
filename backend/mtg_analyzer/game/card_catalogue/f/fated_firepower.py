from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _fated_firepower() -> list[AbilitySpec]:
    """Flash
    This enchantment enters with X fire counters on it.
    If a source you control would deal damage to an opponent or a permanent an opponent controls, it deals that much
    damage plus an amount of damage equal to the number of fire counters on this enchantment instead.

    -- PAR-353. Flash and "enters with X fire counters" are the parser's own (entry counters from the announced X,
    RULE 107.3m). The replacement is Torbran's `additional_damage` with no colour filter (any source you control) and
    the bonus read live from this enchantment's fire counters (``amount_from_source_counters``, RULE 122.1) when the
    damage is replaced. The extra damage is part of the same event, so it is dealt by the same source (ruling
    2025-10-02), and a divided damage assignment is modified per recipient after the division (RULE 614.1a).
    """
    return [
        AbilitySpec(
            "replacement",
            [EffectSpec("additional_damage", {
                "your_sources_only": True, "to_opponent_only": True, "amount_from_source_counters": "fire"})],
            raw_text="if a source you control would deal damage to an opponent or a permanent an opponent controls, "
                     "it deals that much damage plus an amount of damage equal to the number of fire counters on ~ "
                     "instead.",
        ),
    ]


register('Fated Firepower', _fated_firepower)
