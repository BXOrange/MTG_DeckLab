from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _lutri_the_spellchaser() -> list[AbilitySpec]:
    """Companion — Each nonland card in your starting deck has a different name.
    Flash
    When Lutri enters, if you cast it, copy target instant or sorcery spell you control. You may choose new targets for the copy.

    PAR-342. The companion line (RULE 702.139a) is a deckbuilding restriction, inert in game; Flash is the printed
    keyword. The enters trigger is the parser's own reading (`copy_spell`, gated on being cast, RULE 603.4).
    """
    return [
        AbilitySpec("triggered", [EffectSpec("copy_spell", {
            "count": 1, "choose_new_targets": True, "card_types": ["instant", "sorcery"],
            "target_kind": {"pools": [{"object": "spell", "zone": "stack", "scope": "you", "exclude_source": True,
                                       "targetable": False, "honours": ["spell_filter"]}]}},
            condition={"source_was_cast": True})],
            trigger={"event": EventType.ENTERS_BATTLEFIELD, "condition": {"subject": "self"},
                     "active_if": {"kind": "flag", "flag": "was_cast"}}),
    ]


register('Lutri, the Spellchaser', _lutri_the_spellchaser)
