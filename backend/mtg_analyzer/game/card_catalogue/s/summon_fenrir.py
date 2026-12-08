from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _summon_fenrir() -> list[AbilitySpec]:
    """(As this Saga enters and after your draw step, add a lore counter. Sacrifice after III.)
    I — Crescent Fang — Search your library for a basic land card, put it onto the battlefield tapped, then shuffle.
    II — Heavenward Howl — When you next cast a creature spell this turn, that creature enters with an additional +1/+1 counter on it.
    III — Ecliptic Growl — Draw a card if you control the creature with the greatest power or tied for the greatest power.

    Chapters I and III are the parser's own readings (a tapped basic-land `search`; `draw` gated on ``creature_stat_extreme``).
    Chapter II is Savage Summoning's next-spell record (RULE 603.7a: a one-shot "when you next cast" delayed effect whose
    rider is `entry_counters`, RULE 122.6), with the new ``grants_flash: False`` so the record carries only the counter and
    not that card's flash permission.
    """
    return [
        AbilitySpec(
            "triggered",
            [EffectSpec("search", {"criteria": {"basic": True}, "destination": "battlefield_tapped"})],
            trigger={"event": EventType.SAGA_CHAPTER, "chapter": [1]},
        ),
        AbilitySpec(
            "triggered",
            [EffectSpec("grant_flash_until_eot", {
                "card_types": ["creature"], "next_only": True, "entry_counters": {"+1/+1": 1}, "grants_flash": False,
            })],
            trigger={"event": EventType.SAGA_CHAPTER, "chapter": [2]},
        ),
        AbilitySpec(
            "triggered",
            [EffectSpec("draw", {"count": 1}, condition={
                "kind": "creature_stat_extreme", "stat": "power", "extreme": "greatest", "holder": "you_control",
            })],
            trigger={"event": EventType.SAGA_CHAPTER, "chapter": [3]},
        ),
    ]


register("Summon: Fenrir", _summon_fenrir)
