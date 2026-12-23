from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _satoru_the_infiltrator() -> list[AbilitySpec]:
    """Menace
    Whenever Satoru and/or one or more other nontoken creatures you control enter, if none of them were cast or no
    mana was spent to cast them, draw a card.

    PAR-353 batch 7. Menace is the keyword catalogue's. RULE 603.2c: one batch trigger over your nontoken creatures
    entering (Satoru himself included, so ``other`` is false), firing once per simultaneous entry. RULE 603.4's
    intervening-if is the batch key ``none_cast_with_mana``: no matched member may be a creature spell that had mana
    spent on it (RULE 601.2h; the ENTERS event carries ``mana_spent_to_cast`` and ``cast_from_zone``), so a creature
    cast for free, put onto the battlefield, or entering from a token effect still draws, while a normally cast one does
    not. The gate covers the whole batch, not each member separately.
    """
    return [
        AbilitySpec("triggered", [EffectSpec("draw", {"count": 1})], trigger={
            "event": "EVENT_BATCH",
            "condition": {"subject": "group", "controller": "you", "other": False,
                          "filter": {"card_type": "creature", "nontoken": True}},
            "batch": {"of": EventType.ENTERS_BATTLEFIELD, "min": 1, "none_cast_with_mana": True},
        }),
    ]


register("Satoru, the Infiltrator", _satoru_the_infiltrator)
