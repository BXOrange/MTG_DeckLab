from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _the_last_ronin_s_technique() -> list[AbilitySpec]:
    """Sneak {1}{W} (You may cast this spell for {1}{W} if you also return an unblocked attacker you control to hand during the declare blockers step.)
    Create three 1/1 white Ninja Turtle Spirit creature tokens. If this spell's sneak cost was paid, they enter tapped and attacking.

    PAR-342. Sneak is the keyword catalogue's (RULE 702.190). The tokens are one `create_token` in two resolve-time
    branches gated by the ``cast_via_sneak`` flag on the resolving spell (RULE 608.2c): plain, or tapped and attacking
    (RULE 508.4; the controller picks each token's defender, and the tokens were never declared as attackers, so no
    "whenever attacks" triggers see them, per the official rulings).
    """
    token = {"count": 3, "power": 1, "toughness": 1, "colors": ["W"], "subtypes": ["Ninja", "Turtle", "Spirit"],
             "keywords": [], "token_name": "Ninja Turtle Spirit"}
    sneak_paid = {"kind": "flag", "flag": "cast_via_sneak", "of": "source"}
    return [
        AbilitySpec("keyword", [], keyword={"name": "sneak", "cost": "{1}{W}"}, raw_text="Sneak {1}{W}"),
        AbilitySpec("spell_effect", [
            EffectSpec("create_token", dict(token), condition={"kind": "not", "condition": sneak_paid}),
            EffectSpec("create_token", {**token, "tapped": True, "attacking": True}, condition=sneak_paid),
        ]),
    ]


register("The Last Ronin's Technique", _the_last_ronin_s_technique)
