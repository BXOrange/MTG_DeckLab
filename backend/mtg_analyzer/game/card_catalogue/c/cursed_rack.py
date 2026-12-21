from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _cursed_rack() -> list[AbilitySpec]:
    """As this artifact enters, choose an opponent.
    The chosen player's maximum hand size is four.

    RULE 402.2 / 614.12: the chosen opponent is stamped on the source as it enters (`chosen_player_id`) and stays
    chosen when the Rack changes controllers; `hand_size_set` with ``affects="chosen_player"`` reads that stamp.
    """
    return [
        AbilitySpec("enter_replacement", [EffectSpec("choose_opponent_on_enter", {})]),
        AbilitySpec("static", [EffectSpec("hand_size_set", {"affects": "chosen_player", "amount": 4})]),
    ]


register("Cursed Rack", _cursed_rack)
