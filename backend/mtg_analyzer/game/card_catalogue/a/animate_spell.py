from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _animate_spell() -> list[AbilitySpec]:
    """Flash
    Enchant instant or sorcery spell on the stack
    When Animate Spell becomes attached to an instant or sorcery, put that card onto the battlefield under its
    owner's control. It's a creature in addition to its other types with power and toughness each equal to its
    converted mana cost.
    When Animate Spell leaves the battlefield, enchanted card's owner sacrifices it unless they cast it.

    -- MEC-180, RULE 303.4 / 702.5a: the Aura's cast target is a *spell* (`targeting.enchant_stack_spell_filter`
    turns the quality into a "spell" target), it attaches to that spell as it resolves (`RulesEngine.
    _attach_to_stack_spell`, which fires `ATTACHED_TO_SPELL`), and the spell stays a legal host while it is on the
    stack. The first ability moves the card off the stack (`put_enchanted_spell_onto_battlefield`); the Aura keeps
    naming the card's stable ``instance_id`` and so is attached to the new permanent (the card's ruling: it swaps
    "enchant instant or sorcery spell on the stack" for "enchant permanent put onto the battlefield with it"). "It's
    a creature ..." is a static on the host (it only exists while the Aura does, which is also when the sacrifice
    clause ends it); its P/T reads the spell's own mana value, X included (`pt_selector: stack_mana_value`). The
    leaves-the-battlefield ability offers the owner a cast from the battlefield and sacrifices the card otherwise.
    """
    return [
        AbilitySpec(
            "triggered",
            [EffectSpec("put_enchanted_spell_onto_battlefield", {})],
            trigger={"event": EventType.ATTACHED_TO_SPELL, "condition": {"subject": "self"}},
        ),
        AbilitySpec(
            "static",
            [EffectSpec("type_change", {
                "affects": "attached_permanent", "add_types": ["creature"], "pt_selector": "stack_mana_value",
            })],
        ),
        AbilitySpec(
            "triggered",
            [EffectSpec("sacrifice_enchanted_card_unless_cast", {})],
            trigger={"event": EventType.LEAVES_BATTLEFIELD, "condition": {"subject": "self"}},
        ),
    ]


register("Animate Spell", _animate_spell)
