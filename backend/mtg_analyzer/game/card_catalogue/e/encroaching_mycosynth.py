from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _encroaching_mycosynth() -> list[AbilitySpec]:
    """Nonland permanents you control are artifacts in addition to their other types. The same is true for permanent spells you control and nonland permanent cards you own that aren't on the battlefield.

    MEC-192. RULE 613.1d layer 4: the battlefield half is the usual group selector; the off-battlefield half
    (``cards_you_own``: your cards in every zone plus the spells you control, RULE 611.3c) is narrowed by
    ``off_battlefield_filter`` to nonland permanent cards, i.e. everything but lands, instants and sorceries.
    """
    return [
        AbilitySpec("static", [EffectSpec("type_change", {
            "affects": {"zone": "battlefield", "of": "you", "filter": {"without_card_type": "land"}},
            "add_types": ["artifact"],
            "off_battlefield": "cards_you_own",
            "off_battlefield_filter": {"without_card_type": ["land", "instant", "sorcery"]},
        })]),
    ]


register("Encroaching Mycosynth", _encroaching_mycosynth)
