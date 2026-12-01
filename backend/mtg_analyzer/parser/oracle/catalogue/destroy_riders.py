"""``destroy target <creature>. If <it / a <color> creature> dies this way, <rider>`` (RULE 701.8 / 700.4, PAR-296).

Kaervek's Purge / Cinder Cloud: the rider happens only if the destruction actually put the creature into a graveyard
(a regeneration shield or indestructible leaves it on the battlefield, RULE 701.8b), which is exactly what the
resolution's ``permanents_destroyed_this_way`` tally counts (`GameContext.destroy` bumps it only when the permanent left
the battlefield). A colour qualifier ("a white creature") narrows the same gate by the destroyed creature's colour.
The rider is read with the earlier pick as its previous subject, so "the creature's power" / "that creature's controller"
use the amount and recipient rows that already read it (RULE 608.2h).
"""
from __future__ import annotations

import re
from typing import Callable, Optional

from ..spec import EffectSpec
from .clause_reading import ClauseReading

_DIES_RIDER_RE = re.compile(
    r"^(?P<main>destroy target [^.]+)\.\s+if (?:that creature|it|an? (?P<color>white|blue|black|red|green) creature)"
    r" dies this way, (?P<rider>[^.]+)\.?$",
    re.IGNORECASE,
)
_COLOR_LETTERS = {"white": "W", "blue": "U", "black": "B", "red": "R", "green": "G"}
#: One destroyed permanent is the whole tally this gate needs ("at least one destruction happened").
_AT_LEAST_ONE_DESTROYED = {
    "kind": "amount_compare",
    "left": {"kind": "this_way", "tally": "permanents_destroyed_this_way"},
    "right": {"kind": "fixed", "amount": 1},
    "op": "ge",
}


def destroy_dies_rider_specs(
    body: str, parse: Callable[[str, ClauseReading], Optional[list[EffectSpec]]],
) -> Optional[list[EffectSpec]]:
    """The destroy followed by the rider gated on its destruction, or ``None`` when the shape is anything else."""
    m = _DIES_RIDER_RE.match(body.strip())
    if m is None:
        return None
    main = parse(m.group("main"), ClauseReading())
    if not main or len(main) != 1 or main[0].type != "destroy" or main[0].condition is not None:
        return None  # the tally counts destructions; any other removal ("dies" by damage) is a different gate
    rider = parse(m.group("rider"), ClauseReading(previous_subject=True))
    if not rider or any(spec.condition is not None for spec in rider):
        return None
    gate = dict(_AT_LEAST_ONE_DESTROYED)
    if m.group("color"):
        # RULE 105.2: the colour the creature had; a card in a graveyard keeps its printed colour.
        gate = {"kind": "all", "conditions": [gate, {
            "kind": "is_color", "color": _COLOR_LETTERS[m.group("color").lower()], "of": "previous_target",
        }]}
    return [main[0], *(EffectSpec(spec.type, spec.params, gate) for spec in rider)]
