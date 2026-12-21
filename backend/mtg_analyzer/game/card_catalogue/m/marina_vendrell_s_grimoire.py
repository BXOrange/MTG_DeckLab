from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _marina_vendrell_s_grimoire() -> list[AbilitySpec]:
    """When Marina Vendrell's Grimoire enters, if you cast it, draw five cards.
    You have no maximum hand size and don't lose the game for having 0 or less life.
    Whenever you gain life, draw that many cards.
    Whenever you lose life, discard that many cards. Then if you have no cards in hand, you lose the game.

    — RULE 402.2 `no_max_hand_size`; RULE 704.5a / 104.3b `cant_lose_game` limited to the life-total loss (``reason: life``,
    the Georgiou shape: any other way of losing still applies). The two life triggers read the event's ``amount`` as
    "that many"; the discard is followed, in the same resolution, by a `lose_game` conditional on your hand being empty
    (RULE 608.2c). The enters and life-gain triggers are the parser's own claims.
    """
    that_many = {"kind": "trigger_event", "field": "amount"}
    return [
        AbilitySpec(
            'triggered',
            [EffectSpec('draw', {"count": 5}, condition={"source_was_cast": True})],
            trigger={"event": EventType.ENTERS_BATTLEFIELD, "condition": {'subject': 'self'}, "active_if": {'kind': 'flag', 'flag': 'was_cast'}},
            raw_text='when ~ enters, if you cast it, draw 5 cards.',
        ),
        AbilitySpec("static", [EffectSpec("no_max_hand_size", {"affects": "you"})]),
        AbilitySpec("static", [EffectSpec("cant_lose_game", {"reason": "life"})]),
        AbilitySpec(
            'triggered',
            [EffectSpec('draw', {"count_from_trigger_event": 'amount'})],
            trigger={"event": EventType.LIFE_GAINED, "condition": {'subject': 'you'}},
            raw_text='whenever you gain life, draw that many cards.',
        ),
        AbilitySpec(
            "triggered",
            [
                EffectSpec("discard", {"count": dict(that_many)}),
                EffectSpec("lose_game", {}, condition={"kind": "cards_in_hand_at_most", "amount": 0}),
            ],
            trigger={"event": EventType.LIFE_LOST, "condition": {"subject": "you"}},
            raw_text="whenever you lose life, discard that many cards. then if you have no cards in hand, you lose the game.",
        ),
    ]


register("Marina Vendrell's Grimoire", _marina_vendrell_s_grimoire)
