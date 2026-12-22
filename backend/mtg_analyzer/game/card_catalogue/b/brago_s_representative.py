from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _brago_s_representative() -> list[AbilitySpec]:
    """While voting, you get an additional vote. (The votes can be for different choices or for the same choice.)

    — MEC-194. The `extra_vote` static, mandatory (RULE 701.38d): `voting.extra_vote_slots` gives its controller one more
    ballot in the same sweep as their first; cumulative per source."""
    return [AbilitySpec("static", [EffectSpec("extra_vote", {"count": 1})])]


register("Brago's Representative", _brago_s_representative)
