from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: "put a +1/+1 counter ... two +1/+1 counters instead" for a Vampire host.
_COUNTERS = 1
_COUNTERS_FOR_VAMPIRE = 2


def _blade_of_the_bloodchief() -> list[AbilitySpec]:
    """Whenever a creature dies, put a +1/+1 counter on equipped creature. If equipped creature is a Vampire, put two
    +1/+1 counters on it instead.
    Equip {1}

    PAR-353 batch 8. Equip is the keyword catalogue's. The trigger fires for any creature that dies (RULE 700.4,
    ``subject: group`` of any controller, the equipment itself is not a creature) and resolves as an `if_else`
    (RULE 608.2c, a single replacement-style choice of amount): the host's Vampire subtype (RULE 205.3, checked on
    resolution, the host as it is then) selects two counters, else one. An unattached Blade has no host and puts none.
    """
    return [
        AbilitySpec(
            "triggered",
            [EffectSpec("if_else", {
                "condition": {"kind": "is_subtype", "subtype": "Vampire", "of": "attached"},
                "then": [{"type": "add_counters", "params": {
                    "count": _COUNTERS_FOR_VAMPIRE, "target_kind": "attached_permanent"}}],
                "else": [{"type": "add_counters", "params": {"count": _COUNTERS, "target_kind": "attached_permanent"}}],
            })],
            trigger={"event": EventType.DIES, "condition": {"subject": "group", "controller": "any", "type": "creature"}},
        ),
    ]


register("Blade of the Bloodchief", _blade_of_the_bloodchief)
