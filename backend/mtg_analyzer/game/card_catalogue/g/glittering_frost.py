from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _glittering_frost() -> list[AbilitySpec]:
    """Enchant land
    Enchanted land is snow.
    Whenever enchanted land is tapped for mana, its controller adds an additional one mana of any color.

    MEC-195. The Enchant keyword and the mana trigger are the parser's claims. "Enchanted land is snow" is a layer-4
    `type_change` ``add_supertypes`` (RULE 205.4g, 613.1d): only the supertype changes, so the land keeps basic,
    legendary and its land types (ruling 2021-02-05), and its mana now counts as snow mana for {S} (RULE 107.4h).
    """
    return [
        AbilitySpec("keyword", [], keyword={"name": "enchant", "quality": "land"}),
        AbilitySpec("static", [EffectSpec("type_change", {"affects": "attached_permanent", "add_supertypes": ["snow"]})]),
        AbilitySpec(
            'triggered',
            [EffectSpec('add_mana', {"colors": ['any'], "recipient": 'event_controller'})],
            trigger={"event": EventType.TAPPED_FOR_MANA, "condition": {'subject': 'attached_permanent'}, "mana_ability": True},
            raw_text='whenever enchanted land is tapped for mana, its controller adds an additional 1 mana of any color.',
        ),
    ]


register('Glittering Frost', _glittering_frost)
