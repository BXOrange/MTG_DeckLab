from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: "Copy target instant or sorcery spell you control." / "copy that spell twice instead" when cast from a graveyard.
_COPIES = 1
_COPIES_FROM_GRAVEYARD = 2


def _increasing_vengeance() -> list[AbilitySpec]:
    """Copy target instant or sorcery spell you control. If this spell was cast from a graveyard, copy that spell twice
    instead. You may choose new targets for the copies.
    Flashback {3}{R}{R} (You may cast this card from your graveyard for its flashback cost. Then exile it.)

    PAR-353: Lutri's `copy_spell` over a spell pool scoped to your own spells (RULE 115.4a, excluding this spell itself, which
    is not on the stack as a target of itself) with ``choose_new_targets`` (RULE 707.10c). The number of copies is an `if`
    amount on the spell's own cast origin (`source_cast_from_zone`, RULE 601.2a), the same read Increasing Devotion's
    "ten instead" uses; `CopySpellEffect.count` accepts an amount node for it. Flashback is the keyword catalogue's own
    synthesized ability (RULE 702.34)."""
    return [
        AbilitySpec("spell_effect", [EffectSpec("copy_spell", {
            "choose_new_targets": True, "card_types": ["instant", "sorcery"],
            "count": {"kind": "if", "condition": {"kind": "source_cast_from_zone", "zone": "graveyard"},
                      "then": _COPIES_FROM_GRAVEYARD, "otherwise": _COPIES},
            "target_kind": {"pools": [{"object": "spell", "zone": "stack", "scope": "you", "exclude_source": True,
                                       "targetable": False, "honours": ["spell_filter"]}]},
        })]),
    ]


register("Increasing Vengeance", _increasing_vengeance)
