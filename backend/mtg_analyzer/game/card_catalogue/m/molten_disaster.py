from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _molten_disaster() -> list[AbilitySpec]:
    """Kicker {R} (You may pay an additional {R} as you cast this spell.)
    If this spell was kicked, it has split second. (As long as this spell is on the stack, players can't cast spells or activate abilities that aren't mana abilities.)
    Molten Disaster deals X damage to each creature without flying and each player.

    PAR-342. Kicker and the damage are the parser's own reading. "If this spell was kicked, it has split second" is a
    `grant_spell_keyword` limited to its own spell (``is_reference``): it grants the keyword to the spell that carries it (RULE 702.61a), while that
    spell is on the stack (RULE 611.3a), gated by the ``kicked`` condition read off the spell itself (RULE 702.33b).
    """
    return [
        AbilitySpec("spell_effect", [EffectSpec("damage", {
            "group": {"zone": "battlefield", "of": "any", "filter": {"card_type": "creature", "without_keyword": "flying"}},
            "group_and_players": "each_player", "amount": "x",
        })]),
        AbilitySpec("static", [EffectSpec("grant_spell_keyword", {
            "keywords": ["split_second"], "spell_filter": {"is_reference": True}, "active_if": {"kind": "kicked", "min": 1},
        })]),
    ]


register("Molten Disaster", _molten_disaster)
