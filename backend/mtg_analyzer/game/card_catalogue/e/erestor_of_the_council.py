from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _erestor_of_the_council() -> list[AbilitySpec]:
    """Whenever players finish voting, each opponent who voted for a choice you voted for creates a Treasure token. You
    scry X, where X is the number of opponents who voted for a choice you didn't vote for. Draw a card.

    — MEC-194. Three instructions over the finished vote's ballots (RULE 701.38): a `for_each` over the opponents who
    voted alike (each creates a Treasure, `creators="target"`), a scry sized by the new `vote_group_count` amount over
    the opponents who voted apart, and an unconditional draw. An opponent with several votes can be in both groups."""
    return [AbilitySpec(
        "triggered",
        [
            EffectSpec("for_each", {"over": {"vote_group": "opponents_voted_alike"}, "effects": [
                {"type": "create_token", "params": {
                    "token_name": "Treasure", "creators": "target", "target_kind": "player"}},
            ]}),
            EffectSpec("scry", {"count": {"kind": "vote_group_count", "group": "opponents_voted_apart"}}),
            EffectSpec("draw", {"count": 1}),
        ],
        trigger={"event": EventType.PLAYERS_FINISHED_VOTING},
    )]


register("Erestor of the Council", _erestor_of_the_council)
