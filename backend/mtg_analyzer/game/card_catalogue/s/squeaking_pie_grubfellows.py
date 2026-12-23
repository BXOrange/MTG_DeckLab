from __future__ import annotations

from ...card_registry.core import register
from .._shared.kinship import kinship_ability


def _squeaking_pie_grubfellows():
    """Kinship: at the beginning of your upkeep, you may look at the top card of your library. If it shares a creature type with this creature, you may reveal it. If you do, each opponent discards a card.

    MEC-202. RULE 207.2c (ability word): the shared kinship trigger is `_shared/kinship.py` (private look, live source
    types with Changeling, optional reveal; the card stays on top); the payoff is the same spec the parser claims for this sentence.
    """
    return kinship_ability("each opponent discards a card.", [{'type': 'discard', 'params': {'count': 1, 'scope': 'each_opponent'}}])


register("Squeaking Pie Grubfellows", _squeaking_pie_grubfellows)
