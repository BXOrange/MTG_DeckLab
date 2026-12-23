from __future__ import annotations

from ...card_registry.core import register
from .._shared.kinship import kinship_ability


def _mudbutton_clanger():
    """Kinship: at the beginning of your upkeep, you may look at the top card of your library. If it shares a creature type with this creature, you may reveal it. If you do, ~ gets +1/+1 until end of turn.

    MEC-202. RULE 207.2c (ability word): the shared kinship trigger is `_shared/kinship.py` (private look, live source
    types with Changeling, optional reveal; the card stays on top); the payoff is the same spec the parser claims for this sentence.
    """
    return kinship_ability("~ gets +1/+1 until end of turn.", [{'type': 'pump', 'params': {'power': 1, 'toughness': 1}}])


register("Mudbutton Clanger", _mudbutton_clanger)
