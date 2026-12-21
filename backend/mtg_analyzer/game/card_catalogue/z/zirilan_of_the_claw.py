from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _zirilan_of_the_claw() -> list[AbilitySpec]:
    """{1}{R}{R}, {T}: Search your library for a Dragon permanent card, put that card onto the battlefield, then shuffle. That Dragon gains haste until end of turn. Exile it at the beginning of the next end step.

    PAR-342. A `search` onto the battlefield whose ``then_specs`` run once the found card is in play (RULE 608.2c): a
    haste `pump` on it and a delayed end-step exile of that same permanent (RULE 603.7, `create_delayed_trigger`
    capturing it). The delayed trigger is a ``then_specs`` step, not a sibling effect, because the search is an
    interactive choice and a sibling would be created before the card is found (and capture nothing).
    """
    return [
        AbilitySpec("activated", [
            EffectSpec("search", {"criteria": {"type": "dragon", "or": [{"type": [
                "creature", "artifact", "enchantment", "land", "planeswalker", "battle"]}]},
                "destination": "battlefield",
                "then_specs": [
                    {"type": "pump", "params": {"keywords": ["haste"], "previous_subject": True}},
                    {"type": "create_delayed_trigger", "params": {
                        "step": "end", "scope": "any", "capture": "previous_or_self",
                        "effects": [{"type": "exile_specific", "params": {}}]}},
                ]}),
        ], cost={"text": "{1}{R}{R}, {T}"}),
    ]


register('Zirilan of the Claw', _zirilan_of_the_claw)
