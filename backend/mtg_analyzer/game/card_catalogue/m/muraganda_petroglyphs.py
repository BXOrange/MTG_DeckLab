from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _muraganda_petroglyphs() -> list[AbilitySpec]:
    """Creatures with no abilities get +2/+2.

    MEC-197. A plain layer-7c `anthem` over every creature (any controller) whose filter carries ``no_abilities``
    (`ability_presence.has_no_abilities`, RULE 113 / 613.1f): no rules text, face-down, or lost all abilities, and
    nothing granted. It is read after layer 6, so a creature that gains an ability stops qualifying (the ruling).
    """
    return [AbilitySpec("static", [EffectSpec("anthem", {
        "affects": {"zone": "battlefield", "of": "any", "filter": {"card_type": "creature", "no_abilities": True}},
        "power": 2, "toughness": 2,
    })], raw_text="creatures with no abilities get +2/+2.")]


register("Muraganda Petroglyphs", _muraganda_petroglyphs)
