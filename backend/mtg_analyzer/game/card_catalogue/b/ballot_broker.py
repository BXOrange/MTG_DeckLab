from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _ballot_broker() -> list[AbilitySpec]:
    """While voting, you may vote an additional time. (The votes can be for different choices or for the same choice.)

    — MEC-194. The `extra_vote` static with ``optional`` (RULE 701.38d): `voting.extra_vote_slots` offers its controller
    one more, declinable ballot in the same sweep as their first (which they must cast); cumulative per source."""
    return [AbilitySpec("static", [EffectSpec("extra_vote", {"count": 1, "optional": True})])]


register("Ballot Broker", _ballot_broker)
