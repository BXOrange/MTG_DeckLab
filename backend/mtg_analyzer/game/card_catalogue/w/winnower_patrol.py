from __future__ import annotations

from ...card_registry.core import register
from .._shared.kinship import kinship_ability


def _winnower_patrol():
    """Kinship: at the beginning of your upkeep, you may look at the top card of your library. If it shares a creature type with this creature, you may reveal it. If you do, put a +1/+1 counter on ~.

    MEC-202. RULE 207.2c (ability word): the shared kinship trigger is `_shared/kinship.py` (private look, live source
    types with Changeling, optional reveal; the card stays on top); the payoff is the same spec the parser claims for this sentence.
    """
    return kinship_ability("put a +1/+1 counter on ~.", [{'type': 'add_counters', 'params': {'count': 1, 'kind': '+1/+1'}}])


register("Winnower Patrol", _winnower_patrol)
