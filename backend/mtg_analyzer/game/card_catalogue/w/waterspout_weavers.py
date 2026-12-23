from __future__ import annotations

from ...card_registry.core import register
from .._shared.kinship import kinship_ability


def _waterspout_weavers():
    """Kinship: at the beginning of your upkeep, you may look at the top card of your library. If it shares a creature type with this creature, you may reveal it. If you do, each creature you control gains flying until end of turn.

    MEC-202. RULE 207.2c (ability word): the shared kinship trigger is `_shared/kinship.py` (private look, live source
    types with Changeling, optional reveal; the card stays on top); the payoff is the same spec the parser claims for this sentence.
    """
    return kinship_ability("each creature you control gains flying until end of turn.", [{'type': 'pump', 'params': {'keywords': ['flying'], 'selector': {'zone': 'battlefield', 'of': 'you', 'filter': {'card_type': 'creature'}}}}])


register("Waterspout Weavers", _waterspout_weavers)
