from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: The permanent types whose countered ability makes its permanent lose all abilities (printed).
_AFFECTED_TYPES = ["artifact", "creature", "planeswalker"]


def _tishana_s_tidebinder() -> list[AbilitySpec]:
    """Flash
    When Tishana's Tidebinder enters, counter up to one target activated or triggered ability. If an ability of an artifact, creature, or planeswalker is countered this way, that permanent loses all abilities for as long as Tishana's Tidebinder remains on the battlefield. (Mana abilities can't be targeted.)

    — PAR-353 batch 5. Flash is a keyword. The ETB counters an ability (RULE 701.5b) with zero or one target
    (``optional``, RULE 601.2c "up to one"). When the countered ability's source is an artifact, creature or planeswalker on the
    battlefield, `counter_ability` exposes that permanent as "that permanent" (``expose_source_types``); the next clause
    gives it `remove_all_abilities` (RULE 613.1f, layer 6) for as long as this Tidebinder remains on the battlefield
    (RULE 611.2b: a ``for_as_long_as`` duration that ends for good, bound to this exact object, RULE 400.7).
    """
    return [
        AbilitySpec("keyword", [], keyword={"name": "flash"}),
        AbilitySpec(
            "triggered",
            [EffectSpec("counter_ability", {"optional": True, "expose_source_types": list(_AFFECTED_TYPES)}),
             EffectSpec("grant_until", {
                 "previous_subject": True, "referent": "created", "duration": "for_as_long_as",
                 "condition": {"kind": "source_on_battlefield"},
                 "static": {"type": "remove_all_abilities", "params": {}},
             })],
            trigger={"event": EventType.ENTERS_BATTLEFIELD, "condition": {"subject": "self"}},
            raw_text="when ~ enters, counter up to 1 target activated or triggered ability. if an ability of an "
                     "artifact, creature, or planeswalker is countered this way, that permanent loses all abilities for "
                     "as long as ~ remains on the battlefield.",
        ),
    ]


register("Tishana's Tidebinder", _tishana_s_tidebinder)
