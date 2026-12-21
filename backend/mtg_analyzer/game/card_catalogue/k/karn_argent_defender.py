from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _karn_argent_defender() -> list[AbilitySpec]:
    """Artifacts and creatures entering the battlefield don't cause abilities to trigger.

    RULE 603.2d: two `trigger_prohibition` statics, one per entering type (an artifact creature is caught by
    either); lands and other permanents still trigger. It silences every player's triggers, Karn's own included.
    """
    return [
        AbilitySpec("static", [EffectSpec("trigger_prohibition", {
            "event": EventType.ENTERS_BATTLEFIELD, "subject_type": "artifact"})]),
        AbilitySpec("static", [EffectSpec("trigger_prohibition", {
            "event": EventType.ENTERS_BATTLEFIELD, "subject_type": "creature"})]),
    ]


register("Karn, Argent Defender", _karn_argent_defender)
