from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _vodalian_war_machine() -> list[AbilitySpec]:
    """Defender
    Tap an untapped Merfolk you control: This creature can attack this turn as though it didn't have defender.
    Tap an untapped Merfolk you control: This creature gets +2/+1 until end of turn.
    When this creature dies, destroy all Merfolk tapped this turn to pay for its abilities.

    The first three abilities are the parser's own claim. The death trigger destroys the Merfolk that
    `GameState.tapped_to_pay_this_turn` recorded for this creature's visit (RULE 602.2b: tapping a creature is part of
    paying the cost; RULE 400.7 / 608.2h: the record is read as the visit it left, so it still answers after death).
    A Merfolk that was tapped for an ability and then left or was blinked is a new object and is not destroyed.
    """
    return [
        AbilitySpec("keyword", [], keyword={"name": "defender"}, raw_text="Defender (This creature can't attack.)"),
        AbilitySpec(
            "activated",
            [EffectSpec("combat_restriction_this_turn", {"restriction": {"kind": "attacks_as_though_no_defender"}})],
            cost={"text": "tap an untapped merfolk you control"},
            raw_text="tap an untapped merfolk you control: ~ can attack this turn as though it didn't have defender.",
        ),
        AbilitySpec(
            "activated", [EffectSpec("pump", {"power": 2, "toughness": 1})],
            cost={"text": "tap an untapped merfolk you control"},
            raw_text="tap an untapped merfolk you control: ~ gets +2/+1 until end of turn.",
        ),
        AbilitySpec(
            "triggered",
            [EffectSpec("destroy", {"group": {
                "zone": "battlefield", "of": "any",
                "filter": {"subtype": "merfolk", "tapped_to_pay_for_reference": True}}})],
            trigger={"event": EventType.DIES, "condition": {"subject": "self"}},
            raw_text="when ~ dies, destroy all merfolk tapped this turn to pay for its abilities.",
        ),
    ]


register("Vodalian War Machine", _vodalian_war_machine)
