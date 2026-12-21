from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _nazg_l() -> list[AbilitySpec]:
    """Deathtouch
    When this creature enters, the Ring tempts you.
    Whenever the Ring tempts you, put a +1/+1 counter on each Wraith you control.
    A deck can have up to nine cards named Nazgûl.

    The deck-construction line (RULE 100.2a) is a deckbuilding rule, inert in game; the two triggers are the parser's own claims.
    """
    return [
        AbilitySpec(
            'triggered',
            [EffectSpec('the_ring_tempts_you', {})],
            trigger={"event": EventType.ENTERS_BATTLEFIELD, "condition": {'subject': 'self'}},
            raw_text='when ~ enters, the ring tempts you.',
        ),
        AbilitySpec(
            'triggered',
            [EffectSpec('add_counters', {"count": 1, "kind": '+1/+1', "group": {'zone': 'battlefield', 'of': 'you', 'filter': {'subtype': 'wraith'}}})],
            trigger={"event": EventType.RING_TEMPTED, "condition": {'subject': 'you'}},
            raw_text='whenever the ring tempts you, put a +1/+1 counter on each wraith you control.',
        ),
    ]


register('Nazgûl', _nazg_l)
