from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _aurelia_exemplar_of_justice() -> list[AbilitySpec]:
    """Flying
    Mentor
    At the beginning of combat on your turn, choose up to one target creature you control. Until end of turn, that
    creature gets +2/+0, gains trample if it's red, and gains vigilance if it's white.

    — Flying and mentor are keywords. RULE 608.2b: the colour is read as the trigger resolves (`if_else` over
    ``is_color`` of the chosen creature, the same condition "destroy target creature if it's white" uses), so a
    creature that stopped being red or white gets no trample or vigilance; the +2/+0 is unconditional. The three
    effects share the one chosen creature (``previous_subject``).
    """
    return [
        AbilitySpec("triggered", [
            EffectSpec("choose_targets", {"kinds": ["creature_you_control"], "optional": True}),
            EffectSpec("pump", {"power": 2, "toughness": 0, "previous_subject": True}),
            EffectSpec("if_else", {
                "condition": {"kind": "is_color", "color": "R", "of": "previous_target"},
                "then": [{"type": "pump", "params": {"keywords": ["trample"], "previous_subject": True}}],
                "else": [],
            }),
            EffectSpec("if_else", {
                "condition": {"kind": "is_color", "color": "W", "of": "previous_target"},
                "then": [{"type": "pump", "params": {"keywords": ["vigilance"], "previous_subject": True}}],
                "else": [],
            }),
        ], trigger={"event": "STEP_BEGIN", "filter": {"step": "begin_combat"}, "phase_relation": "you"}),
    ]


register("Aurelia, Exemplar of Justice", _aurelia_exemplar_of_justice)
