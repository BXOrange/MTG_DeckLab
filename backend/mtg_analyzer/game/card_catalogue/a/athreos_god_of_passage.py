from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: The printed price of keeping the creature in the graveyard (RULE 119.4: paying life is a cost the opponent may refuse).
_LIFE_PRICE = "Pay 3 life"


def _athreos_god_of_passage() -> list[AbilitySpec]:
    """Indestructible
    As long as your devotion to white and black is less than seven, Athreos isn't a creature.
    Whenever another creature you own dies, return it to your hand unless target opponent pays 3 life.

    — PAR-353 batch 5. Indestructible is a keyword and the devotion static is the parser's own claim (`type_change` removing
    creature while ``devotion_to_wb`` is at most 6). The dies trigger is a group DIES head for another creature whose *owner* is
    Athreos's controller (a creature you own, not control: it may die under an opponent's control, RULE 700.4 / 400.3), with a
    target opponent chosen as the trigger goes on the stack (RULE 603.3d). `pay_cost_then` asks that opponent (``payer: target``,
    RULE 608.2d: the resolution choice is theirs) to pay 3 life; declining runs ``else_effects``: `return_from_graveyard` of the
    exact creature that died (``remember_trigger_subject``: RULE 400.7, the card in its owner's graveyard) to its owner's hand.
    """
    return [
        AbilitySpec("keyword", [], keyword={"name": "indestructible"}),
        AbilitySpec(
            "static",
            [EffectSpec("type_change", {"remove_types": ["creature"],
                                        "active_if": {"kind": "control_count", "selector": "devotion_to_wb", "max": 6}})],
            raw_text="as long as your devotion to white and black is less than 7, ~ isn't a creature.",
        ),
        AbilitySpec(
            "triggered",
            [EffectSpec("pay_cost_then", {
                "cost": _LIFE_PRICE, "payer": "target", "target_kind": "opponent", "effects": [],
                "remember_trigger_subject": True,
                "else_effects": [{"type": "return_from_graveyard", "params": {
                    "trigger_subject_key": "remembered", "destination": "hand"}}],
            })],
            trigger={"event": EventType.DIES,
                     "condition": {"subject": "group", "controller": "any", "owner": "you", "other": True,
                                   "type": "creature"}},
            raw_text="whenever another creature you own dies, return it to your hand unless target opponent pays 3 life.",
        ),
    ]


register("Athreos, God of Passage", _athreos_god_of_passage)
