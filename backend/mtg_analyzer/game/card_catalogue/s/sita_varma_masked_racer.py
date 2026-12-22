from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _sita_varma_masked_racer() -> list[AbilitySpec]:
    """Exhaust — {X}{G}{G}{U}: Put X +1/+1 counters on Sita Varma. Then you may have the base power and toughness of
    each other creature you control become equal to Sita Varma's power until end of turn. (Activate each exhaust ability
    only once.)

    PAR-342. Exhaust is the once-per-game restriction (RULE 702.177a, `activate_only_once_marker`). The counters go on
    first; the "you may" is an `optional` asked as the ability resolves, whose body measures Sita Varma's power once
    (RULE 608.2h) and sets it as a layer-7b `pt_set` for both power and toughness (RULE 613.4b) on the group of other
    creatures you control, locked as it resolves (RULE 611.2c), until end of turn.
    """
    return [
        AbilitySpec("activated", [
            EffectSpec("add_counters", {"count": "x", "kind": "+1/+1", "target_kind": None}),
            EffectSpec("optional", {"effects": [{"type": "bind", "params": {
                "name": "becomes_p",
                "amount": {"kind": "characteristic", "characteristic": "power", "of": "source"},
                "effects": [{"type": "grant_until", "params": {
                    "duration": "end_of_turn", "target_kind": None, "lock_group": True,
                    "static": {"type": "pt_set", "params": {
                        "power": "$becomes_p", "toughness": "$becomes_p",
                        "affects": {"zone": "battlefield", "of": "you",
                                    "filter": {"card_type": "creature", "not_reference": True}}}}}}],
            }}]}),
            EffectSpec("activate_only_once_marker", {}),
        ], cost={"mana": "{X}{G}{G}{U}"}),
    ]


register("Sita Varma, Masked Racer", _sita_varma_masked_racer)
