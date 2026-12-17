from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


# --- cEDH lists batch: RULE 115.4 "change the target" -----------------------
#
# New primitive: `ChangeTargetEffect`/`RulesEngine.change_target` (RULE
# 115.4/601.2c) — a genuine retarget of an *existing* stack item, not the
# already-shipped "choose new targets for a freshly-made copy" (RULE
# 707.10c). Scoped to a spell with exactly one existing target (see
# `ChangeTargetEffect`'s own docstring); both real cards below only ever
# retarget a single-target spell.


def _misdirection() -> list[AbilitySpec]:
    """You may exile a blue card from your hand rather than pay this
    spell's mana cost.
    Change the target of target spell with a single target.

    BUG-109: the alternative cost (RULE 118.9) is the Force of Will shape, `alt_cost` carried by its own effect-less
    spec (`exile_hand_card_color` "U", no life payment); it used to be dropped. The retarget itself is the
    `change_target` primitive above, mandatory (no "may") per the printed text.
    """
    return [
        AbilitySpec(
            "spell_effect",
            [EffectSpec("change_target", {"single_target": True})],
        ),
        AbilitySpec("spell_effect", [], alt_cost={"exile_hand_card_color": "U"}),
    ]


register("Misdirection", _misdirection)
