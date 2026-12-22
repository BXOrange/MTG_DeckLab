from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

_YOUR_MAIN_PHASE = {"kind": "your_main_phase"}


def _overpowering_attack() -> list[AbilitySpec]:
    """Freerunning {2}{R} (You may cast this spell for its freerunning cost if you dealt combat damage to a player this turn with an Assassin or commander.)
    Untap all creatures you control that attacked this turn. If it's your main phase, there is an additional combat phase after this phase, followed by an additional main phase.

    PAR-353 batch 1. Freerunning is the keyword catalogue's (RULE 702.173a alternative cost with its turn-history gate).
    The untap is the mass `tap` (``untap``) over your creatures that attacked this turn (RULE 508.1: the
    ``attacked_this_turn`` flag survives until the next untap step); the extra phases are `extra_combat_phase`
    queued ``after_current_phase`` with ``main_phase_too`` (RULE 500.8 / 505.1), gated by the effect-level
    ``your_main_phase`` condition because the spell can resolve outside a main phase (a free cast during combat).
    """
    return [
        AbilitySpec("spell_effect", [
            EffectSpec("tap", {"selector": {"zone": "battlefield", "of": "you", "filter": {
                "card_type": "creature", "attacked_this_turn": True}}, "untap": True}),
            EffectSpec("extra_combat_phase", {"after_current_phase": True, "main_phase_too": True},
                       condition=dict(_YOUR_MAIN_PHASE)),
        ]),
    ]


register("Overpowering Attack", _overpowering_attack)
