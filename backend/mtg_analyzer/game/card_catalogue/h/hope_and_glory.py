from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _hope_and_glory() -> list[AbilitySpec]:
    """Untap two target creatures. Each of them gets +1/+1 until end of turn.

    PAR-342. One RULE 115.1a "two target creatures" `tap` (untap) instruction, then a `pump` on those same targets
    (``previous_subject``), which is "each of them".
    """
    return [
        AbilitySpec("spell_effect", [
            EffectSpec("tap", {"target_kind": "creature", "count": 2, "untap": True}),
            EffectSpec("pump", {"power": 1, "toughness": 1, "previous_subject": True}),
        ]),
    ]


register('Hope and Glory', _hope_and_glory)
