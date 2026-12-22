from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: "that creature": the creature the for-each loop is on.
_THAT_CREATURE = "iteration"


def _sovereign_okinec_ahau() -> list[AbilitySpec]:
    """Ward {2}
    Whenever Sovereign Okinec Ahau attacks, for each creature you control with power greater than that creature's base power, put a number of +1/+1 counters on that creature equal to the difference.

    — PAR-353 batch 5. Ward is the keyword's. The attack trigger is one `for_each` over the creatures you control (RULE 608.2c:
    the group is fixed as the ability resolves); each iteration puts `power - base power` +1/+1 counters on that creature. The
    amount is measured per creature (RULE 608.2h) and floored at 0, which is exactly "with power greater than its base
    power": a creature at or below its base power gets none. Base power (RULE 208.3) excludes counters and pump effects.
    """
    difference = {"kind": "characteristic", "characteristic": "power", "of": _THAT_CREATURE,
                  "minus": {"kind": "characteristic", "characteristic": "base_power", "of": _THAT_CREATURE},
                  "minimum": 0}
    return [
        AbilitySpec("keyword", [], keyword={"name": "ward", "cost": "{2}"}),
        AbilitySpec(
            "triggered",
            [EffectSpec("for_each", {
                "over": {"selector": {"zone": "battlefield", "of": "you", "filter": {"card_type": "creature"}}},
                "effects": [{"type": "add_counters", "params": {
                    "kind": "+1/+1", "target_kind": "creature", "amount": difference}}],
            })],
            trigger={"event": EventType.ATTACKS, "condition": {"subject": "self"}},
            raw_text="whenever ~ attacks, for each creature you control with power greater than that creature's base "
                     "power, put a number of +1/+1 counters on that creature equal to the difference.",
        ),
    ]


register("Sovereign Okinec Ahau", _sovereign_okinec_ahau)
