from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _shaper_parasite() -> list[AbilitySpec]:
    """Morph {2}{U}
    When this creature is turned face up, target creature gets +2/-2 or -2/+2 until end of turn.

    PAR-342. A TURNED_FACE_UP self trigger on one target. The target is announced with the trigger, but +2/-2 versus
    -2/+2 is chosen as the ability resolves (official ruling, RULE 608.2d), so it is one `choose_effect_on_resolution`
    over two pumps acting on the announced creature (as Urborg).
    """
    def pump(power: int, toughness: int) -> list[dict]:
        return [{"type": "pump", "params": {"power": power, "toughness": toughness, "target_kind": "creature"}}]

    return [
        AbilitySpec("triggered", [EffectSpec("choose_effect_on_resolution", {
            "options": [pump(2, -2), pump(-2, 2)],
            "descriptions": ["+2/-2", "-2/+2"],
            "target_kind": "creature",
        })], trigger={"event": EventType.TURNED_FACE_UP, "condition": {"subject": "self"}}),
    ]


register("Shaper Parasite", _shaper_parasite)
