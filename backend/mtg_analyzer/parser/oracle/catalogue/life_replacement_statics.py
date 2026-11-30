"""Standing opponent life-change replacements (PAR-294, RULE 119.3, 614.1, 616.1).

"If an opponent would gain life, that player loses that much life instead" (Plague Drone, Tainted Remedy) and "if an
opponent would lose life during your turn, they lose twice that much life instead" (Bloodletter of Aclazotz) become an
``opponent_life_change`` replacement (`game/effects/replacements.py`). Anything else returns ``None`` (fail-closed).
Pure -- no ``game/`` imports (parser security boundary).
"""

from __future__ import annotations

import re
from typing import Optional

from ..spec import EffectSpec

_GAIN_TO_LOSS_RE = re.compile(
    r"if an opponent would gain life, that player loses that much life instead", re.IGNORECASE,
)
_LOSS_TWICE_RE = re.compile(
    r"if an opponent would lose life(?P<turn> during your turn)?, they lose twice that much life instead", re.IGNORECASE,
)


def opponent_life_change_specs(text: str) -> Optional[list[EffectSpec]]:
    """Specs for a standing opponent life gain/loss replacement (final period already stripped), else ``None``."""
    if _GAIN_TO_LOSS_RE.fullmatch(text):
        return [EffectSpec("opponent_life_change", {"event": "gain"})]
    m = _LOSS_TWICE_RE.fullmatch(text)
    if m is not None:
        return [EffectSpec("opponent_life_change", {"event": "loss", "during_your_turn": bool(m.group("turn"))})]
    return None
