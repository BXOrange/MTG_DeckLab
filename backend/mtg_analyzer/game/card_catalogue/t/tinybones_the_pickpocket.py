from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _tinybones_the_pickpocket() -> list[AbilitySpec]:
    """Deathtouch
    Whenever Tinybones deals combat damage to a player, you may cast target nonland permanent card from that player's graveyard, and mana of any type can be spent to cast that spell.

    PAR-353 batch 1. Deathtouch is the keyword's. The trigger targets a nonland permanent card in the damaged player's
    graveyard (``that_player_graveyard`` scope, RULE 115.1) and, on resolution, offers the cast during the resolution
    (RULE 608.2g: it cannot be cast later) through the targeted graveyard cast window with its own mana cost paid
    (``free`` False), no exile rider (nothing is printed) and ``mana_wildcard`` (RULE 609.4: mana of any type may pay).
    """
    return [
        AbilitySpec(
            "triggered",
            [EffectSpec("cast_graveyard_instant_sorcery_free_exile", {
                "target_kind": "that_player_graveyard_nonland_permanent",
                "free": False, "exile_instead": False, "mana_wildcard": "type",
            })],
            trigger={"event": EventType.DAMAGE, "condition": {"subject": "self"},
                     "filter": {"combat": True, "is_player": True}},
        ),
    ]


register("Tinybones, the Pickpocket", _tinybones_the_pickpocket)
