from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: "a 3/3 red Ogre creature token" and its {3} tax, both printed.
_OGRE = {"count": 1, "power": 3, "toughness": 3, "colors": ["R"], "subtypes": ["Ogre"], "token_name": "Ogre",
         "creators": "source_controller"}
_TAX = "{3}"


def _kazuul_tyrant_of_the_cliffs() -> list[AbilitySpec]:
    """Whenever a creature an opponent controls attacks, if you're the defending player, create a 3/3 red Ogre creature token unless that creature's controller pays {3}.

    RULE 508.1 / 118.12: a group ATTACKS trigger over opposing creatures. "If you're the defending player" is the
    `attacks_you_or_planeswalker` gate (RULE 506.3: the defending player is the attacked player, or the controller of the
    attacked planeswalker). The unless-cost is `pay_cost_then` with the attacker's controller as payer (RULE 118.12);
    the token is its not-paid branch, which runs as the payer, so ``creators: source_controller`` (Charismatic
    Conqueror's idiom) hands it to Kazuul's controller.
    """
    return [
        AbilitySpec(
            "triggered",
            [EffectSpec("pay_cost_then", {
                "cost": _TAX, "payer": "trigger_subject_controller", "effects": [],
                "else_effects": [{"type": "create_token", "params": dict(_OGRE)}],
            })],
            trigger={
                "event": EventType.ATTACKS,
                "condition": {"subject": "group", "controller": "not_you", "other": False, "type": "creature",
                              "attacks_you_or_planeswalker": True},
            },
        ),
    ]


register("Kazuul, Tyrant of the Cliffs", _kazuul_tyrant_of_the_cliffs)
