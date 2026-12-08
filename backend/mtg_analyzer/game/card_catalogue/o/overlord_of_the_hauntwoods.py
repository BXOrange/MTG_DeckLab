from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: RULE 205.3i: the five basic land types a land that "is every basic land type" carries.
_EVERY_BASIC_LAND_TYPE = ["Plains", "Island", "Swamp", "Mountain", "Forest"]


def _overlord_of_the_hauntwoods() -> list[AbilitySpec]:
    """Impending 4—{1}{G}{G}
    Whenever this permanent enters or attacks, create a tapped colorless land token named Everywhere that is every basic land type.

    Impending is the printed keyword (the binder's cast-time alternative cost). Both triggers make the same token: a tapped
    colorless land named Everywhere whose subtypes are the five basic land types (so it taps for any of the five colors).
    """
    token = {"token_name": "Everywhere", "is_land": True, "tapped": True, "subtypes": _EVERY_BASIC_LAND_TYPE}
    return [
        AbilitySpec("triggered", [EffectSpec("create_token", dict(token))],
                    trigger={"event": EventType.ENTERS_BATTLEFIELD, "condition": {"subject": "self"}}),
        AbilitySpec("triggered", [EffectSpec("create_token", dict(token))],
                    trigger={"event": EventType.ATTACKS, "condition": {"subject": "self"}}),
    ]


register("Overlord of the Hauntwoods", _overlord_of_the_hauntwoods)
