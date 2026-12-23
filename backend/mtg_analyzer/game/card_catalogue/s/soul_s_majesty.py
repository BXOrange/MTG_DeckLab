from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _soul_s_majesty() -> list[AbilitySpec]:
    """Draw cards equal to the power of target creature you control.

    PAR-353 batch 7. RULE 115 / 601.2c: `choose_targets` announces the creature as the spell is cast; RULE 608.2h: the
    count is that creature's power as it resolves (the ``characteristic`` operand read off ``previous_subject``, whose
    last-known information is used if it left the battlefield, and it is an illegal target -> the spell does not
    resolve at all when it is the only target, RULE 608.2b).
    """
    return [AbilitySpec("spell_effect", [EffectSpec("seq", {"effects": [
        {"type": "choose_targets", "params": {"kinds": ["creature_you_control"]}},
        {"type": "draw", "params": {"count": {"kind": "characteristic", "characteristic": "power",
                                               "of": "previous_subject", "minimum": 0}}},
    ]})])]


register("Soul's Majesty", _soul_s_majesty)
