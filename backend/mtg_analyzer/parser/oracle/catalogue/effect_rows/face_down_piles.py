"""PAR-330, RULE 406.3 / 701.20 / 701.40: a pile exiled face down, shuffled, then manifested or put back on top.

* "exile all creature cards from target player's graveyard in a face-down pile, shuffle that pile, then manifest those
  cards" (Ghastly Conscription);
* "exile it and the top card of your library in a face-down pile, shuffle that pile, then manifest those cards" (Jeskai
  Infiltrator; "it" is the ability's source, `self_subject`);
* "exile it and the top six cards of your library in a face-down pile. If you do, shuffle that pile and put it back on top
  of your library" (Triumph of Saint Katherine).

All one `face_down_pile` (`game/effects/face_down_piles.py`).
"""

from __future__ import annotations

import re

from ...spec import EffectSpec
from ..clause_reading import ClauseReading
from .shared import compile_clause, EffectHandler

_SELF_SUBJECT = ClauseReading(self_subject=True)
_TOP = r"the top (?:(?P<count>\d+) cards?|card) of your library"

_GRAVEYARD_MANIFEST_RE = compile_clause(
    r"exile all creature cards from target player'?s graveyard in a face-down pile, shuffle that pile, "
    r"then manifest those cards"
)
_SOURCE_AND_TOP_MANIFEST_RE = compile_clause(
    rf"exile it and {_TOP} in a face-down pile, shuffle that pile, then manifest those cards"
)
_SOURCE_AND_TOP_BACK_RE = compile_clause(
    rf"exile it and {_TOP} in a face-down pile\.\s*if you do, shuffle that pile and put it back on top of your library"
)


def _graveyard_manifest(m: re.Match[str]) -> list[EffectSpec]:
    return [EffectSpec("face_down_pile", {"from_zone": "graveyard", "card_types": ["creature"],
                                          "destination": "battlefield", "kind": "manifest"})]


def _source_and_top(destination: str):
    def build(m: re.Match[str]) -> list[EffectSpec]:
        params = {"from_zone": "library", "count": int(m.group("count") or 1), "with_source": True,
                  "destination": destination}
        if destination == "battlefield":
            params["kind"] = "manifest"
        else:
            params["all_or_nothing"] = True  # the "if you do" tail: no shuffle and no move unless the whole pile was exiled
        return [EffectSpec("face_down_pile", params)]
    return build


ROWS: list[EffectHandler] = [
    EffectHandler("face_down_pile_graveyard_manifest", _GRAVEYARD_MANIFEST_RE, _graveyard_manifest),
    EffectHandler("face_down_pile_source_and_top_manifest", _SOURCE_AND_TOP_MANIFEST_RE,
                  _source_and_top("battlefield"), requires=_SELF_SUBJECT),
    EffectHandler("face_down_pile_source_and_top_back", _SOURCE_AND_TOP_BACK_RE,
                  _source_and_top("library_top"), requires=_SELF_SUBJECT),
]
