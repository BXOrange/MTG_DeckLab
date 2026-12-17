"""Collect evidence (RULE 701.59) and forage (RULE 701.61): the graveyard picks a player makes (BUG-108).

Both are keyword actions that exile graveyard cards chosen by the player -- "any number of cards with total mana value N or
greater", "three cards or a Food". The effect form asks through the ordinary `choose_objects` chooser
(`RulesEngine._request_choose_objects`); the cost forms take the pick announced with the cast or activation
(RULE 601.2b, 602.2b) and validate it before anything is paid. A caller with nobody to ask (a headless engine call) falls back
to the old greedy pick, documented on each method.
"""
from __future__ import annotations

from typing import Any, Optional

from ...models.game.events import EventType, GameEvent
from ...models.game.game_object import GameObject
from ...models.game.player import Player
from .. import continuations, continuous

#: The kind label of a cast's "collect evidence" graveyard exile among its other exile costs (`_cast_exile_cost_sources`).
EVIDENCE_EXILE_SOURCE = "evidence"
#: The same cost as the alternative cost of a cast ("collect evidence 10 rather than pay the mana cost", RULE 118.9): it owes its
#: own graveyard cards, named with the cast like any other cost.
ALT_EVIDENCE_EXILE_SOURCE = "alt_evidence"
#: The exile-cost kinds that take every remaining announced card (`_split_exile_picks`): a total mana value, not a count.
EVIDENCE_EXILE_SOURCES = (EVIDENCE_EXILE_SOURCE, ALT_EVIDENCE_EXILE_SOURCE)
#: The same for a cast's "forage" cost (RULE 701.61a): three graveyard cards, or one Food instead.
FORAGE_EXILE_SOURCE = "forage"

#: `GameObject.type` of a Food permanent (RULE 205.3g, artifact subtype) -- the sacrifice half of forage.
FOOD_SUBTYPE = "Food"

#: RULE 701.61a: the graveyard half of forage always exiles exactly this many cards.
FORAGE_GRAVEYARD_CARDS = 3

#: Keyword actions `_request_choose_objects` finishes with an event once its picks are made (``keyword_action``).
KEYWORD_ACTION_COLLECT_EVIDENCE = "collect_evidence"
KEYWORD_ACTION_FORAGE = "forage"

#: The `forage` choice's two answers (RULE 701.61a: "exile three cards from your graveyard or sacrifice a Food").
FORAGE_WAY_FOOD = "food"
FORAGE_WAY_GRAVEYARD = "graveyard"

#: The key a reflexive "if you do" / "when you do" half carries on the event it names once the evidence is collected
#: (RULE 603.12): the same effect type runs again, this time for the part after the collecting.
EVIDENCE_COLLECTED = "evidence_collected"


def evidence_collected_event(event: Any) -> Any:
    """``event`` with `EVIDENCE_COLLECTED` set -- the firing event the reflexive half runs against."""
    if hasattr(event, "copy_with"):
        return event.copy_with(**{EVIDENCE_COLLECTED: True})
    return {**event, EVIDENCE_COLLECTED: True}


class GraveyardEvidenceMixin:
    """Collect evidence and forage, with the player's own picks."""

    # --- collect evidence ----------------------------------------------------------------------------------------------

    @staticmethod
    def _evidence_value(obj: GameObject) -> int:
        """The mana value a graveyard card counts for toward a collect-evidence total (RULE 701.59a, 202.3)."""
        return int(getattr(obj, "mana_value", 0) or 0)

    def _evidence_pool(
        self, player: Player, exclude: Optional[GameObject] = None, claimed: Optional[list[GameObject]] = None,
    ) -> list[GameObject]:
        """The graveyard cards that may be exiled to collect evidence. ``exclude`` is the spell or ability source being paid
        for: RULE 601.2h, a spell is on the stack while its costs are paid, so it can never pay for itself. ``claimed``
        are cards another exile cost of the same cast already takes (a card is exiled once)."""
        return [obj for obj in player.graveyard if obj is not exclude and obj not in (claimed or ())]

    def collect_evidence_possible(self, player: Player, amount: int, exclude: Optional[GameObject] = None) -> bool:
        """Whether ``player``'s graveyard holds cards whose **total mana value** is ``amount`` or greater (RULE 701.59a) --
        the affordability check shared by every "collect evidence N" cost site."""
        return sum(self._evidence_value(c) for c in self._evidence_pool(player, exclude)) >= amount

    def _evidence_selection(
        self, player: Player, amount: int, chosen_ids: Optional[list[int]], exclude: Optional[GameObject] = None,
        claimed: Optional[list[GameObject]] = None,
    ) -> Optional[list[GameObject]]:
        """The graveyard cards that collect evidence ``amount`` for ``player``, or ``None`` when they cannot.

        ``chosen_ids`` is the player's announced pick (RULE 601.2b): distinct cards of their own graveyard, total mana value
        ``amount`` or more -- an under-total pick or a foreign card is refused so nothing is paid. ``None`` is a caller with
        nobody to ask; the old rule of thumb stands in (the highest mana values first, so the fewest cards are spent).
        """
        pool = self._evidence_pool(player, exclude, claimed)
        if chosen_ids is None:
            picked: list[GameObject] = []
            running = 0
            for card in sorted(pool, key=self._evidence_value, reverse=True):
                if running >= amount:
                    break
                picked.append(card)
                running += self._evidence_value(card)
            return picked if running >= amount else None
        if len(set(chosen_ids)) != len(chosen_ids):
            return None
        by_id = {obj.instance_id: obj for obj in pool}
        if any(instance_id not in by_id for instance_id in chosen_ids):
            return None
        picked = [by_id[instance_id] for instance_id in chosen_ids]
        return picked if sum(self._evidence_value(c) for c in picked) >= amount else None

    def _split_exile_picks(
        self, player: Player, sources: list[tuple[str, int, Any]], picks: Optional[list[int]],
    ) -> list[Optional[list[int]]]:
        """One announced ``graveyard_exile_choices`` list answers every graveyard-exile cost of a cast, in the order
        `_cast_exile_cost_sources` lists them (RULE 601.2b, 601.2h): a fixed-count cost takes its count, a forage takes one id
        when that is a Food it could sacrifice and three otherwise, and a collect-evidence cost takes the rest -- or, with a
        second one behind it (Conspiracy Unraveler's alternative cost on a spell with its own), the picks up to its total.
        ``None`` (a caller with nobody to ask) leaves every cost to its own fallback. A list that is too long for the costs
        raises, so nothing is paid on a muddled answer."""
        if picks is None:
            return [None] * len(sources)
        remaining = list(picks)
        parts: list[Optional[list[int]]] = []
        foods = {o.instance_id for o in self._forage_foods(player)}
        values = {o.instance_id: self._evidence_value(o) for o in player.graveyard}
        for position, (kind, count, _filter) in enumerate(sources):
            if kind in EVIDENCE_EXILE_SOURCES:
                take = len(remaining)
                if position < len(sources) - 1:
                    take = running = 0
                    while take < len(remaining) and running < count:
                        running += values.get(remaining[take], 0)
                        take += 1
            elif kind == FORAGE_EXILE_SOURCE:
                take = 1 if remaining and remaining[0] in foods else FORAGE_GRAVEYARD_CARDS
            else:
                take = count
                if not remaining and parts:
                    # An answer that names only the earlier flat-count costs leaves a later flat-count cost to the engine's
                    # own pick, as it always has (BUG-54); forage and evidence, whose pick is the point, are never guessed.
                    parts.append(None)
                    continue
            parts.append(remaining[:take])
            remaining = remaining[take:]
        if remaining:
            raise ValueError("Choose distinct other cards from your graveyard to pay the exile cost "
                             "(more cards were chosen than the exile costs of this cast ask for)")
        return parts

    def collect_evidence(
        self, player: Player, amount: int, chosen: Optional[list[GameObject]] = None,
    ) -> bool:
        """RULE 701.59a: exile cards from ``player``'s graveyard whose total mana value is ``amount`` or greater, then fire
        `EventType.COLLECTED_EVIDENCE` (701.59b -- process-complete, fired even if ``amount`` was 0). Returns whether the
        exile met the threshold.

        ``chosen`` is the player's validated pick (`_evidence_selection`); without one the highest mana values go first. A
        resolving effect asks the player instead (`_request_collect_evidence`).
        """
        picked = chosen if chosen is not None else (self._evidence_selection(player, amount, None) or [])
        met = sum(self._evidence_value(c) for c in picked) >= amount
        with self.state.simultaneous():  # RULE 701.59a / 603.2c: one exile action, one batch
            for card in picked:
                self.exile(card)
        self._finish_keyword_action(player, KEYWORD_ACTION_COLLECT_EVIDENCE, amount)
        return met

    def _request_collect_evidence(self, player: Player, amount: int, source: Optional[GameObject] = None) -> bool:
        """RULE 701.59a at resolution (an effect, or a cost paid as an effect resolves): ``player`` chooses which graveyard
        cards to exile, any number with total mana value ``amount`` or more. Returns whether the action can be taken at all
        (the graveyard reaches the total); the pick itself may still be pending (`pending_choice`)."""
        if not self.collect_evidence_possible(player, amount):
            return False
        pool = self._evidence_pool(player)
        self._request_choose_objects(
            player, pool, "exile", count=len(pool), source=source,
            prompt=f"Beweise sammeln {amount}: Karten aus deinem Friedhof exilieren",
            minimum_total_mana_value=amount, keyword_action=KEYWORD_ACTION_COLLECT_EVIDENCE,
        )
        return True

    def _finish_keyword_action(self, player: Player, keyword_action: Optional[str], amount: int = 0) -> None:
        """The event that ends a keyword action whose picks were made through `_request_choose_objects`."""
        if keyword_action == KEYWORD_ACTION_COLLECT_EVIDENCE:
            self.state.fire_event(GameEvent(
                EventType.COLLECTED_EVIDENCE, player_id=player.id, controller_id=player.id, amount=amount,
            ))
        elif keyword_action == KEYWORD_ACTION_FORAGE:
            self.state.fire_event(GameEvent(EventType.FORAGED, player_id=player.id, controller_id=player.id))

    # --- forage --------------------------------------------------------------------------------------------------------

    def _forage_foods(self, player: Player) -> list[GameObject]:
        """The Foods ``player`` could sacrifice to forage (RULE 701.61a, 701.17)."""
        return [
            o for o in self.state.permanents_controlled_by(player.id)
            if continuous.has_subtype(o, FOOD_SUBTYPE) and not o.cant_be_sacrificed_this_turn
        ]

    def _forage_graveyard_pool(
        self, player: Player, exclude: Optional[GameObject] = None, claimed: Optional[list[GameObject]] = None,
    ) -> list[GameObject]:
        """The graveyard cards a forage may exile (``exclude``: the spell being cast, RULE 601.2h)."""
        return [obj for obj in player.graveyard if obj is not exclude and obj not in (claimed or ())]

    def forage_possible(self, player: Player, exclude: Optional[GameObject] = None) -> bool:
        """Whether ``player`` could forage right now (RULE 701.61a) -- three cards in their graveyard to exile, or a Food they
        control to sacrifice."""
        return len(self._forage_graveyard_pool(player, exclude)) >= FORAGE_GRAVEYARD_CARDS or bool(self._forage_foods(player))

    def _forage_selection(
        self, player: Player, food_id: Optional[int], graveyard_ids: Optional[list[int]],
        exclude: Optional[GameObject] = None, claimed: Optional[list[GameObject]] = None,
    ) -> Optional[tuple[Optional[GameObject], list[GameObject]]]:
        """The validated announced forage pick: ``(Food, [])`` for the sacrifice or ``(None, three cards)`` for the exile;
        ``None`` when the pick is neither (both given, a card or Food that is not the player's, a wrong number)."""
        if food_id is not None and graveyard_ids:
            return None
        if food_id is not None:
            food = next((o for o in self._forage_foods(player) if o.instance_id == food_id), None)
            return (food, []) if food is not None else None
        if graveyard_ids:
            ids = list(graveyard_ids)
            by_id = {o.instance_id: o for o in self._forage_graveyard_pool(player, exclude, claimed)}
            if len(ids) != FORAGE_GRAVEYARD_CARDS or len(set(ids)) != len(ids) or any(i not in by_id for i in ids):
                return None
            return None, [by_id[i] for i in ids]
        return None

    def _forage_selection_from_picks(
        self, player: Player, picks: list[int], exclude: Optional[GameObject] = None,
    ) -> Optional[tuple[Optional[GameObject], list[GameObject]]]:
        """The announced forage of an activation (RULE 602.2b): one id list, a Food the player controls (sacrificed) or three
        graveyard cards (exiled), validated by `_forage_selection`; ``None`` when it is neither."""
        foods = {o.instance_id for o in self._forage_foods(player)}
        if picks and picks[0] in foods:
            return self._forage_selection(player, picks[0], list(picks[1:]) or None, exclude)
        return self._forage_selection(player, None, list(picks), exclude)

    def forage(
        self, player: Player, food: Optional[GameObject] = None, graveyard: Optional[list[GameObject]] = None,
    ) -> bool:
        """RULE 701.61a: ``player`` exiles three cards from their graveyard **or** sacrifices a Food. Fires
        `EventType.FORAGED` afterwards (701.61b -- process-complete, fired even if neither was possible). Returns whether
        either option was actually carried out.

        ``food`` / ``graveyard`` are the player's validated announced pick (`_forage_selection`). Without either, a caller
        with nobody to ask gets the old rule of thumb: a Food is sacrificed when one is controlled (keeping the three
        graveyard cards), otherwise the three oldest graveyard cards go. A resolving effect asks the player instead
        (`_request_forage`).
        """
        did = False
        if food is None and not graveyard:
            foods = self._forage_foods(player)
            if foods:
                food = foods[0]
            elif len(player.graveyard) >= FORAGE_GRAVEYARD_CARDS:
                graveyard = list(player.graveyard)[:FORAGE_GRAVEYARD_CARDS]
        if food is not None:
            self.put_into_graveyard(food)  # RULE 701.17 sacrifice
            did = True
        elif graveyard:
            with self.state.simultaneous():  # RULE 603.2c: one exile action, one batch
                for card in graveyard:
                    self.exile(card)
            did = True
        self.state.fire_event(GameEvent(EventType.FORAGED, player_id=player.id, controller_id=player.id))
        return did

    def _request_forage(self, player: Player, source: Optional[GameObject] = None) -> bool:
        """RULE 701.61a at resolution: ``player`` chooses between exiling three cards of their graveyard and sacrificing a
        Food, and then which cards / which Food. Nothing is asked where there is one way and one pick (exactly three graveyard
        cards, a single Food). Returns whether forage can be done at all."""
        foods = self._forage_foods(player)
        graveyard = self._forage_graveyard_pool(player)
        can_exile = len(graveyard) >= FORAGE_GRAVEYARD_CARDS
        if not foods and not can_exile:
            return False
        if foods and can_exile:
            self.open_choice({
                "kind": "forage", "player_id": player.id, "source_id": getattr(source, "instance_id", None),
                "prompt": "Nahrungssuche: eine Nahrung opfern oder drei Karten aus deinem Friedhof exilieren?",
                "options": [
                    {"id": FORAGE_WAY_FOOD, "label": "Eine Nahrung opfern"},
                    {"id": FORAGE_WAY_GRAVEYARD, "label": "Drei Karten aus dem Friedhof exilieren"},
                ],
            })
            return True
        self._forage_way(player, FORAGE_WAY_FOOD if foods else FORAGE_WAY_GRAVEYARD, source)
        return True

    @continuations.choice("forage", answer=continuations.ANSWER_STR, rule="701.61a")
    def _resume_forage(self, choice: dict[str, Any], answer: Optional[str]) -> None:
        """Answer the forage choice: the way (Food or graveyard) is mandatory; the pick that follows is its own question."""
        if answer not in (FORAGE_WAY_FOOD, FORAGE_WAY_GRAVEYARD):
            self.state.pending_choice = choice
            raise ValueError("Choose to sacrifice a Food or to exile three cards from the graveyard")
        player = self.state.player_by_id(choice["player_id"])
        self._forage_way(player, answer, self._object_by_instance_id(choice.get("source_id")))

    def _forage_way(self, player: Player, way: str, source: Optional[GameObject]) -> None:
        """Make the pick of one forage way (`_request_choose_objects` forces a single option, asks among several)."""
        if way == FORAGE_WAY_FOOD:
            self._request_choose_objects(
                player, self._forage_foods(player), "sacrifice", count=1, source=source,
                prompt="Nahrungssuche: Nahrung zum Opfern wählen", keyword_action=KEYWORD_ACTION_FORAGE,
            )
        else:
            self._request_choose_objects(
                player, self._forage_graveyard_pool(player), "exile", count=FORAGE_GRAVEYARD_CARDS, source=source,
                prompt="Nahrungssuche: Karten aus deinem Friedhof exilieren", keyword_action=KEYWORD_ACTION_FORAGE,
            )
