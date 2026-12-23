from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: Smaug's death trigger creates this many Treasure tokens (printed "fourteen").
SMAUG_TREASURE_COUNT = 14


def _there_and_back_again() -> list[AbilitySpec]:
    """(As this Saga enters and after your draw step, add a lore counter. Sacrifice after III.)
    I - Up to one target creature can't block for as long as you control this Saga. The Ring tempts you.
    II - Search your library for a Mountain card, put it onto the battlefield, then shuffle.
    III - Create Smaug, a legendary 6/6 red Dragon creature token with flying, haste, and "When Smaug dies, create fourteen
    Treasure tokens."

    PAR-353 batch 8. Chapters I and II are the parser's own claims (RULE 611.2b `grant_until` for_as_long_as
    `source_controlled_by_you`, then the Ring tempts you; RULE 701.19 search). Chapter III is a `create_token` whose
    `oracle_text` carries the death trigger as the token's own printed ability (RULE 111.4, 603.6c), read by the token's ability
    parser like every other token with a dies trigger.
    """
    chapter_1 = AbilitySpec(
        "triggered",
        [EffectSpec("grant_until", {
            "target_kind": {"pools": [{"object": "permanent", "zone": "battlefield",
                                       "honours": ["color", "mana_value", "creature_filter"], "emit_controller": True,
                                       "terms": [{"types": ["creature"]}]}]},
            "optional": True, "static": {"type": "grant_keyword", "params": {"keywords": ["cant_block"]}},
            "extra_statics": [], "duration": "for_as_long_as", "condition": {"kind": "source_controlled_by_you"}}),
         EffectSpec("the_ring_tempts_you", {})],
        trigger={"event": EventType.SAGA_CHAPTER, "chapter": [1]},
    )
    chapter_2 = AbilitySpec(
        "triggered",
        [EffectSpec("search", {"criteria": {"type": "mountain"}, "destination": "battlefield"})],
        trigger={"event": EventType.SAGA_CHAPTER, "chapter": [2]},
    )
    chapter_3 = AbilitySpec(
        "triggered",
        [EffectSpec("create_token", {
            "count": 1, "power": 6, "toughness": 6, "colors": ["R"], "subtypes": ["Dragon"], "legendary": True,
            "keywords": ["flying", "haste"], "token_name": "Smaug",
            "oracle_text": f"When this creature dies, create {SMAUG_TREASURE_COUNT} Treasure tokens."})],
        trigger={"event": EventType.SAGA_CHAPTER, "chapter": [3]},
    )
    return [chapter_1, chapter_2, chapter_3]


register("There and Back Again", _there_and_back_again)
