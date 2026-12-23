from __future__ import annotations

from ...card_registry.core import register
from .._shared.kinship import kinship_ability


def _wandering_graybeard():
    """Kinship: at the beginning of your upkeep, you may look at the top card of your library. If it shares a creature type with this creature, you may reveal it. If you do, you gain 4 life.

    MEC-202. RULE 207.2c (ability word): the shared kinship trigger is `_shared/kinship.py` (private look, live source
    types with Changeling, optional reveal; the card stays on top); the payoff is the same spec the parser claims for this sentence.
    """
    return kinship_ability("you gain 4 life.", [{'type': 'gain_life', 'params': {'amount': 4}}])


register("Wandering Graybeard", _wandering_graybeard)
