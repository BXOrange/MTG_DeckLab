
from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register
from . import lamplight_phoenix_runtime  # noqa: F401  (registers this card's runtime effect type)


def _lamplight_phoenix() -> list[AbilitySpec]:
    'Flying\nWhen this creature dies, you may exile it and collect evidence 4. If you do, return this card to the battlefield tapped. (To collect evidence 4, exile cards with total mana value 4 or greater from your graveyard.)'
    return [
        AbilitySpec(
            'triggered',
            [EffectSpec('exile_self_collect_evidence_return', {"amount": 4, "tapped": True})],
            trigger={"event": EventType.DIES, "condition": {'subject': 'self'}},
            optional=True,
            raw_text='when ~ dies, you may exile it and collect evidence 4. if you do, return this card to the battlefield tapped.',
        ),
    ]


register('Lamplight Phoenix', _lamplight_phoenix)
