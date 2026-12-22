from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _kefka_court_mage() -> list[AbilitySpec]:
    """Whenever Kefka enters or attacks, each player discards a card. Then you draw a card for each card type among cards
    discarded this way.
    {8}: Each opponent sacrifices a permanent of their choice. Transform Kefka. Activate only as a sorcery.

    PAR-353: the activated ability is the parser's claimed spec. The trigger is two heads (enters, attacks) over one body:
    a `mark_event_log` window (RULE 608.2c, "this way"), a discard by every player (RULE 701.9), then a `draw` whose count is
    the new `this_way_card_types` amount: the distinct card types (RULE 205.2a) over the discard events since the mark,
    each card's types read from its event (RULE 608.2h: the cards are already in graveyards)."""
    body = [
        EffectSpec("mark_event_log", {}),
        EffectSpec("discard", {"count": 1, "scope": "each_player"}),
        EffectSpec("draw", {"count": {"kind": "this_way_card_types", "pool": "discarded"}}),
    ]
    return [
        AbilitySpec(
            "triggered", list(body),
            trigger={"event": EventType.ENTERS_BATTLEFIELD, "condition": {"subject": "self"}},
        ),
        AbilitySpec(
            "triggered", list(body),
            trigger={"event": EventType.ATTACKS, "condition": {"subject": "self"}},
        ),
        AbilitySpec(
            "activated",
            [EffectSpec("sacrifice", {"selector": "each_opponent", "what": "permanent", "count": 1}),
             EffectSpec("transform", {}), EffectSpec("sorcery_speed_marker", {})],
            cost={"text": "{8}"},
            raw_text="{8}: each opponent sacrifices a permanent of their choice. transform ~. activate only as a sorcery.",
        ),
    ]


def _kefka_ruler_of_ruin() -> list[AbilitySpec]:
    """Flying
    Whenever an opponent loses life during your turn, you draw that many cards.

    The back face of Kefka, Court Mage, registered alone (RULE 712). Flying is a keyword; the trigger is a `LIFE_LOST` head
    for opponents limited to the controller's own turn (``during_your_turn``) drawing the event's lost amount."""
    return [
        AbilitySpec(
            "triggered",
            [EffectSpec("draw", {"count": {"kind": "trigger_event", "field": "amount"}})],
            trigger={
                "event": EventType.LIFE_LOST, "condition": {"subject": "player", "scope": "not_you"},
                "during_your_turn": True,
            },
        ),
    ]


register("Kefka, Court Mage", _kefka_court_mage)
register("Kefka, Court Mage // Kefka, Ruler of Ruin", _kefka_court_mage)
register("Kefka, Ruler of Ruin", _kefka_ruler_of_ruin)
