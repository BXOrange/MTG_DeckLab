from __future__ import annotations

from ...card_registry.core import register
from .._shared.kinship import kinship_ability


def _wolf_skull_shaman():
    """Kinship: at the beginning of your upkeep, you may look at the top card of your library. If it shares a creature type with this creature, you may reveal it. If you do, create a 2/2 green wolf creature token.

    MEC-202. RULE 207.2c (ability word): the shared kinship trigger is `_shared/kinship.py` (private look, live source
    types with Changeling, optional reveal; the card stays on top); the payoff is the same spec the parser claims for this sentence.
    """
    return kinship_ability("create a 2/2 green wolf creature token.", [{'type': 'create_token', 'params': {'count': 1, 'power': 2, 'toughness': 2, 'colors': ['G'], 'subtypes': ['Wolf'], 'keywords': [], 'token_name': 'Wolf'}}])


register("Wolf-Skull Shaman", _wolf_skull_shaman)
