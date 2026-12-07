
from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register
from . import sin_spira_s_punishment_runtime  # noqa: F401  (registers this card's runtime effect type)


def _sin_spira_s_punishment() -> list[AbilitySpec]:
    "Flying\nWhenever Sin enters or attacks, exile a permanent card from your graveyard at random, then create a tapped token that's a copy of that card. If the exiled card is a land card, repeat this process."
    return [
        AbilitySpec(
            'triggered',
            [EffectSpec('random_graveyard_exile_copy_loop', {})],
            trigger={"event": [EventType.ENTERS_BATTLEFIELD, EventType.ATTACKS], "condition": {'subject': 'self'}},
            raw_text="whenever ~ enters or attacks, exile a permanent card from your graveyard at random, then create a tapped token that's a copy of that card. if the exiled card is a land card, repeat this process.",
        ),
    ]


register("Sin, Spira's Punishment", _sin_spira_s_punishment)
