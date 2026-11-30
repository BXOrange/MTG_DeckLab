"""One-shot "the next time you would lose the game this turn, instead ..." (PAR-294).

RULE 614.1a / 104.3: parks a turn-scoped replacement of the controller's next player-loss event (Stunning Reversal,
Nira, Hellkite Duelist). The standing "if you would lose the game, instead ..." line is a static replacement and lives
in `catalogue.loss_replacement_statics`; this row only builds the effect form that an ability's resolution installs.
"""

from __future__ import annotations

from ..loss_replacement_statics import next_loss_instead_specs
from .shared import EffectHandler, compile_clause

_NEXT_LOSS_RE = compile_clause(r"the next time you would lose the game this turn, instead .+")

ROWS: list[EffectHandler] = [
    EffectHandler("next_loss_replacement", _NEXT_LOSS_RE, lambda m: next_loss_instead_specs(m.group(0))),
]
