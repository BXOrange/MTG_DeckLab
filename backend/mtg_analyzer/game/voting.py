"""Vote-adjacent rules reads: extra votes, repeated villainous choices and "who voted alike" groups.

RULE 701.38d: an effect may give a player multiple votes, which all happen at the same time the player would otherwise
have voted. RULE 701.55c: a replacement effect may make a player face a villainous choice additional times. Both are
standing statics read off the battlefield at the moment the vote / choice happens (`continuous` owns the static scan).
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Any, Optional

from . import continuous

if TYPE_CHECKING:
    from ..models.game.game_state import GameState
    from ..models.game.player import Player

#: Slot kinds `extra_vote_slots` returns; an ``optional`` slot may be declined ("you may vote an additional time").
SLOT_FORCED = "forced"
SLOT_OPTIONAL = "optional"

#: `vote_group_members` groups (closed vocabulary; an unlisted name is empty, fail closed).
GROUP_OPPONENTS_APART = "opponents_voted_apart"    # an opponent who voted for a choice the controller did not
GROUP_OPPONENTS_ALIKE = "opponents_voted_alike"    # an opponent who voted for a choice the controller did too
GROUP_YOU_AND_ALIKE = "you_and_opponents_voted_alike"
VOTE_GROUPS: frozenset[str] = frozenset({GROUP_OPPONENTS_APART, GROUP_OPPONENTS_ALIKE, GROUP_YOU_AND_ALIKE})


def _live_statics(state: "GameState", layer: str) -> list[Any]:
    out = []
    for ability in continuous._battlefield_static_abilities(state):
        if ability.layer != layer:
            continue
        if ability.duration is None and getattr(ability.source, "loses_all_abilities", False):
            continue
        out.append(ability)
    return out


def extra_vote_slots(state: "GameState", player_id: str) -> list[str]:
    """RULE 701.38d: the *additional* votes ``player_id`` gets, mandatory ones first.

    "While voting, you get an additional vote" (Brago's Representative) is a forced slot; "you may vote an additional
    time" (Ballot Broker, Tivit, The Valeyard) an optional one. Both are cumulative, one slot per static."""
    forced: list[str] = []
    optional: list[str] = []
    for ability in _live_statics(state, "extra_vote"):
        if getattr(ability.source, "controller_id", None) != player_id:
            continue
        count = int(ability.params.get("count", 1))
        (optional if ability.params.get("optional") else forced).extend(
            [SLOT_OPTIONAL if ability.params.get("optional") else SLOT_FORCED] * count)
    return forced + optional


def extra_villainous_faces(state: "GameState", facing_id: str) -> int:
    """RULE 701.55c: how many *additional* times ``facing_id`` faces a villainous choice — one per
    ``extra_villainous_choice`` static controlled by one of that player's opponents (The Valeyard; cumulative)."""
    return sum(
        1 for ability in _live_statics(state, "extra_villainous_choice")
        if getattr(ability.source, "controller_id", None) not in (None, facing_id)
    )


def vote_group_members(
    state: "GameState", ballots: list[Any], controller_id: str, group: str,
) -> list["Player"]:
    """The players of ``group`` for a finished vote's ``ballots`` (``[voter_id, choice]`` pairs), in APNAP order.

    "Voted for a choice you voted for" / "didn't vote for" compare each opponent's ballots with the controller's whole
    set of choices, so an opponent with several votes can be in both the alike and the apart group."""
    if group not in VOTE_GROUPS:
        return []
    mine = {choice for voter, choice in ballots if voter == controller_id}

    def voted(pid: str, alike: bool) -> bool:
        return any(voter == pid and ((choice in mine) == alike) for voter, choice in ballots)

    members = []
    for player in state.living_players_apnap():
        if player.id == controller_id:
            if group == GROUP_YOU_AND_ALIKE:
                members.append(player)
        elif group == GROUP_OPPONENTS_APART and voted(player.id, False):
            members.append(player)
        elif group in (GROUP_OPPONENTS_ALIKE, GROUP_YOU_AND_ALIKE) and voted(player.id, True):
            members.append(player)
    return members
