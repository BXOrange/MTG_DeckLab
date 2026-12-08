from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _liberator_urza_s_battlethopter() -> list[AbilitySpec]:
    "Flash\nFlying\nYou may cast colorless spells and artifact spells as though they had flash.\nWhenever you cast a spell, if the amount of mana spent to cast that spell is greater than Liberator's power, put a +1/+1 counter on Liberator."
    return [
        AbilitySpec(
            'static',
            [EffectSpec('flash_permission', {"type_filter": ['colorless', 'artifact']})],
            raw_text='you may cast colorless spells and artifact spells as though they had flash.',
        ),
        # RULE 603.4: intervening "if" asked on resolution; the Increment condition with the power-only stat.
        AbilitySpec(
            'triggered',
            [EffectSpec("add_counters", {"kind": "+1/+1", "amount": 1, "target_kind": None},
                        condition={"kind": "cast_mana_exceeds_source_stat", "stat": "power"})],
            trigger={"event": EventType.SPELL_CAST, "condition": {"subject": "you"}},
            raw_text="whenever you cast a spell, if the amount of mana spent to cast that spell is greater than ~'s power, put a +1/+1 counter on ~.",
        ),
    ]


register("Liberator, Urza's Battlethopter", _liberator_urza_s_battlethopter)
