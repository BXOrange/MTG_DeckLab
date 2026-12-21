from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _kitsune_ace() -> list[AbilitySpec]:
    """Whenever a Vehicle you control attacks, choose one —
    • That Vehicle gains first strike until end of turn.
    • Untap this creature.

    PAR-342. The trigger is the group ATTACKS head for a Vehicle you control; mode one grants first strike to the
    attacking Vehicle (the trigger subject), mode two untaps Kitsune Ace itself.
    """
    return [
        AbilitySpec("triggered", [],
            trigger={"event": EventType.ATTACKS, "condition": {
                "subject": "group", "controller": "you", "other": False, "subtypes": ["vehicle"], "nontoken": False}},
            modes={"or_both": False, "at_least": False, "choose": 1, "options": [
                [EffectSpec("grant_keyword_to_trigger_subject", {"keyword": "first_strike", "event_key": "__group_subject__"})],
                [EffectSpec("tap", {"target_kind": "source", "untap": True})]],
                "descriptions": ["that vehicle gains first strike until end of turn.", "untap ~."]}),
    ]


register('Kitsune Ace', _kitsune_ace)
