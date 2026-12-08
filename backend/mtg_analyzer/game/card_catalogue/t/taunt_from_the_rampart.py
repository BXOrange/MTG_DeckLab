from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: "Creatures your opponents control" as a group (RULE 611.2c: captured once as the spell resolves).
_OPPONENT_CREATURES = {"zone": "battlefield", "of": "opponents", "filter": {"card_type": "creature"}}


def _taunt_from_the_rampart() -> list[AbilitySpec]:
    """Goad all creatures your opponents control. Until your next turn, those creatures can't block. (Until your next turn, those creatures attack each combat if able and attack a player other than you if able.)

    Goad is Fast Forward's mass `goad`. The rider is a `grant_until` with ``lock_group`` (RULE 611.2c: only the creatures
    that were opposing creatures when this resolved) granting the synthetic ``cant_block`` flag until your next turn
    (RULE 611.2b), the duration the goad itself carries.
    """
    return [
        AbilitySpec("spell_effect", [
            EffectSpec("goad", {"selector": dict(_OPPONENT_CREATURES)}),
            EffectSpec("grant_until", {
                "duration": "your_next_turn", "target_kind": None, "lock_group": True,
                "static": {"type": "grant_keyword", "params": {
                    "affects": dict(_OPPONENT_CREATURES), "keywords": ["cant_block"]}},
            }),
        ]),
    ]


register("Taunt from the Rampart", _taunt_from_the_rampart)
