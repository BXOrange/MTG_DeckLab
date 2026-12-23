from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _summon_primal_odin() -> list[AbilitySpec]:
    """(As this Saga enters and after your draw step, add a lore counter. Sacrifice after III.)
    I - Gungnir - Destroy target creature an opponent controls.
    II - Zantetsuken - This creature gains "Whenever this creature deals combat damage to a player, that player loses the game."
    III - Hall of Sorrow - Draw two cards. Each player loses 2 life.

    PAR-353 batch 8. Chapters I and III are the parser's own claims. Chapter II is a `grant_until` on itself (``self_subject``,
    ``rest_of_game``: the clause states no duration, RULE 611.2) lending a combat-damage-to-a-player trigger (RULE 603.2) whose
    body is `lose_game` with ``damaged_player: True`` (RULE 104.3a: the player the DAMAGE event hit, not the controller; the
    small hook added with this card).
    """
    return [
        AbilitySpec(
            "triggered",
            [EffectSpec("destroy", {"target_kind": {"pools": [{
                "object": "permanent", "zone": "battlefield", "scope": "not_you",
                "honours": ["creature_filter", "mana_value", "color"], "terms": [{"types": ["creature"]}]}]}})],
            trigger={"event": EventType.SAGA_CHAPTER, "chapter": [1]},
        ),
        AbilitySpec(
            "triggered",
            [EffectSpec("grant_until", {
                "target_kind": None, "self_subject": True, "duration": "rest_of_game",
                "static": {"type": "grant_triggered_ability", "params": {
                    "trigger_event": "DAMAGE", "optional": False, "filter": {"combat": True, "is_player": True},
                    "grant_effects": [{"type": "lose_game", "params": {
                        "damaged_player": True, "reason": "summon_primal_odin"}}],
                    "affects": "self"}}})],
            trigger={"event": EventType.SAGA_CHAPTER, "chapter": [2]},
        ),
        AbilitySpec(
            "triggered",
            [EffectSpec("draw", {"count": 2}), EffectSpec("lose_life", {"amount": 2, "selector": "each_player"})],
            trigger={"event": EventType.SAGA_CHAPTER, "chapter": [3]},
        ),
    ]


register("Summon: Primal Odin", _summon_primal_odin)
