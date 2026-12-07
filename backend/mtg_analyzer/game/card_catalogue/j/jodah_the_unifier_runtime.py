"""Runtime effects for the `legendary_spell_free_dig` effect type(s), owned by the card catalogue (ENG-73 M4b)."""

from __future__ import annotations

from typing import Any, Optional
from ...effects.core import EffectRegistry, GameContext, GameEffect, _controller_of


class LegendarySpellFreeDigEffect(GameEffect):
    """"Whenever you cast a legendary spell from your hand, exile cards from
    the top of your library until you exile a legendary nonland card with
    lesser mana value. You may cast that card without paying its mana
    cost. Put the rest on the bottom of your library in a random order."
    (MEC-43 round 4D, Jodah, the Unifier) — the free-cast dig family's
    "legendary"-qualified member: `RulesEngine.dig_until` (the cascade/
    Possibility Storm-shaped generalized dig, criteria + both destinations
    parameterized) with a criteria dict built fresh from *this firing's
    own* `GameContext.trigger_event` (RULE 603.1 — the just-cast spell's
    own mana value, read off `EventType.SPELL_CAST`'s existing
    ``mana_value`` key) rather than a literal/selector amount the way
    every other `dig_until` caller supplies one. Unlike `ScrambleSpellEffect`
    (Possibility Storm/Tibalt's Trickery) the triggering spell is never
    answered — it resolves completely normally; only the dig for a
    *replacement* card is new behaviour here, so this needs no
    `target_spec` at all.
    """

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = _controller_of(self.source, context)
        event = context.trigger_event or {}
        mana_value = event.get("mana_value")
        if player is None or mana_value is None:
            return
        criteria = {
            "type": ["Legendary"],
            "without_type": ["Land"],
            "max_mana_value": mana_value - 1,
        }
        context.engine.dig_until(
            player, criteria,
            hit_destination="cast_free_window",
            rest_destination="library_bottom_random",
        )


EffectRegistry.register(
    # RULE 603.1 (MEC-43 round 4D, Jodah, the Unifier): "whenever you cast
    # a legendary spell from your hand, exile cards from the top of your
    # library until you exile a legendary nonland card with lesser mana
    # value. You may cast that card without paying its mana cost. Put the
    # rest on the bottom of your library in a random order."
    "legendary_spell_free_dig",
    lambda p: LegendarySpellFreeDigEffect(),
)
