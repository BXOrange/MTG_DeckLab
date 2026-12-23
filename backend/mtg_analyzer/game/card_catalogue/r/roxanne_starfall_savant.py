from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _roxanne_starfall_savant() -> list[AbilitySpec]:
    """Whenever Roxanne enters or attacks, create a tapped colorless artifact token named Meteorite with "When this token
    enters, it deals 2 damage to any target" and "{T}: Add one mana of any color."
    Whenever you tap an artifact token for mana, add one mana of any type that artifact token produced.

    PAR-353 batch 6. The first ability is the parser's own claim (reproduced). The second is Kinnan's RULE 605.1b
    triggered mana ability: `mirror_produced_mana` reads the firing `TAPPED_FOR_MANA` event's ``produced`` types
    (a real choice when the tap produced several), with the group subject narrowed to artifact *tokens* you control
    (``is_token``, RULE 111.9). Roxanne's own Meteorite taps for any color, so it adds a second mana of the color
    chosen for it.
    """
    return [
        AbilitySpec(
            "triggered",
            [EffectSpec("create_token", {
                "count": 1, "token_name": "Meteorite", "colors": [], "subtypes": [],
                "oracle_text": "When ~ enters, it deals 2 damage to any target\n{T}: Add one mana of any color",
                "tapped": True,
            })],
            trigger={"event": [EventType.ENTERS_BATTLEFIELD, EventType.ATTACKS], "condition": {"subject": "self"}},
        ),
        AbilitySpec(
            "triggered",
            [EffectSpec("mirror_produced_mana", {"count": 1})],
            trigger={
                "event": EventType.TAPPED_FOR_MANA,
                "condition": {"subject": "group", "controller": "you", "type": "artifact", "is_token": True},
                "mana_ability": True,
            },
        ),
    ]


register("Roxanne, Starfall Savant", _roxanne_starfall_savant)
