"""Dance with Calamity: the player decides after every exiled card whether to go on (RULE 608.2d, BUG-108).

"As many times as you choose, you may exile the top card of your library. If the total mana value of the cards exiled this way
is 13 or less, you may cast any number of spells from among those cards without paying their mana costs." Each exile is its own
"go on or stop" question (the top card stays unseen until it is exiled); stopping runs the "if" clause once, and the casts are the
ordinary resolution-time cast offer (`_request_resolution_play`, RULE 608.2g), offered again after every cast.
"""
from __future__ import annotations

from typing import Any, Optional

from ...models.game.game_object import GameObject
from ...models.game.player import Player
from .. import continuations

#: The `exile_gamble` choice's answer that exiles the next top card; anything that stops is the ordinary decline.
EXILE_GAMBLE_GO_ON = "exile"
#: RULE 608.2d: the printed total-mana-value ceiling of the casting clause (Dance with Calamity).
DANCE_WITH_CALAMITY_BUDGET = 13


class ExileGambleMixin:
    """The repeatable "you may exile the top card of your library" question."""

    def _request_exile_gamble(
        self, player: Player, source: Optional[GameObject], budget: int = DANCE_WITH_CALAMITY_BUDGET,
        exiled_ids: Optional[list[int]] = None,
    ) -> None:
        """Ask ``player`` whether to exile another top card (nothing is asked once the library is empty: there is nothing
        to go on with), or, once they stop, offer the free casts when the running total is within ``budget``."""
        exiled_ids = list(exiled_ids or [])
        total = sum(self._object_by_instance_id(iid).mana_value for iid in exiled_ids)
        if not player.library:
            self._finish_exile_gamble(player, source, budget, exiled_ids, total)
            return
        self.open_choice({
            "kind": "exile_gamble", "player_id": player.id, "source_id": getattr(source, "instance_id", None),
            "budget": budget, "exiled_ids": exiled_ids, "total_mana_value": total,
            "prompt": f"Die oberste Karte deiner Bibliothek exilieren? (Bisher Manawert {total}, Grenze {budget})",
            "options": [
                {"id": EXILE_GAMBLE_GO_ON, "label": "Oberste Karte exilieren"},
                {"id": "decline", "label": "Aufhören"},
            ],
        })

    @continuations.choice("exile_gamble", answer=continuations.ANSWER_STR, rule="608.2d")
    def _resume_exile_gamble(self, choice: dict[str, Any], answer: Optional[str]) -> None:
        """One answer of the gamble: go on (exile the top card, ask again) or stop (the casting clause)."""
        player = self.state.player_by_id(choice["player_id"])
        source = self._object_by_instance_id(choice.get("source_id"))
        exiled_ids = list(choice["exiled_ids"])
        if answer == EXILE_GAMBLE_GO_ON:
            exiled_ids.append(self._exile_library_top(player).instance_id)
            self._request_exile_gamble(player, source, choice["budget"], exiled_ids)
            return
        if not continuations.is_decline(answer):
            self.state.pending_choice = choice
            raise ValueError("Choose to exile the top card or to stop")
        self._finish_exile_gamble(player, source, choice["budget"], exiled_ids, choice["total_mana_value"])

    def _finish_exile_gamble(
        self, player: Player, source: Optional[GameObject], budget: int, exiled_ids: list[int], total: int,
    ) -> None:
        """RULE 608.2d: "if the total mana value ... is ``budget`` or less, you may cast any number of spells from among
        those cards" -- offered again after each cast; a card nobody casts stays exiled."""
        if total > budget:
            return
        cards = [obj for obj in map(self._object_by_instance_id, exiled_ids) if obj is not None and not obj.card.is_land]
        self._request_resolution_play(
            player, cards, zone="exile", free=True, only_spells=True, repeat=True, mandatory=False, source=source,
            prompt="Dance with Calamity: einen der exilierten Zauber kostenlos wirken",
        )
