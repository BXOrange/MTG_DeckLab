from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


#: The life total the card names (RULE 119.1): the number printed on the card, not derived.
_UNLUCKY_LIFE_TOTAL = 13


def _triskaidekaphobia() -> list[AbilitySpec]:
    """At the beginning of your upkeep, choose one —
    • Each player with exactly 13 life loses the game, then each player gains 1 life.
    • Each player with exactly 13 life loses the game, then each player loses 1 life.

    RULE 700.2 / 603.3c: a modal upkeep trigger; the mode is chosen as the trigger goes on the stack. Each mode is one
    resolution: every player at exactly 13 loses at once (RULE 104.3a), then every living player gains or loses 1.
    """
    def lose_at_13() -> dict:
        return {"type": "lose_game", "params": {"life": _UNLUCKY_LIFE_TOTAL}}

    def each_player(effect_type: str) -> dict:
        return {"type": "for_each", "params": {"over": {"players": "each_player"}, "effects": [
            {"type": effect_type, "params": {"amount": 1, "target_kind": "player"}}]}}

    return [
        AbilitySpec(
            "triggered",
            [],
            trigger={"event": EventType.STEP_BEGIN, "filter": {"step": "upkeep"}, "phase_relation": "you"},
            modes={
                "choose": 1,
                "options": [
                    [EffectSpec(**lose_at_13()), EffectSpec(**each_player("gain_life"))],
                    [EffectSpec(**lose_at_13()), EffectSpec(**each_player("lose_life"))],
                ],
                "descriptions": [
                    "Jeder Spieler mit genau 13 Lebenspunkten verliert das Spiel, danach erhält jeder Spieler 1 Lebenspunkt.",
                    "Jeder Spieler mit genau 13 Lebenspunkten verliert das Spiel, danach verliert jeder Spieler 1 Lebenspunkt.",
                ],
            },
        ),
    ]


register("Triskaidekaphobia", _triskaidekaphobia)
