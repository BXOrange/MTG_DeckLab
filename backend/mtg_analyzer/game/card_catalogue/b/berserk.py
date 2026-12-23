from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _berserk() -> list[AbilitySpec]:
    """Cast this spell only before the combat damage step.
    Target creature gains trample and gets +X/+0 until end of turn, where X is its power. At the beginning of the next
    end step, destroy that creature if it attacked this turn.

    PAR-353 batch 7. RULE 601.3: the timing line is a ``cast_condition`` (the shared ``before_step`` condition, strictly
    earlier than the combat damage step in the turn, so main phases, the beginning of combat and every combat step up to
    and including first-strike damage qualify). The pump is one ``self_multiplier: 2`` on power: each recipient gets
    +power, read as the spell resolves (RULE 608.2h, so the +X is fixed then even if power changes later). The
    "if it attacked this turn" check is made when the delayed trigger resolves (ruling 2026-03-20: it is still destroyed
    if it stopped being a creature), against the captured creature's own ``attacked_this_turn`` flag.
    """
    return [
        AbilitySpec("spell_effect", [], cast_condition={"kind": "before_step", "step": "combat_damage"}),
        AbilitySpec("spell_effect", [EffectSpec("seq", {"effects": [
            {"type": "pump", "params": {"target_kind": "creature", "keywords": ["trample"],
                                         "self_multiplier": 2, "self_multiplier_stat": "power"}},
            {"type": "create_delayed_trigger", "params": {
                "step": "end", "scope": "any", "capture": "previous_targets",
                "description": "Berserk: Kreatur zerstören, wenn sie angegriffen hat",
                "effects": [{"type": "destroy", "params": {"target_kind": "creature"},
                             "condition": {"kind": "source_attacked_this_turn", "of": "target"}}],
            }},
        ]})]),
    ]


register("Berserk", _berserk)
