from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _zellix_sanity_flayer() -> list[AbilitySpec]:
    """Whenever a player mills one or more creature cards, you create a 1/1 black Horror creature token.

    — PAR-353 batch 5. A `CARDS_MILLED` trigger for any player (``subject: player, scope: any``; RULE 701.17a: one event per
    mill instruction) whose ``milled_card_type`` is creature: the trigger checks the instruction's last-known card snapshots
    (RULE 603.10a) for a creature card that really reached the graveyard, so it fires once per mill instruction however many
    creature cards it moved, as "one or more" prints. The token is a 1/1 black Horror creature (RULE 111.4) for Zellix's
    controller.
    """
    return [AbilitySpec(
        "triggered",
        [EffectSpec("create_token", {"count": 1, "power": 1, "toughness": 1, "colors": ["B"],
                                     "subtypes": ["Horror"], "token_name": "Horror"})],
        trigger={"event": "CARDS_MILLED", "condition": {"subject": "player", "scope": "any"},
                 "milled_card_type": "creature"},
        raw_text="whenever a player mills 1 or more creature cards, you create a 1/1 black horror creature token.",
    )]


register("Zellix, Sanity Flayer", _zellix_sanity_flayer)
