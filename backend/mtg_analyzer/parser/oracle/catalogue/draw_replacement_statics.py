"""Replacing a card draw with a body (PAR-294).

RULE 614.1a: "If you would draw a card, `<body>` instead." (Eruth, Tomorrow, Azami's Familiar) is a standing replacement
of the draw event and "The next time you would draw a card this turn, `<body>` instead." (the Words cycle) its
one-shot, turn-scoped form. "instead" sits before the body or after its first sentence. The body is whatever
`parse_effect_body` fully claims; an unclaimed, targeted, optional ("you may ... instead") or card-drawing body (a draw would loop into its own
replacement) leaves the whole clause unclaimed (fail-closed). Pure -- no ``game/`` imports (parser security boundary).
"""

from __future__ import annotations

import re
from typing import Optional

from ..spec import EffectSpec
from .clause_hooks import parse_effect_body

#: "<lead>, instead <body>" or "<lead>, <first sentence> instead[. <rest>]".
_BODY = r"(?:instead (?P<front>.+)|(?P<head>[^.]+?) instead(?P<rest>\. .+)?)"
_STANDING_RE = re.compile(rf"if you would draw a card, {_BODY}", re.IGNORECASE)
_NEXT_TIME_RE = re.compile(rf"the next time you would draw a card this turn, {_BODY}", re.IGNORECASE)


def _body_specs(m: "re.Match[str]") -> Optional[list[dict]]:
    body = m.group("front") if m.group("front") is not None else m.group("head") + (m.group("rest") or "")
    if re.search(r"\btarget\b|\bskip\b", body, re.IGNORECASE) or re.match(r"you may\b", body.strip(), re.IGNORECASE):
        return None  # an optional replacement ("you may ... instead") needs a choice before it applies; not modeled
    specs = parse_effect_body(body.strip())
    if not specs:
        return None
    dicts = [spec.to_dict() for spec in specs]
    if '"type": "draw"' in repr(dicts).replace("'", '"'):
        return None  # a draw in the body would be replaced again (and a standing one would never end)
    return dicts


def draw_instead_specs(text: str) -> Optional[list[EffectSpec]]:
    """The standing replacement's spec (final period already stripped), else ``None``."""
    m = _STANDING_RE.fullmatch(text)
    body = _body_specs(m) if m is not None else None
    return [EffectSpec("draw_instead", {"effects": body})] if body else None


def next_draw_instead_specs(text: str) -> Optional[list[EffectSpec]]:
    """The one-shot effect that installs the turn-scoped replacement, else ``None``."""
    m = _NEXT_TIME_RE.fullmatch(text)
    body = _body_specs(m) if m is not None else None
    return [EffectSpec("next_draw_replacement", {"effects": body})] if body else None
