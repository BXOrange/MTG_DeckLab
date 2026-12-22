
from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _sire_of_stagnation() -> list[AbilitySpec]:
    """Devoid (This card has no color.)
    Whenever a land an opponent controls enters, that player exiles the top two cards of their library and you draw two
    cards.

    PAR-353: the parser's own claimed spec (the entering land's controller is the ``trigger_player`` whose library is
    exiled from, RULE 608.2h; the draw is the Sire's controller's); Devoid is a keyword the catalogue ignores."""
    return [
        AbilitySpec(
            'triggered',
            [EffectSpec('exile_top_of_library', {"face_down": False, "player": {'of': 'trigger_player', 'as': 'self'}, "count": 2, "position": 'top'}), EffectSpec('draw', {"count": 2})],
            trigger={"event": EventType.ENTERS_BATTLEFIELD, "condition": {'subject': 'group', 'controller': 'not_you', 'other': False, 'type': 'land'}},
            raw_text='whenever a land an opponent controls enters, that player exiles the top 2 cards of their library and you draw 2 cards.',
        ),
    ]


register('Sire of Stagnation', _sire_of_stagnation)
