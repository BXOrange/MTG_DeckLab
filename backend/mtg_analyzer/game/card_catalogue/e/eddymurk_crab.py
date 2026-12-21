from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _eddymurk_crab() -> list[AbilitySpec]:
    """Flash
    This spell costs {1} less to cast for each instant and sorcery card in your graveyard.
    This creature enters tapped if it's not your turn.
    When this creature enters, tap up to two target creatures.

    RULE 614.1c: the conditional tapped entry is a self-scoped `enters_tapped_static` gated by ``not_your_turn``,
    read against the entering object itself (`continuous.enters_tapped_from_static`). The cost reduction and the
    enter trigger are the parser's own readings.
    """
    return [
        AbilitySpec("static", [EffectSpec("cost_reduction", {
            "affects": "self", "generic": 1,
            "per": {"zone": "graveyard", "of": "you", "filter": {"card_type_any": ["instant", "sorcery"]}},
        })]),
        AbilitySpec("static", [EffectSpec("enters_tapped_static", {
            "affects": "self", "active_if": {"kind": "not_your_turn"},
        })]),
        AbilitySpec(
            "triggered",
            [EffectSpec("tap", {
                "target_kind": {"pools": [{"object": "permanent", "zone": "battlefield",
                                           "honours": ["color", "mana_value", "creature_filter"],
                                           "emit_controller": True, "terms": [{"types": ["creature"]}]}]},
                "count": 2, "optional": True, "untap": False,
            })],
            trigger={"event": EventType.ENTERS_BATTLEFIELD, "condition": {"subject": "self"}},
        ),
    ]


register("Eddymurk Crab", _eddymurk_crab)
