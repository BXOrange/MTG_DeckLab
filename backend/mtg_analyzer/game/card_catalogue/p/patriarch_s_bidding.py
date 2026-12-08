from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register
from . import patriarch_s_bidding_runtime  # noqa: F401  (registers this card's runtime effect type)


def _patriarch_s_bidding() -> list[AbilitySpec]:
    """Each player chooses a creature type. Each player returns all creature cards of a type chosen this way from their graveyard to the battlefield.

    — PAR-336. One resolution-time effect: every living player names a type in APNAP order (RULE 101.4), then all
    the creature cards of any of those types return at once from their owners' graveyards (RULE 608.2c, 400.7). No
    existing choice stamps more than one answer, so the effect keeps the picks in its own choice frame. Authored
    rather than parsed because no other card shares the "type chosen this way" group-return shape.
    """
    return [AbilitySpec("spell_effect", [EffectSpec("each_player_chooses_type_return_all", {})])]


register("Patriarch's Bidding", _patriarch_s_bidding)
