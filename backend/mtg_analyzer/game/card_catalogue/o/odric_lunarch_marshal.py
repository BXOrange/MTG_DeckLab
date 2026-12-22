from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register
from ...effects.core import YOUR_CREATURES_GROUP

#: Odric's printed list ("first strike ... flying, deathtouch, double strike, haste, hexproof, indestructible, lifelink,
#: menace, reach, skulk, trample, and vigilance"), as the engine's keyword slugs, in printed order.
SHARED_KEYWORDS = (
    "first_strike", "flying", "deathtouch", "double_strike", "haste", "hexproof", "indestructible", "lifelink",
    "menace", "reach", "skulk", "trample", "vigilance",
)


def _share(keyword: str) -> EffectSpec:
    """One printed sentence: creatures you control gain ``keyword`` until end of turn if a creature you control has it."""
    return EffectSpec("grant_until", {
        "static": {"type": "grant_keyword", "params": {"affects": YOUR_CREATURES_GROUP, "keywords": [keyword]}},
        "duration": "end_of_turn", "target_kind": None, "lock_group": True,
    }, condition={"kind": "control_count", "min": 1, "selector": {
        "zone": "battlefield", "of": "you", "filter": {"card_type": "creature", "keyword": keyword}}})


def _odric_lunarch_marshal() -> list[AbilitySpec]:
    """At the beginning of each combat, creatures you control gain first strike until end of turn if a creature you control has first strike. The same is true for flying, deathtouch, double strike, haste, hexproof, indestructible, lifelink, menace, reach, skulk, trample, and vigilance.

    PAR-353. RULE 603.2: the trigger fires at every player's beginning of combat, whether or not anything has a listed
    keyword. One conditional `grant_until` per listed keyword: the condition reads the creatures you control as the
    ability resolves, and ``lock_group`` fixes the recipients then (RULE 611.2c, official ruling 2016-04-08: creatures
    entering later gain nothing). Granting one keyword never changes whether a creature has another, so the thirteen
    checks in a row equal one simultaneous check. A creature holding a keyword from several sources is redundant
    (ruling 2016-04-08). Scoped variants of hexproof ("hexproof from white", ruling 2020-01-24) are not shared: the
    engine carries no general scoped-hexproof keyword (only per-card synthetic ones), so no creature has such a
    variant for this ability to read.
    """
    return [AbilitySpec(
        "triggered", [_share(keyword) for keyword in SHARED_KEYWORDS],
        trigger={"event": EventType.STEP_BEGIN, "filter": {"step": "begin_combat"}},
    )]


register("Odric, Lunarch Marshal", _odric_lunarch_marshal)
