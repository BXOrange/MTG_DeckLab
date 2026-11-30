"""Resolving "until end of turn, damage that would reduce your life total to less than N reduces it to N instead" (PAR-294).

RULE 614.1a: Angel of Grace's enters trigger parks the turn-scoped floor (`RulesEngine.cap_damage_life_floor`). The standing
line is a static replacement in `catalogue.life_replacement_statics`.
"""

from __future__ import annotations

from ..life_replacement_statics import damage_life_floor_specs
from .shared import EffectHandler, compile_clause

_UNTIL_FLOOR_RE = compile_clause(r"until end of turn, damage that would reduce your life total to less than \d+ reduces it to \d+ instead")

ROWS: list[EffectHandler] = [
    EffectHandler("damage_life_floor", _UNTIL_FLOOR_RE, lambda m: damage_life_floor_specs(m.group(0), until_end_of_turn=True)),
]
