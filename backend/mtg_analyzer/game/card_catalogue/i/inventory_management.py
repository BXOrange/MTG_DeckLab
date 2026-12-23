from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _inventory_management() -> list[AbilitySpec]:
    """Split second
    For each Aura and Equipment you control, you may attach it to a creature you control.

    PAR-353 batch 7. Split second is the keyword catalogue's. The body is a RULE 101.4-style `for_each` over the Auras and
    Equipment you control, in order (each is read before anything moves); for each, an optional untargeted
    `choose_objects` ``attach_source`` picks the creature (RULE 608.2d, nothing is targeted) and attaches the item to it
    (RULE 301.5c / 303.4). ``attaches_item`` (the hook added with this card) makes the item handed in by the loop the
    thing attached and draws the choice only from creatures it could legally be attached to (ruling 2024-03-08: an
    attachment can't be tried on a creature it can't legally enchant or equip), so an item with no legal host asks nothing.
    """
    return [AbilitySpec("spell_effect", [EffectSpec("for_each", {
        "over": {"selector": {"zone": "battlefield", "of": "you", "filter": {"subtype_any": ["Aura", "Equipment"]}}},
        "effects": [{"type": "choose_objects", "params": {
            "action": "attach_source", "what": "creature", "count": 1, "optional": True, "attaches_item": True,
            "prompt": "Kreatur zum Anlegen wählen"}}],
    })])]


register("Inventory Management", _inventory_management)
