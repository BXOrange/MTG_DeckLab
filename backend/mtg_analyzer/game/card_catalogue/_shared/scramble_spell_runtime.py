"""Runtime effects for the `scramble_spell` effect type(s), owned by the card catalogue (ENG-73 M4b)."""

from __future__ import annotations

import random
from typing import Any, Optional
from ...effects.core import EffectRegistry, GameContext, GameEffect
from ...targeting import TargetSpec


class ScrambleSpellEffect(GameEffect):
    """The "answer a spell, then dig its controller's library for a
    replacement they may cast free" family — Possibility Storm and Tibalt's
    Trickery, which differ only in *how* the original spell is answered and
    what predicate the dig uses.

    One atomic effect rather than a composition, for the reason the paired-
    clause effects in this file already document: every clause acts on the
    *same* spell and on **its controller** (never the effect's own
    controller), and the dig's predicate is derived from that spell — none
    of which a separate `counter` + `mill` + `dig_until` chain could thread
    between its members.

    ``answer`` is ``"counter"`` (Tibalt's Trickery) or ``"exile"``
    (Possibility Storm, whose "that player exiles it" is a zone change, not
    a counter — which is why it also gets around "can't be countered").
    ``mill_random_max``, when set, mills the spell's controller a random
    1..N first (Tibalt's Trickery's "choose 1, 2, or 3 at random" — genuine
    randomness the card itself demands, not an engine shortcut).

    The replacement card is *offered*, never force-cast: the hit gets the
    same exile free-cast window Rebound and Beseech the Mirror use, and a
    delayed trigger performs the printed "put it on the bottom of their
    library" fallback at the next end step if they don't take it.
    ``match`` picks the dig predicate: ``"different_name"`` (a nonland card
    not named like the answered spell) or ``"shares_card_type"`` (RULE
    205.2, read off the answered spell's own main types).
    """

    def __init__(
        self,
        answer: str = "counter",
        match: str = "different_name",
        mill_random_max: int = 0,
        card_types: Optional[list[str]] = None,
        source: Optional["GameObject"] = None,
    ) -> None:
        super().__init__(source)
        self.answer = answer
        self.match = match
        self.mill_random_max = int(mill_random_max)
        spell_filter: dict[str, Any] = {}
        if card_types:
            spell_filter["card_types"] = list(card_types)
        self.target_spec = TargetSpec(kind="spell", spell_filter=spell_filter or None)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        target = targets[0] if targets else None
        item = context.engine._stack_item_for(target)
        if item is None or item.obj is None:
            return
        spell = item.obj
        try:
            caster = context.state.player_by_id(item.controller_id)
        except (KeyError, ValueError):
            return
        # Snapshot before the spell leaves the stack — both the dig
        # predicate and the mill are about *that* spell and *its* controller.
        name = spell.name
        types = [t for t in spell.type_words if t != "permanent"]

        if self.answer == "exile":
            context.engine.move_spell_off_stack(item, "exile")
        else:
            context.engine.counter_spell(item)

        if self.mill_random_max > 0:
            context.mill(caster, random.randint(1, self.mill_random_max))

        if self.match == "shares_card_type":
            criteria: dict[str, Any] = {"type": types or ["__none__"]}
        else:
            criteria = {"not_name": name}
        context.engine.dig_until(
            caster,
            criteria,
            # "That player **may** cast that card without paying its mana
            # cost" — an offer, not a forced cast (see `_place_dig_hit`).
            hit_destination="cast_free_window",
            rest_destination="library_bottom_random",
        )


EffectRegistry.register(
    # Possibility Storm / Tibalt's Trickery: answer a spell, then dig its
    # *controller's* library for a replacement they may cast for free.
    "scramble_spell",
    lambda p: ScrambleSpellEffect(
        answer=p.get("answer", "counter"),
        match=p.get("match", "different_name"),
        mill_random_max=int(p.get("mill_random_max", 0) or 0),
        card_types=p.get("card_types"),
    ),
)
