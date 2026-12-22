from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: "Destroy target creature if it has mana value 2 or less."
_BASE_MAX_MANA_VALUE = 2
#: "Revolt — Destroy that creature if it has mana value 4 or less instead if a permanent left the battlefield under your
#: control this turn."
_REVOLT_MAX_MANA_VALUE = 4


def _fatal_push() -> list[AbilitySpec]:
    """Destroy target creature if it has mana value 2 or less.
    Revolt — Destroy that creature if it has mana value 4 or less instead if a permanent left the battlefield under
    your control this turn.

    PAR-353: the target is any creature (RULE 601.2c); the mana-value test is not part of targeting, it is read as the
    spell resolves (RULE 608.2b / 608.2c), against the creature's current mana value. One `destroy` whose condition is
    "mana value <= 2, or (revolt and mana value <= 4)": the revolt read is the existing
    `permanent_left_battlefield_this_turn` (RULE 603.4-style turn history, controller-scoped) and the "instead" replaces
    only the threshold, so a creature of mana value 2 or less dies either way.
    """
    return [
        AbilitySpec("spell_effect", [EffectSpec(
            "destroy", {"target_kind": "creature"},
            condition={"kind": "any", "conditions": [
                {"kind": "mana_value", "of": "target", "max": _BASE_MAX_MANA_VALUE},
                {"kind": "all", "conditions": [
                    {"kind": "permanent_left_battlefield_this_turn"},
                    {"kind": "mana_value", "of": "target", "max": _REVOLT_MAX_MANA_VALUE},
                ]},
            ]},
        )]),
    ]


register("Fatal Push", _fatal_push)
