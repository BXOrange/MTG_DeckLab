from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _illusionist_s_bracers() -> list[AbilitySpec]:
    """Whenever an ability of equipped creature is activated, if it isn't a mana ability, copy that ability. You may
    choose new targets for the copy.
    Equip {3}

    PAR-336. RULE 603.1 + 707.10: the trigger is `ACTIVATED_ABILITY` about whatever the Equipment is attached to
    (`attached_permanent` subject, re-read live); RULE 605.1a: a mana ability never reaches that event
    (`MANA_ABILITY_ACTIVATED` is its own type), so "if it isn't a mana ability" needs no further check. The copy is the
    ability item itself (`copy_ability`, read off the event's ``stack_id``) and keeps its source, the equipped creature.
    Equip {3} is the auto-bound RULE 702.6 keyword.
    """
    return [
        AbilitySpec(
            "triggered",
            [EffectSpec("copy_ability", {"ability_from_trigger_event": "stack_id", "choose_new_targets": True})],
            trigger={"event": EventType.ACTIVATED_ABILITY, "condition": {"subject": "attached_permanent"}},
        ),
    ]


register("Illusionist's Bracers", _illusionist_s_bracers)
