from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _tsagan_raider_warlord() -> list[AbilitySpec]:
    """Double strike
    Start your engines!
    Whenever Tsagan attacks, creatures you control get +1/+0 until end of turn for each creature you control with first strike or double strike.
    Max speed — Tsagan has deathtouch and other creatures you control have first strike.

    PAR-342. Double strike and Start your engines! are printed keywords. The attack trigger is the parser's own
    `bind` count/pump. The Max speed line is two standing grants (RULE 702.178a), both gated on your speed being 4: deathtouch
    to Tsagan and first strike to the other creatures you control.
    """
    return [
        AbilitySpec("triggered", [EffectSpec("bind", {
            "name": "n",
            "amount": {"kind": "count_selector", "selector": {"zone": "battlefield", "of": "you", "filter": {
                "card_type": "creature", "keyword_any": ["first strike", "double strike"]}}},
            "effects": [{"type": "pump", "params": {"power": "$n", "toughness": 0, "selector": {
                "zone": "battlefield", "of": "you", "filter": {"card_type": "creature"}}}}]})],
            trigger={"event": EventType.ATTACKS, "condition": {"subject": "self"}}),
        AbilitySpec("static", [EffectSpec("grant_keyword", {
            "affects": "self", "keywords": ["deathtouch"], "active_if": {"kind": "your_speed_is_max"}})]),
        AbilitySpec("static", [EffectSpec("grant_keyword", {
            "affects": {"zone": "battlefield", "of": "you", "filter": {"card_type": "creature", "not_reference": True}},
            "keywords": ["first_strike"], "active_if": {"kind": "your_speed_is_max"}})]),
    ]


register('Tsagan, Raider Warlord', _tsagan_raider_warlord)
