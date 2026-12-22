from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _the_valeyard() -> list[AbilitySpec]:
    """If an opponent would face a villainous choice, they face that choice an additional time. (They can make the same
    or different choices.)
    While voting, you may vote an additional time. (The votes can be for different choices or for the same choice.)

    — MEC-194. The first line is the `extra_villainous_choice` static (RULE 701.55c: the whole process again, one at a
    time, read by `_request_villainous_choice`); the second the optional `extra_vote` static (RULE 701.38d)."""
    return [
        AbilitySpec("static", [EffectSpec("extra_villainous_choice", {})]),
        AbilitySpec("static", [EffectSpec("extra_vote", {"count": 1, "optional": True})]),
    ]


register("The Valeyard", _the_valeyard)
