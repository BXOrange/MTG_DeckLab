from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ....models.game.events import EventType
from ...card_registry.core import register, register_ability_line

#: The ability the copy gains (RULE 707.9a), as the card words it.
_UPKEEP_FACE_DOWN_LINE = "At the beginning of your upkeep, you may turn this creature face down."


def _upkeep_face_down() -> list[AbilitySpec]:
    """The granted ability itself (RULE 707.9a): a "may" trigger at your upkeep that turns the source face down
    (`turn_face_down` on the source, MEC-196). The parser has no row for "turn this creature face down" yet."""
    return [AbilitySpec(
        "triggered", [EffectSpec("turn_face_down", {})],
        trigger={"event": EventType.STEP_BEGIN, "filter": {"step": "upkeep"}, "phase_relation": "you"},
        optional=True, raw_text=_UPKEEP_FACE_DOWN_LINE,
    )]


def _vesuvan_shapeshifter() -> list[AbilitySpec]:
    """Morph {1}{U}
    As this creature enters or is turned face up, you may choose another creature. If you do, until this creature is
    turned face down, it becomes a copy of that creature, except it has "At the beginning of your upkeep, you may turn
    this creature face down."

    — BUG-113. One `enter_as_copy` choice (RULE 614.1c: made as it enters, "choose", not a target) that is offered
    again each time it is turned face up (`as_turned_face_up`, RULE 708.8); the copy is a duration layer that ends
    when it is turned face down (`until_turned_face_down`, RULE 707.9 / 708.2), where it is the face-down 2/2 and its
    own card again underneath. The granted upkeep trigger is part of the copy's copiable values (RULE 707.9a), so a
    Clone of it has it too (official ruling). Morph is a keyword the binder docks from the card text.
    """
    return [
        AbilitySpec(
            "enter_replacement",
            [EffectSpec("enter_as_copy", {
                "target_kind": "creature",
                "until_turned_face_down": True,
                "as_turned_face_up": True,
                "add_ability_lines": [_UPKEEP_FACE_DOWN_LINE],
            })],
        ),
    ]


register_ability_line(_UPKEEP_FACE_DOWN_LINE, _upkeep_face_down)
register("Vesuvan Shapeshifter", _vesuvan_shapeshifter)
