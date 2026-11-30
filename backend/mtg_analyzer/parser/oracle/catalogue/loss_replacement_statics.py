"""Replacing "lose the game" with a body (PAR-294, closes PAR-291's player-loss half).

RULE 104.3 / 614.1a: "If you would lose the game, instead `<body>`." is a standing replacement of the player-loss
event (Exquisite Archangel, The Golden Throne, Lich's Mirror, Liliana's Other Contract); "The next time you would
lose the game this turn, instead `<body>`." (Stunning Reversal, Nira, Hellkite Duelist) is its one-shot, turn-scoped
form. The body is whatever `parse_effect_body` fully claims; an unclaimed or targeted body leaves the whole clause
unclaimed (fail-closed). Pure -- no ``game/`` imports (parser security boundary).
"""

from __future__ import annotations

import re
from typing import Optional

from ..spec import EffectSpec
from .clause_hooks import parse_effect_body

_STANDING_RE = re.compile(r"if you would lose the game, instead (?P<body>.+)", re.IGNORECASE)
_NEXT_TIME_RE = re.compile(r"the next time you would lose the game this turn, instead (?P<body>.+)", re.IGNORECASE)


def _body_specs(body: str) -> Optional[list[dict]]:
    """The body's specs as dicts, or ``None`` when any part is unclaimed or aims at a target (no announcement exists)."""
    if re.search(r"\btarget\b", body, re.IGNORECASE):
        return None
    specs = parse_effect_body(body.strip())
    if not specs:
        return None
    return [spec.to_dict() for spec in specs]


def lose_game_instead_specs(text: str) -> Optional[list[EffectSpec]]:
    """The standing replacement's spec (final period already stripped), else ``None``."""
    m = _STANDING_RE.fullmatch(text)
    body = _body_specs(m.group("body")) if m is not None else None
    return [EffectSpec("lose_game_instead", {"effects": body})] if body else None


def next_loss_instead_specs(text: str) -> Optional[list[EffectSpec]]:
    """The one-shot effect that installs the turn-scoped replacement, else ``None``."""
    m = _NEXT_TIME_RE.fullmatch(text)
    body = _body_specs(m.group("body")) if m is not None else None
    return [EffectSpec("next_loss_replacement", {"effects": body})] if body else None
