"""One-shot "the next time you would draw a card this turn, <body> instead" (PAR-294).

RULE 614.1a: parks a turn-scoped replacement of the controller's next draw (Words of Wilding/Worship/Waste/Wind). The
standing "if you would draw a card, ..." line is a static replacement and lives in
`catalogue.draw_replacement_statics`; this row only builds the effect form an ability's resolution installs.
"""

from __future__ import annotations

from ..draw_replacement_statics import next_draw_instead_specs
from .shared import EffectHandler, compile_clause

_NEXT_DRAW_RE = compile_clause(r"the next time you would draw a card this turn, .+")

ROWS: list[EffectHandler] = [
    EffectHandler("next_draw_replacement", _NEXT_DRAW_RE, lambda m: next_draw_instead_specs(m.group(0))),
]
