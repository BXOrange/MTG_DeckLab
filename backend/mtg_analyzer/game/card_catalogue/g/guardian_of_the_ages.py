from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _guardian_of_the_ages() -> list[AbilitySpec]:
    """Defender (This creature can't attack.)
    When a creature attacks you or a planeswalker you control, if this creature has defender, it loses defender and gains trample.

    PAR-342. Defender is the keyword catalogue's. The attack trigger is Tamiyo's group ATTACKS shape
    (``attacks_you_or_planeswalker``); the intervening "if" (RULE 603.4) is the trigger's ``active_if``, checked when it
    triggers and again on resolution. The body is a self `grant_until` at ``rest_of_game`` (RULE 611.2a): layer-6
    `remove_keyword` defender and `grant_keyword` trample, both permanent.
    """
    return [
        AbilitySpec("keyword", [], keyword={"name": "defender"}, raw_text="Defender"),
        AbilitySpec("triggered", [
            EffectSpec("grant_until", {
                "self_subject": True, "target_kind": None, "duration": "rest_of_game",
                "static": {"type": "remove_keyword", "params": {"keywords": ["defender"]}},
                "extra_statics": [{"type": "grant_keyword", "params": {"keywords": ["trample"]}}],
            }),
        ], trigger={
            "event": EventType.ATTACKS,
            "condition": {"subject": "group", "controller": "any", "other": False, "type": "creature",
                          "attacks_you_or_planeswalker": True},
            "active_if": {"kind": "has_keyword", "keyword": "defender"},
        }),
    ]


register("Guardian of the Ages", _guardian_of_the_ages)
