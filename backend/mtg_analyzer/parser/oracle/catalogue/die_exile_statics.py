"""Standing "if a creature an opponent controls would die, exile it instead. When you do, <body>" (PAR-294).

RULE 614.1a / 700.4 (dies) with RULE 603.12: the exile replaces the death and the printed "when you do" is a reflexive
trigger of the permanent (Head of the Hunt, Nemata, Primeval Warden, Valentin, Dean of the Vein). ``nontoken`` narrows
the scope to cards (a token is never "that card"). The body is whatever `parse_effect_body` fully claims; anything
unclaimed or targeted leaves the line unclaimed (fail-closed). Pure -- no ``game/`` imports.
"""

from __future__ import annotations

import re
from typing import Optional

from ..spec import EffectSpec
from .clause_hooks import parse_effect_body

_SUBJECT_SCOPE = {"an opponent controls": "opponents_control", "you control": "you_control", "": "any"}

_DIE_THEN_RE = re.compile(
    r"if a (?P<nontoken>nontoken )?creature(?P<who> an opponent controls| you control)? would die, "
    r"exile it instead\.\s*when you do, (?P<body>.+)",
    re.IGNORECASE,
)


def die_to_exile_then_specs(text: str) -> Optional[list[EffectSpec]]:
    """The die_to_exile spec carrying its reflexive body, else ``None``."""
    m = _DIE_THEN_RE.fullmatch(text)
    if m is None or re.search(r"\btarget\b", m.group("body"), re.IGNORECASE):
        return None
    specs = parse_effect_body(m.group("body").strip())
    if not specs:
        return None
    params: dict = {"subject": _SUBJECT_SCOPE[(m.group("who") or "").strip().lower()],
                    "then_trigger": [spec.to_dict() for spec in specs]}
    if m.group("nontoken"):
        params["nontoken_only"] = True
    return [EffectSpec("die_to_exile", params)]
