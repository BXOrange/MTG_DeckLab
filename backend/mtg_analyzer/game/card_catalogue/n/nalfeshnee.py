from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: The printed riders given to the copy of a permanent spell (RULE 702.10 haste; RULE 603.7-style end-step sacrifice).
_PERMANENT_COPY_GRANTS = {
    "keywords": ["haste"],
    "ability_lines": ["At the beginning of the end step, sacrifice this permanent."],
}


def _nalfeshnee() -> list[AbilitySpec]:
    """Flying
    Whenever you cast a spell from exile, copy it. You may choose new targets for the copy. If it's a permanent spell, the copy gains haste and "At the beginning of the end step, sacrifice this permanent." (A copy of a permanent spell becomes a token.)

    — PAR-353 batch 5. Flying is a keyword. The trigger is a SPELL_CAST of yours cast from exile (``spell_cast_from``), whose
    body is `copy_spell` of the spell the event names (RULE 707.10: the copy goes on the stack above the original and resolves
    first), with ``choose_new_targets`` for the "you may choose new targets" clause. ``permanent_grants`` gives a copy of a
    permanent spell haste and the end-step sacrifice ability as its own, non-copiable grant (RULE 707.9: "gains" is not an
    "except").
    """
    return [
        AbilitySpec("keyword", [], keyword={"name": "flying"}),
        AbilitySpec(
            "triggered",
            [EffectSpec("copy_spell", {"spell_from_trigger_event": "instance_id", "choose_new_targets": True,
                                       "permanent_grants": {k: list(v) for k, v in _PERMANENT_COPY_GRANTS.items()}})],
            trigger={"event": EventType.SPELL_CAST, "condition": {"subject": "you"}, "spell_cast_from": ["exile"]},
            raw_text="whenever you cast a spell from exile, copy it. you may choose new targets for the copy. if it's "
                     "a permanent spell, the copy gains haste and \"at the beginning of the end step, sacrifice ~.\"",
        ),
    ]


register("Nalfeshnee", _nalfeshnee)
