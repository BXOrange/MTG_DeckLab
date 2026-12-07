from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: Upper bound on the "up to X target creatures" rounds offered at announcement; the real cap is the announced X
#: (`target_count_selector="source_x_paid"`, RULE 601.2b/c), so this only has to exceed any reachable X.
MAX_ANNOUNCED_TARGETS = 100


def _silkguard() -> list[AbilitySpec]:
    """Put a +1/+1 counter on each of up to X target creatures you control.
    Auras, Equipment, and modified creatures you control gain hexproof until
    end of turn.

    Counters: ``target_count_selector="source_x_paid"`` is the announced-X target range ("up to X target creatures",
    optional, 0..X; Icy Blast / Shigeki), and each chosen target gets the default one counter (RULE 122.1).
    Hexproof: one mass ``pump`` over the battlefield, ``of: you``, whose filter is an ``any_of`` union of the Aura
    subtype, the Equipment subtype, and creatures that are ``modified`` (RULE 700.9). It resolves after the
    counters, so a creature just countered is already modified (RULE 608.2c)."""
    return [
        AbilitySpec(
            "spell_effect",
            [
                EffectSpec("add_counters", {
                    "target_kind": "creature_you_control", "kind": "+1/+1",
                    "target_count": MAX_ANNOUNCED_TARGETS, "target_count_selector": "source_x_paid", "optional": True,
                }),
                EffectSpec("pump", {
                    "selector": {"zone": "battlefield", "of": "you", "filter": {"any_of": [
                        {"subtype": "Aura"},
                        {"subtype": "Equipment"},
                        {"card_type": "creature", "modified": True},
                    ]}},
                    "keywords": ["hexproof"],
                }),
            ],
        ),
    ]


register("Silkguard", _silkguard)
