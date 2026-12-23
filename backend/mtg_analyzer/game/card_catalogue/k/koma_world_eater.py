from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: "create four 3/3 blue Serpent creature tokens".
_COIL_COUNT = 4
_COIL_SIZE = 3


def _koma_world_eater() -> list[AbilitySpec]:
    """This spell can't be countered.
    Trample, ward {4}
    Whenever Koma deals combat damage to a player, create four 3/3 blue Serpent creature tokens named Koma's Coil.

    PAR-353 batch 8. "Can't be countered" is the parser's static; trample and ward are the keyword catalogue's. The
    trigger is a self combat-damage-to-a-player trigger (RULE 510.2) creating four tokens (RULE 111.1) whose name is
    "Koma's Coil" (``token_name``, RULE 111.4: a token's name may be set by the effect that makes it). Unlike the
    original Koma's printed coils these tokens carry no abilities, matching the printed text.
    """
    return [
        AbilitySpec("static", [EffectSpec("cant_be_countered", {})], raw_text="this spell can't be countered."),
        AbilitySpec(
            "triggered",
            [EffectSpec("create_token", {
                "count": _COIL_COUNT, "power": _COIL_SIZE, "toughness": _COIL_SIZE, "colors": ["U"],
                "subtypes": ["Serpent"], "token_name": "Koma's Coil"})],
            trigger={"event": EventType.DAMAGE, "condition": {"subject": "self"},
                     "filter": {"combat": True, "is_player": True}},
        ),
    ]


register("Koma, World-Eater", _koma_world_eater)
