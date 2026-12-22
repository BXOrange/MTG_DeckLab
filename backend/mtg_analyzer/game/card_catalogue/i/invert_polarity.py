from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _invert_polarity() -> list[AbilitySpec]:
    """Choose target spell, then flip a coin. If you win the flip, gain control of that spell and you may choose new targets for it. If you lose the flip, counter that spell.

    PAR-353. RULE 115.1/601.2c: the spell is the one target, announced by the flip itself (`coin_flip`'s ``target_kind``)
    and handed to whichever branch runs. RULE 705.1: the flip happens on resolution. Win: `gain_control_of_spell`
    (RULE 608.2m, the spell stays on the stack under the new controller), whose optional retarget is only offered
    after the flip is won (official ruling 2024-06-07). Lose: `counter` (RULE 701.5). Any spell is a legal target.
    """
    return [AbilitySpec("spell_effect", [EffectSpec("coin_flip", {
        "target_kind": "spell",
        "win_effects": [{"type": "gain_control_of_spell", "params": {}}],
        "lose_effects": [{"type": "counter", "params": {}}],
    })])]


register('Invert Polarity', _invert_polarity)
