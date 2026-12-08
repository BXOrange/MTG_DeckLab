from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: "other attacking creatures": every attacking creature but this one (RULE 109.5), whoever controls it.
_OTHER_ATTACKERS = {"card_type": "creature", "attacking": True, "not_reference": True}


def _ghalta_and_mavren() -> list[AbilitySpec]:
    """Trample
    Whenever you attack, choose one —
    • Create a tapped and attacking X/X green Dinosaur creature token with trample, where X is the greatest power among other attacking creatures.
    • Create X 1/1 white Vampire creature tokens with lifelink, where X is the number of other attacking creatures.

    Trample is the printed keyword. "Whenever you attack" is Adeline's `ATTACKERS_DECLARED` head. Each mode `bind`s its X once as
    it resolves (RULE 608.2h), over the structured attacker selector with the source excluded (``not_reference``): the
    greatest power (``aggregate: max``) or the count.
    """
    return [
        AbilitySpec(
            "triggered", [],
            trigger={"event": EventType.ATTACKERS_DECLARED, "condition": {"subject": "you"}},
            modes={
                "choose": 1,
                "options": [
                    [EffectSpec("bind", {
                        "name": "x", "amount": {"kind": "count_selector", "selector": {
                            "zone": "battlefield", "of": "any", "filter": dict(_OTHER_ATTACKERS),
                            "aggregate": "max", "value": "power"}},
                        "effects": [{"type": "create_token", "params": {
                            "count": 1, "power": "$x", "toughness": "$x", "colors": ["G"], "subtypes": ["Dinosaur"],
                            "keywords": ["trample"], "token_name": "Dinosaur", "tapped": True, "attacking": True}}],
                    })],
                    [EffectSpec("bind", {
                        "name": "x", "amount": {"kind": "count_selector", "selector": {
                            "zone": "battlefield", "of": "any", "filter": dict(_OTHER_ATTACKERS)}},
                        "effects": [{"type": "create_token", "params": {
                            "count": "$x", "power": 1, "toughness": 1, "colors": ["W"], "subtypes": ["Vampire"],
                            "keywords": ["lifelink"], "token_name": "Vampire"}}],
                    })],
                ],
                "descriptions": [
                    "Erzeuge einen getappten, angreifenden X/X-Dinosaurier mit Trample, X = größte Stärke unter anderen angreifenden Kreaturen.",
                    "Erzeuge X 1/1-Vampire mit Lifelink, X = Anzahl anderer angreifender Kreaturen.",
                ],
            },
        ),
    ]


register("Ghalta and Mavren", _ghalta_and_mavren)
