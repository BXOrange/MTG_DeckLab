from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: "loses 2 life".
_LIFE_LOST = 2


def _grudge_keeper() -> list[AbilitySpec]:
    """Whenever players finish voting, each opponent who voted for a choice you didn't vote for loses 2 life.

    — MEC-194. `PLAYERS_FINISHED_VOTING` (RULE 701.38) carries every ballot; `for_each` over the ``vote_group`` of
    opponents who voted apart loses each such opponent 2 life once, however many apart choices they made."""
    return [AbilitySpec(
        "triggered",
        [EffectSpec("for_each", {"over": {"vote_group": "opponents_voted_apart"}, "effects": [
            {"type": "lose_life", "params": {"target_kind": "player", "amount": _LIFE_LOST}},
        ]})],
        trigger={"event": EventType.PLAYERS_FINISHED_VOTING},
    )]


register("Grudge Keeper", _grudge_keeper)
