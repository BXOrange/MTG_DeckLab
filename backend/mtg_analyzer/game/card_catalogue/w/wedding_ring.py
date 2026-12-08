from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

_NAME = "Wedding Ring"
#: "an opponent who controls an artifact named Wedding Ring ... during their turn", about the player the event names.
_RING_AND_THEIR_TURN = {"kind": "all", "conditions": [
    {"kind": "player_controls_named", "of": "event_player", "name": _NAME, "card_type": "artifact"},
    {"kind": "player_is_active", "of": "event_player"},
]}
_CAST = {"kind": "flag", "flag": "was_cast"}  # RULE 603.4 intervening "if it was cast"
_OPPONENT_EVENT = {"subject": "group", "controller": "not_you"}


def _wedding_ring() -> list[AbilitySpec]:
    """When this artifact enters, if it was cast, target opponent creates a token that's a copy of it.
    Whenever an opponent who controls an artifact named Wedding Ring draws a card during their turn, you draw a card.
    Whenever an opponent who controls an artifact named Wedding Ring gains life during their turn, you gain that much life.

    The entry is a self `ENTERS_BATTLEFIELD` trigger with a RULE 603.4 intervening "if it was cast" (``active_if`` over the
    ``was_cast`` flag, so the token copy, which was never cast, does not recurse) and `copy_permanent` of the source whose
    new ``creators: target_opponent`` makes the targeted opponent the token's creator and controller (RULE 111.2). The two
    payoffs are Consecrated Sphinx's opponent-draw head and Nykthos Paragon's life-gained head; "who controls an artifact named
    Wedding Ring" and "during their turn" are the `player_controls_named` and `player_is_active` conditions over the event
    player (RULE 201.2, 500.1), checked as the ability resolves.
    """
    return [
        AbilitySpec(
            "triggered",
            [EffectSpec("copy_permanent", {"target_kind": None, "creators": "target"}, condition=dict(_CAST))],
            trigger={
                "event": EventType.ENTERS_BATTLEFIELD, "condition": {"subject": "self"},
                "active_if": dict(_CAST),
            },
        ),
        AbilitySpec(
            "triggered",
            [EffectSpec("draw", {"count": 1}, condition=dict(_RING_AND_THEIR_TURN))],
            trigger={"event": EventType.DRAW, "condition": dict(_OPPONENT_EVENT)},
        ),
        AbilitySpec(
            "triggered",
            [EffectSpec("gain_life", {"amount": {"kind": "trigger_event", "field": "amount"}},
                        condition=dict(_RING_AND_THEIR_TURN))],
            trigger={"event": EventType.LIFE_GAINED, "condition": dict(_OPPONENT_EVENT)},
        ),
    ]


register("Wedding Ring", _wedding_ring)
