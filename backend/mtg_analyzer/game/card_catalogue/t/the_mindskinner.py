from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _the_mindskinner() -> list[AbilitySpec]:
    """The Mindskinner can't be blocked.
    If a source you control would deal damage to an opponent, prevent that damage and each opponent mills that many cards.

    PAR-353 batch 1. "Can't be blocked" is the keyword catalogue's. The replacement is a standing `prevent_damage`
    (RULE 615) scoped to damage dealt to an opponent of the controller by a source the controller controls, whose
    ``mill`` rider mills each opponent (all of them, not only the one hit) by the amount actually prevented
    (RULE 615.1: a prevented amount of 0 mills nothing). Planeswalkers/battles an opponent controls are not
    "an opponent" and are not covered.
    """
    return [
        AbilitySpec("replacement", [EffectSpec("prevent_damage", {
            "to": "opponent_player", "amount": "all", "source_filter": {"controller": "you"},
            "rider": {"kind": "mill", "recipient": "each_opponent"},
        })]),
    ]


register("The Mindskinner", _the_mindskinner)
