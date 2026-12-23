from __future__ import annotations

from ...card_registry.core import register
from .._shared.kinship import kinship_ability


def _ink_dissolver():
    """Kinship: at the beginning of your upkeep, you may look at the top card of your library. If it shares a creature type with this creature, you may reveal it. If you do, each opponent mills 3 cards.

    MEC-202. RULE 207.2c (ability word): the shared kinship trigger is `_shared/kinship.py` (private look, live source
    types with Changeling, optional reveal; the card stays on top); the payoff is the same spec the parser claims for this sentence.
    """
    return kinship_ability("each opponent mills 3 cards.", [{'type': 'for_each', 'params': {'over': {'players': 'each_opponent'}, 'effects': [{'type': 'mill', 'params': {'count': 3, 'target_kind': {'pools': [{'object': 'player', 'zone': None, 'honours': ['active_player']}]}}}]}}])


register("Ink Dissolver", _ink_dissolver)
