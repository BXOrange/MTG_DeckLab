from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _koma_cosmos_serpent() -> list[AbilitySpec]:
    """This spell can't be countered.
    At the beginning of each upkeep, create a 3/3 blue Serpent creature token named Koma's Coil.
    Sacrifice another Serpent: Choose one —
    • Tap target permanent. Its activated abilities can't be activated this turn.
    • Koma gains indestructible until end of turn.

    The can't-be-countered line is the parser's claim. The upkeep trigger is the parser's `STEP_BEGIN` head for every
    player's upkeep (RULE 503.1), with the token named as printed. The sacrifice is the activation cost ("another
    Serpent", RULE 109.5) with a modal body (RULE 602.2b: the mode is chosen as it is activated). Mode one taps the
    target and then parks an `activation_prohibition` on it until end of turn (RULE 611.2b `grant_until`, the previous
    target as subject, mana abilities included as printed); mode two is the existing self `pump` of indestructible.
    """
    return [
        AbilitySpec("static", [EffectSpec("cant_be_countered", {})], raw_text="this spell can't be countered."),
        AbilitySpec(
            "triggered",
            [EffectSpec("create_token", {
                "count": 1, "power": 3, "toughness": 3, "colors": ["U"], "subtypes": ["Serpent"], "keywords": [],
                "token_name": "Koma's Coil",
            })],
            trigger={"event": "STEP_BEGIN", "filter": {"step": "upkeep"}},
        ),
        AbilitySpec(
            "activated", [],
            cost={"text": "sacrifice another serpent"},
            modes={
                "choose": 1,
                "options": [
                    [
                        EffectSpec("tap", {"target_kind": "permanent"}),
                        EffectSpec("grant_until", {
                            "duration": "end_of_turn", "target_kind": None, "previous_subject": True,
                            "static": {"type": "activation_prohibition", "params": {}},
                        }),
                    ],
                    [EffectSpec("pump", {"keywords": ["indestructible"]})],
                ],
                "descriptions": [
                    "Tappe eine Zielpermanente; ihre aktivierten Fähigkeiten können diesen Zug nicht aktiviert werden.",
                    "Koma erhält bis zum Ende des Zuges Unzerstörbar.",
                ],
            },
        ),
    ]


register("Koma, Cosmos Serpent", _koma_cosmos_serpent)
