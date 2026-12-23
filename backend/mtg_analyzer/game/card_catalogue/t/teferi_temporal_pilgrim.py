from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _teferi_temporal_pilgrim() -> list[AbilitySpec]:
    """Whenever you draw a card, put a loyalty counter on Teferi.
    0: Draw a card.
    -2: Create a 2/2 blue Spirit creature token with vigilance and "Whenever you draw a card, put a +1/+1 counter on
    this token."
    -12: Target opponent chooses a permanent they control and returns it to its owner's hand. Then they shuffle each
    nonland permanent they control into its owner's library.

    PAR-353 batch 7. The first three abilities are the parser's claims. The -12 targets the opponent (RULE 115), who
    makes the choice (RULE 608.2d, a `choose_objects` ``player_selector: target``) and returns the pick to its owner's
    hand; the second sentence is a group `return_to_library` shuffle (RULE 701.24a: each card into its owner's library,
    every affected library shuffled once) read for that same targeted opponent (``group_player: opponent``, the engine
    hook added with this card) after the bounce has already happened.
    """
    return [
        AbilitySpec(
            "triggered",
            [EffectSpec("add_counters", {"count": 1, "kind": "loyalty"})],
            trigger={"event": EventType.DRAW, "condition": {"subject": "you"}},
        ),
        AbilitySpec("activated", [EffectSpec("draw", {"count": 1})], cost={"loyalty": 0}),
        AbilitySpec(
            "activated",
            [EffectSpec("create_token", {
                "count": 1, "power": 2, "toughness": 2, "colors": ["U"], "subtypes": ["Spirit"],
                "keywords": ["vigilance"], "token_name": "Spirit",
                "oracle_text": "whenever you draw a card, put a +1/+1 counter on ~"})],
            cost={"loyalty": -2},
        ),
        AbilitySpec(
            "activated",
            [
                EffectSpec("choose_objects", {
                    "player_selector": "target", "target_kind": "opponent", "what": "permanent",
                    "action": "return_to_hand", "prompt": "Permanent wählen"}),
                EffectSpec("return_to_library", {
                    "group": {"zone": "battlefield", "of": "you", "filter": {"without_card_type": ["land"]}},
                    "group_player": "opponent", "position": "shuffle"}),
            ],
            cost={"loyalty": -12},
        ),
    ]


register("Teferi, Temporal Pilgrim", _teferi_temporal_pilgrim)
