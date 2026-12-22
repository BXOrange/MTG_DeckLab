
from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


#: The printed power threshold of "creatures you control with power 4 or greater".
BIG_POWER = 4


def _the_earth_king() -> list[AbilitySpec]:
    """When The Earth King enters, create a 4/4 green Bear creature token.
    Whenever one or more creatures you control with power 4 or greater attack, search your library for up to that many basic land cards, put them onto the battlefield tapped, then shuffle.

    PAR-353. The ETB is the parser's own claim. RULE 508.1 / 603.2: the trigger counts the power-4+ attackers when it
    triggers (`attackers_declared`, captured by `trigger_quantities.capture_attackers`), so the count holds even if
    some no longer attack or no longer have power 4 when it resolves (official ruling 2025-10-02). The search is an
    "up to" (`optional`) count of basic lands onto the battlefield tapped, then the library is shuffled (RULE 701.23).
    """
    return [
        AbilitySpec(
            'triggered',
            [EffectSpec('create_token', {"count": 1, "power": 4, "toughness": 4, "colors": ['G'], "subtypes": ['Bear'], "keywords": [], "token_name": 'Bear'})],
            trigger={"event": EventType.ENTERS_BATTLEFIELD, "condition": {'subject': 'self'}},
            raw_text='when ~ enters, create a 4/4 green bear creature token.',
        ),
        AbilitySpec(
            'triggered',
            [EffectSpec('bind', {"name": "big_attackers", "amount": {"kind": "attackers_declared"}, "effects": [
                {"type": "search", "params": {
                    "criteria": {"basic": True, "type": "Land"}, "destination": "battlefield_tapped",
                    "count": "$big_attackers", "optional": True}},
            ]})],
            trigger={"event": EventType.ATTACKERS_DECLARED, "condition": {"subject": "you"},
                     "attackers_declared": {"filter": {"min_power": BIG_POWER, "card_type": "creature"}, "min": 1}},
            raw_text='whenever 1 or more creatures you control with power 4 or greater attack, search your library for '
                     'up to that many basic land cards, put them onto the battlefield tapped, then shuffle.',
        ),
    ]


register('The Earth King', _the_earth_king)
