from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _hellcat_undying_vigilante() -> list[AbilitySpec]:
    """Haste
    When Hellcat dies, return her to the battlefield under her owner's control with a +1/+1 counter on her. She loses all abilities and gains haste.

    PAR-342. Haste is the keyword catalogue's. The dies trigger is `return_self_to_battlefield` (the card returns as a new
    object, RULE 400.7, entering with the +1/+1 counter, RULE 614.1c, under its owner's control) with
    ``lose_all_abilities`` (a layer-6 effect on the new object), then a rest-of-game haste grant on the returned permanent
    (``previous_subject``). The grant is made after the loss, so by timestamp (RULE 613.7) haste survives it.
    """
    return [
        AbilitySpec("keyword", [], keyword={"name": "haste"}, raw_text="Haste"),
        AbilitySpec("triggered", [
            EffectSpec("return_self_to_battlefield", {
                "extra_counters": {"kind": "+1/+1", "count": 1}, "lose_all_abilities": True,
            }),
            EffectSpec("grant_until", {
                "previous_subject": True, "duration": "rest_of_game",
                "static": {"type": "grant_keyword", "params": {"keywords": ["haste"]}},
            }),
        ], trigger={"event": EventType.DIES, "condition": {"subject": "self"}}),
    ]


register("Hellcat, Undying Vigilante", _hellcat_undying_vigilante)
