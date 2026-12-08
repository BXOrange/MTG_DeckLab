from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

_YOUR_CREATURES = {"zone": "battlefield", "of": "you", "filter": {"card_type": "creature"}}


def _great_train_heist() -> list[AbilitySpec]:
    """Spree (Choose one or more additional costs.)
    + {2}{R} — Untap all creatures you control. If it's your combat phase, there is an additional combat phase after this phase.
    + {2} — Creatures you control get +1/+0 and gain first strike until end of turn.
    + {R} — Choose target opponent. Whenever a creature you control deals combat damage to that player this turn, create a tapped Treasure token.

    RULE 702.172a Spree: each mode prices itself (``mode_costs``). Mode 1 is the Moraug/Tifa pair, an untap `tap` and an
    `extra_combat_phase` (RULE 500.8, directly after the current phase) gated on the new ``your_combat_phase`` condition,
    checked as it resolves (RULE 608.2c). Mode 2 is the plain group `pump`. Mode 3 is a `create_turn_trigger` (RULE 603.7a)
    over a real opponent target: a chosen *player* scopes the combat-damage recipient (``recipient_player_id_override``,
    RULE 603.7c), so only damage to that player pays, not to any opponent.
    """
    return [
        AbilitySpec("spell_effect", [], modes={
            "choose": 1, "at_least": True, "mode_costs": ["{2}{R}", "{2}", "{R}"],
            "options": [
                [
                    EffectSpec("tap", {"selector": dict(_YOUR_CREATURES), "untap": True}),
                    EffectSpec("extra_combat_phase", {"after_current_phase": True}, condition={"kind": "your_combat_phase"}),
                ],
                [EffectSpec("pump", {
                    "selector": dict(_YOUR_CREATURES), "power": 1, "toughness": 0, "keywords": ["first_strike"],
                })],
                [EffectSpec("create_turn_trigger", {
                    "target_kind": "opponent",
                    "trigger": {
                        "event": EventType.DAMAGE,
                        "condition": {"subject": "group", "controller": "you", "other": False,
                                      "filter": {"card_type": "creature"}},
                        "filter": {"combat": True, "is_player": True},
                    },
                    "effects": [{"type": "create_token", "params": {"token_name": "Treasure", "count": 1, "tapped": True}}],
                    "description": "whenever a creature you control deals combat damage to that player this turn, "
                                   "create a tapped Treasure token",
                })],
            ],
            "descriptions": [
                "Untap all creatures you control. If it's your combat phase, there is an additional combat phase after this phase.",
                "Creatures you control get +1/+0 and gain first strike until end of turn.",
                "Choose target opponent. Whenever a creature you control deals combat damage to that player this turn, "
                "create a tapped Treasure token.",
            ],
        }),
    ]


register("Great Train Heist", _great_train_heist)
