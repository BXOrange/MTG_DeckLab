from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _pantlaza_sun_favored() -> list[AbilitySpec]:
    """Whenever Pantlaza or another Dinosaur you control enters, you may discover X, where X is that creature's toughness.
    Do this only once each turn.

    PAR-353 batch 8. A group-or-self ETB trigger over Dinosaurs you control, `optional` ("you may", RULE 608.2d). X is the
    entering creature's toughness, measured once as the ability resolves (``mana_value_from_subject: trigger_subject_toughness``,
    ruling 2023-11-10; RULE 400.7 last-known information if it left) and fed to `discover` (RULE 702.164). "Do this only
    once each turn" is the standing ``action_once_per_turn_marker`` the binder folds into
    ``action_once_per_turn`` (PAR-135): the trigger still fires every time, but once the player has chosen to discover
    this turn the action is spent (ruling: the ability stops triggering for that turn).
    """
    return [
        AbilitySpec(
            "triggered",
            [
                EffectSpec("discover", {"mana_value_from_subject": "trigger_subject_toughness"}),
                EffectSpec("action_once_per_turn_marker", {}),
            ],
            trigger={"event": EventType.ENTERS_BATTLEFIELD, "condition": {
                "subject": "self_or_group", "controller": "you", "subtypes": ["dinosaur"]}},
            optional=True,
        ),
    ]


register("Pantlaza, Sun-Favored", _pantlaza_sun_favored)
