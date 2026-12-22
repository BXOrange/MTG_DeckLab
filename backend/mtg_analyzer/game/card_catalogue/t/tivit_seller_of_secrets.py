from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _tivit_seller_of_secrets() -> list[AbilitySpec]:
    """Flying, ward {3}
    Council's dilemma — Whenever Tivit enters or deals combat damage to a player, starting with you, each player votes for
    evidence or bribery. For each evidence vote, investigate. For each bribery vote, create a Treasure token.
    While voting, you may vote an additional time. (The votes can be for different choices or for the same choice.)

    — MEC-194. Flying and ward fold in from the keyword catalogue. The council's-dilemma body is the existing `vote`
    (``per_vote_specs``, a Clue / a Treasure per vote); the trigger is the enters-or-combat-damage-to-a-player pair;
    the last line is the optional `extra_vote` static (RULE 701.38d)."""
    vote = EffectSpec("vote", {
        "options": ["evidence", "bribery"],
        "per_vote_specs": [
            {"option": 0, "effects": [{"type": "create_token", "params": {"count": 1, "token_name": "Clue"}}],
             "scale": 1},
            {"option": 1, "effects": [{"type": "create_token", "params": {"count": 1, "token_name": "Treasure"}}],
             "scale": 1},
        ],
    })
    return [
        AbilitySpec("triggered", [vote], trigger={"event": EventType.ENTERS_BATTLEFIELD,
                                                  "condition": {"subject": "self"}}),
        AbilitySpec("triggered", [EffectSpec("vote", dict(vote.params))],
                    trigger={"event": EventType.DAMAGE, "condition": {"subject": "self"},
                             "filter": {"combat": True, "is_player": True}}),
        AbilitySpec("static", [EffectSpec("extra_vote", {"count": 1, "optional": True})]),
    ]


register("Tivit, Seller of Secrets", _tivit_seller_of_secrets)
