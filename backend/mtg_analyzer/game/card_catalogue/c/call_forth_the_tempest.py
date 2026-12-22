from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _call_forth_the_tempest() -> list[AbilitySpec]:
    """Cascade, cascade (When you cast this spell, exile cards from the top of your library until you exile a nonland card that costs less. You may cast it without paying its mana cost. Put the exiled cards on the bottom of your library in a random order. Then do it again.)
    Call Forth the Tempest deals damage to each creature your opponents control equal to the total mana value of other spells you've cast this turn.

    PAR-353 batch 1. Cascade is the keyword catalogue's (two instances, two cast triggers, RULE 702.85c). The damage is a
    group `damage` over the creatures your opponents control whose amount is an `event_count` tally of this turn's
    `SPELL_CAST` events of your own other spells (``other`` leaves out this spell, RULE 109.1) summing each event's
    ``mana_value`` (new ``sum_field``). The cascaded spells were cast (free, but cast), so they count (RULE 702.85a); the
    amount is read once as the spell resolves (RULE 608.2h).
    """
    return [
        AbilitySpec("spell_effect", [EffectSpec("damage", {
            "amount": {"kind": "event_count", "sum_field": "mana_value", "trigger": {
                "event": "SPELL_CAST", "condition": {"subject": "group", "controller": "you", "other": True}}},
            "group": {"zone": "battlefield", "of": "opponents", "filter": {"card_type": "creature"}},
        })]),
    ]


register("Call Forth the Tempest", _call_forth_the_tempest)
