"""RULE 609.4b player-wide mana-spend restriction (Celestial Dawn).

"You may spend other mana only as though it were colorless mana" restricts how a player *spends* mana, so it lives on
the player's `ManaPool` (`colorless_except`) and is honoured by every `can_pay`/`pay` call (casting, activation costs,
alternative/additional costs, X, hybrid, Phyrexian, ward/tax payments) rather than by threading a parameter through each
caller. `continuous.recompute` re-stamps it on every pass, so it ends the moment the source leaves the battlefield.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .game_state import GameState

#: The `StaticAbility.layer` of the restriction (not a RULE 613 layer; see `continuous._NON_RULE_613_LAYERS`).
MANA_SPEND_RESTRICTION_LAYER = "mana_spend_restriction"


def refresh_mana_spend_restrictions(state: "GameState") -> None:
    """Stamp each player's pool with the colors still spendable as any color under the statics they control
    (the intersection when several apply: each restriction must be satisfied), or ``None`` when there is none."""
    from . import continuous  # function-scoped: continuous imports this module

    exempt: dict[str, frozenset[str]] = {}
    for ability in continuous._battlefield_static_abilities(state):
        if ability.layer != MANA_SPEND_RESTRICTION_LAYER:
            continue
        owner = getattr(ability.source, "controller_id", None)
        colors = frozenset(ability.params.get("colors") or ())
        exempt[owner] = exempt[owner] & colors if owner in exempt else colors
    for player in state.players:
        player.mana_pool.colorless_except = exempt.get(player.id)
