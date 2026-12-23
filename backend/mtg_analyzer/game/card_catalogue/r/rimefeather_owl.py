from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _rimefeather_owl() -> list[AbilitySpec]:
    """Flying
    Rimefeather Owl's power and toughness are each equal to the number of snow permanents on the battlefield.
    {1}{S}: Put an ice counter on target permanent.
    Permanents with ice counters on them are snow.

    MEC-195. Flying, the power/toughness CDA and the counter ability are the parser's claims. The last line is a layer-4
    `type_change` ``add_supertypes`` over every permanent that has an ice counter (``has_counter_kind``; RULE 205.4g,
    613.1d), whether or not this Owl put the counter there (ruling 2006-07-15). The Owl counts itself as snow.
    """
    return [
        AbilitySpec(
            'static',
            [EffectSpec('pt_cda', {"affects": 'self', "power_count": {'zone': 'battlefield', 'of': 'any', 'filter': {'snow': True}}, "toughness_count": {'zone': 'battlefield', 'of': 'any', 'filter': {'snow': True}}})],
            raw_text="~'s power and toughness are each equal to the number of snow permanents on the battlefield.",
        ),
        AbilitySpec(
            'activated',
            [EffectSpec('add_counters', {"count": 1, "kind": 'ice', "target_kind": {'pools': [{'object': 'permanent', 'zone': 'battlefield', 'honours': ['color', 'mana_value', 'creature_filter'], 'emit_controller': True, 'attach_host': True}]}})],
            cost={"text": '{1}{s}'},
            raw_text='{1}{s}: put an ice counter on target permanent.',
        ),
        AbilitySpec("static", [EffectSpec("type_change", {
            "affects": {"zone": "battlefield", "of": "any", "filter": {"has_counter_kind": "ice"}},
            "add_supertypes": ["snow"]})]),
    ]


register('Rimefeather Owl', _rimefeather_owl)
