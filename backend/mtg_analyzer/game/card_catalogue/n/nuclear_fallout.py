from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _nuclear_fallout() -> list[AbilitySpec]:
    """Each creature gets twice -X/-X until end of turn. Each player gets X rad counters.

    -- PAR-342. A `bind` measures the spell's announced X (RULE 107.3f) once, doubled and negated by ``multiply: -2``
    (RULE 107.1b: "twice -X" is -2X), into one group `pump` over every creature (all of them get it at the same time,
    RULE 613.4c), the Mutilate shape. The second sentence is the parser's own `add_player_counters`: each player gets
    X rad counters (RULE 122.1; they trigger in the precombat main phase of that player, per the official rulings).
    """
    return [AbilitySpec("spell_effect", [
        EffectSpec("bind", {
            "name": "n",
            "amount": {"kind": "x_paid", "of": "source", "multiply": -2},
            "effects": [{"type": "pump", "params": {
                "power": "$n", "toughness": "$n",
                "selector": {"zone": "battlefield", "of": "any", "filter": {"card_type": "creature"}}}}],
        }),
        EffectSpec("add_player_counters", {"amount": "x", "kind": "rad", "selector": "each_player"}),
    ], raw_text="each creature gets twice -x/-x until end of turn. each player gets x rad counters.")]


register("Nuclear Fallout", _nuclear_fallout)
