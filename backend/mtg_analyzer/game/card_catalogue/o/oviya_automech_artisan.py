from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: Printed "two +1/+1 counters".
OVIYA_COUNTERS = 2


def _oviya_automech_artisan() -> list[AbilitySpec]:
    """Each creature that's attacking one of your opponents has trample.
    {G}, {T}: You may put a creature or Vehicle card from your hand onto the battlefield. If you put an artifact onto
    the battlefield this way, put two +1/+1 counters on it.

    -- PAR-342. The static is Blast-Furnace Hellkite's layer-6 `grant_keyword` over every creature (whoever controls
    it) attacking one of this controller's opponents (the ``attacking_reference_opponent`` filter, RULE 506.2). The
    activated ability is the parser's `put_from_hand_onto_battlefield` (creature or Vehicle) with the counters as a
    `placed_effects` rider on the one card placed (RULE 608.2c "this way"), gated on that card being an artifact *as
    it now stands on the battlefield*: the official ruling (2025-02-07) gives a nonartifact card two counters when
    another effect has made it an artifact.
    """
    return [
        AbilitySpec("static", [EffectSpec("grant_keyword", {
            "keywords": ["trample"],
            "affects": {"zone": "battlefield", "of": "any",
                        "filter": {"card_type": "creature", "attacking_reference_opponent": True}},
        })]),
        AbilitySpec(
            "activated",
            [EffectSpec("put_from_hand_onto_battlefield", {
                "criteria": {"type": ["creature", "vehicle"]}, "count": 1,
                "placed_effects": [{
                    "type": "add_counters",
                    "params": {"count": OVIYA_COUNTERS, "kind": "+1/+1", "previous_subject": True},
                    "condition": {"kind": "is_card_type", "of": "previous_target", "card_type": "artifact"},
                }],
            })],
            cost={"text": "{g}, {t}"}, optional=True,
            raw_text="{g}, {t}: you may put a creature or vehicle card from your hand onto the battlefield. if you "
                     "put an artifact onto the battlefield this way, put 2 +1/+1 counters on it.",
        ),
    ]


register("Oviya, Automech Artisan", _oviya_automech_artisan)
