from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _lo_and_li_twin_tutors() -> list[AbilitySpec]:
    """When Lo and Li enter, search your library for a Lesson or Noble card, reveal it, put it into your hand, then shuffle.
    Noble creatures you control and Lesson spells you control have lifelink.

    PAR-342. The search is the parser's own reading. The static line is two grants: a layer-6 `grant_keyword` lifelink on
    the Noble creatures you control, and a `grant_spell_keyword` lifelink (RULE 702.15, a flag keyword the spell carries
    on the stack, RULE 611.3a) for the Lesson spells you control.
    """
    return [
        AbilitySpec("triggered", [EffectSpec("search", {
            "criteria": {"or": [{"type": "lesson"}, {"type": "noble"}]}, "destination": "hand",
        })], trigger={"event": EventType.ENTERS_BATTLEFIELD, "condition": {"subject": "self"}}),
        AbilitySpec("static", [
            EffectSpec("grant_keyword", {
                "affects": {"zone": "battlefield", "of": "you", "filter": {"card_type": "creature", "subtype": "Noble"}},
                "keywords": ["lifelink"],
            }),
            EffectSpec("grant_spell_keyword", {"keywords": ["lifelink"], "spell_filter": {"subtype": "lesson"}}),
        ]),
    ]


register("Lo and Li, Twin Tutors", _lo_and_li_twin_tutors)
