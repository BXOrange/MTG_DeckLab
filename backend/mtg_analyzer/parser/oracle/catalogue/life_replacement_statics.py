"""Standing opponent life-change replacements (PAR-294, RULE 119.3, 614.1, 616.1).

"If an opponent would gain life, that player loses that much life instead" (Plague Drone, Tainted Remedy) and "if an
opponent would lose life during your turn, they lose twice that much life instead" (Bloodletter of Aclazotz) become an
``opponent_life_change`` replacement (`game/effects/replacements.py`); "damage that would reduce your life total to less
than N reduces it to N instead" (Ali from Cairo, Fortune Thief) is a ``damage_life_floor_static``. Anything else returns ``None`` (fail-closed).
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

_LIFE_FLOOR_RE = re.compile(
    r"(?P<until>until end of turn, )?damage that would reduce your life total to less than (?P<n>\d+) reduces it to (?P=n) instead",
    re.IGNORECASE,
)


def damage_life_floor_specs(text: str, *, until_end_of_turn: bool = False) -> Optional[list[EffectSpec]]:
    """RULE 614.1a: the standing floor line (``until_end_of_turn`` False) or its resolving "until end of turn, ..."
    form (True: Angel of Grace), else ``None``. The floor is the printed N."""
    m = _LIFE_FLOOR_RE.fullmatch(text)
    if m is None or bool(m.group("until")) != until_end_of_turn:
        return None
    floor = int(m.group("n"))
    return [EffectSpec("damage_life_floor" if until_end_of_turn else "damage_life_floor_static", {"floor": floor})]


#: State-conditioned ("while ...") draw and life-gain doublings (RULE 614.1a: the condition is checked as the event would
#: happen). Blood Scrivener draws two and loses 1 life; Phial of Galadriel draws two and doubles life gain at low life.
_DRAW_WHILE_EMPTY_RE = re.compile(
    r"if you would draw a card while you have no cards in hand, "
    r"(?:draw (?:two|2) cards instead|instead you draw (?:two|2) cards(?: and you lose (?P<n>\d+) life)?)",
    re.IGNORECASE,
)
_GAIN_WHILE_LOW_RE = re.compile(
    r"if you would gain life while you have (?P<n>\d+) or less life, you gain twice that much life instead", re.IGNORECASE,
)


def state_conditioned_replacement_specs(text: str) -> Optional[list[EffectSpec]]:
    """Specs for a "... while you have no cards in hand / N or less life" doubling line, else ``None``."""
    m = _DRAW_WHILE_EMPTY_RE.fullmatch(text)
    if m is not None:
        params: dict = {"multiplier": 2, "while_hand_empty": True}
        if m.group("n"):
            params["lose_life"] = int(m.group("n"))
        return [EffectSpec("draw_multiplier", params)]
    m = _GAIN_WHILE_LOW_RE.fullmatch(text)
    if m is not None:
        return [EffectSpec("gain_life_replacement", {"life_at_most": int(m.group("n"))})]
    return None
