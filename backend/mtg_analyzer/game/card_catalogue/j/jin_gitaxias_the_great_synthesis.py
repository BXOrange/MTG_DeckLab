from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: Cards in hand needed for the flip ("only if you have seven or more cards in hand").
_FLIP_HAND_SIZE = 7


def _jin_gitaxias() -> list[AbilitySpec]:
    """Ward {2}
    Whenever you cast a noncreature spell with mana value 3 or greater, draw a card.
    {3}{U}: Exile Jin-Gitaxias, then return it to the battlefield transformed under its owner's control. Activate only as
    a sorcery and only if you have seven or more cards in hand.

    PAR-353 batch 6. The three abilities are the parser's own claims, reproduced (the flip is `blink` with
    ``transformed``, sorcery speed, gated on the activator's hand size).
    """
    return [
        AbilitySpec("keyword", [], keyword={"name": "ward", "cost": "{2}"}),
        AbilitySpec(
            "triggered", [EffectSpec("draw", {"count": 1})],
            trigger={"event": EventType.SPELL_CAST, "condition": {"subject": "you"},
                     "spell_filter": {"without_card_type": "creature", "min_mana_value": 3}},
        ),
        AbilitySpec(
            "activated",
            [EffectSpec("blink", {"subject": "source", "transformed": True}), EffectSpec("sorcery_speed_marker", {}),
             EffectSpec("activation_condition_marker", {"condition": {"kind": "cards_in_hand_at_least", "amount": _FLIP_HAND_SIZE}})],
            cost={"text": "{3}{u}"},
        ),
    ]


def _the_great_synthesis() -> list[AbilitySpec]:
    """(As this Saga enters and after your draw step, add a lore counter.)
    I — Draw cards equal to the number of cards in your hand. You have no maximum hand size for as long as you control
    this Saga.
    II — Return all non-Phyrexian creatures to their owners' hands.
    III — You may cast any number of spells from your hand without paying their mana costs. Exile this Saga, then return
    it to the battlefield (front face up).

    PAR-353 batch 6. The back face of Jin-Gitaxias. I draws by hand size measured as the chapter resolves, then a
    ``for_as_long_as`` hand-size grant bound to this exact Saga visit (RULE 611.2b: it ends when the Saga leaves, e.g. on
    chapter III's exile). II is a `return_to_hand` over every creature without the Phyrexian type, owners' hands
    (RULE 400.3). III is Aetherflux Conduit's repeated free hand cast (`free_cast_from_hand`, every spell optional and
    paid with its ordinary targets), then `blink` of the Saga (a new object, front face up, RULE 712.11a).
    """
    return [
        AbilitySpec(
            "triggered",
            [
                EffectSpec("draw", {"count": {"kind": "count_selector", "selector": {"zone": "hand", "of": "you"}}}),
                EffectSpec("grant_until", {
                    "static": {"type": "no_max_hand_size", "params": {"affects": "you"}},
                    "duration": "for_as_long_as", "target_kind": None,
                    "condition": {"kind": "source_controlled_by_you"},
                }),
            ],
            trigger={"event": EventType.SAGA_CHAPTER, "chapter": [1]},
        ),
        AbilitySpec(
            "triggered",
            [EffectSpec("return_to_hand", {"group": {
                "zone": "battlefield", "of": "any", "filter": {"card_type": "creature", "without_subtype": "Phyrexian"}}})],
            trigger={"event": EventType.SAGA_CHAPTER, "chapter": [2]},
        ),
        AbilitySpec(
            "triggered",
            [
                EffectSpec("free_cast_from_hand", {"arm_all": True, "during_resolution": True}),
                EffectSpec("blink", {"subject": "source"}),
            ],
            trigger={"event": EventType.SAGA_CHAPTER, "chapter": [3]},
        ),
    ]


register("Jin-Gitaxias // The Great Synthesis", _jin_gitaxias)
register("Jin-Gitaxias", _jin_gitaxias)
register("The Great Synthesis", _the_great_synthesis)
