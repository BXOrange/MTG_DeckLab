from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _kogla_and_yidaro() -> list[AbilitySpec]:
    """When Kogla and Yidaro enters, choose one —
    • It gains trample and haste until end of turn.
    • It fights target creature you don't control.
    {2}{R}{G}, Discard this card: Destroy up to one target artifact or enchantment. Shuffle this card into your library from your graveyard, then draw a card.

    PAR-353 batch 1. The ETB is a modal trigger (RULE 603.3c: the mode, and so its target, is chosen as the trigger is put
    on the stack): `pump` of keywords on itself, or Kogla, the Titan Ape's `fight` with itself as the fighter. The second
    ability is the Channel-shaped discard-this-card activation from hand (RULE 602.2: the card is the cost, so it is in the
    graveyard on resolution): an optional destroy target ("up to one", RULE 115.1b), then `shuffle_self_into_library`
    (the card moves from the graveyard, RULE 400.7) and the draw, in that order.
    """
    return [
        AbilitySpec(
            "triggered", [],
            trigger={"event": EventType.ENTERS_BATTLEFIELD, "condition": {"subject": "self"}},
            modes={
                "choose": 1,
                "options": [
                    [EffectSpec("pump", {"keywords": ["trample", "haste"]})],
                    [EffectSpec("fight", {"other_kind": "creature_you_dont_control"})],
                ],
                "descriptions": [
                    "Er erhält bis zum Ende des Zuges Trampelschaden und Eile.",
                    "Er kämpft gegen eine Zielkreatur, die du nicht kontrollierst.",
                ],
            },
        ),
        AbilitySpec(
            "activated",
            [
                EffectSpec("destroy", {"target_kind": "artifact_or_enchantment", "optional": True}),
                EffectSpec("shuffle_self_into_library", {}),
                EffectSpec("draw", {"count": 1}),
            ],
            cost={"text": "{2}{R}{G}, Discard this card"},
        ),
    ]


register("Kogla and Yidaro", _kogla_and_yidaro)
