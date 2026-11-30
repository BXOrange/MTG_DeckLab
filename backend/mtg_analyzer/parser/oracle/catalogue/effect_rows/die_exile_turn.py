"""Turn-long "if a creature would die this turn, exile it instead" (PAR-294).

RULE 614.1a / 700.4: a spell or ability that resolves installs a replacement of every dying creature in its scope
until end of turn (Flaying Tendrils, Malicious Malfunction/Eclipse, Cry of the Carnarium). The scope is the creature
phrase ("a creature", "a creature an opponent controls", "a creature you control"). The same sentence after a damage
or fight clause that names its own creature is the single-object rider handled by `segmenter.effect_body`.
"""

from __future__ import annotations

from ...spec import EffectSpec
from ..damage_modifier_statics import damage_modifier_specs
from .shared import EffectHandler, compile_clause

_SUBJECT_SCOPE = {"a creature": "any", "a creature an opponent controls": "opponents_control",
                  "a creature you control": "you_control"}

_THIS_TURN_RE = compile_clause(
    r"if (?P<subject>a creature(?: an opponent controls| you control)?) would die this turn, exile it instead")

_DAMAGE_THIS_TURN_RE = compile_clause(r"if .+ would deal .*damage.* this turn, .+ instead")

ROWS: list[EffectHandler] = [
    EffectHandler("die_to_exile_this_turn", _THIS_TURN_RE,
                  lambda m: [EffectSpec("die_to_exile_this_turn", {"subject": _SUBJECT_SCOPE[m.group("subject").lower()]})]),
    # Equal Treatment, Goblin Goliath, Blind Fury: the standing damage-modifier grammar, parked until end of turn.
    EffectHandler("damage_replacement_this_turn", _DAMAGE_THIS_TURN_RE,
                  lambda m: damage_modifier_specs(m.group(0), this_turn=True)),
]
