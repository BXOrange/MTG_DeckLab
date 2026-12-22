from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

_BLIGHT = "blight"


def _ultima_origin_of_oblivion() -> list[AbilitySpec]:
    """Whenever Ultima attacks, put a blight counter on target land. For as long as that land has a blight counter on it, it loses all land types and abilities and has "{T}: Add {C}."
    Whenever you tap a land for {C}, add an additional {C}.

    — PAR-353 batch 5. The attack trigger is `add_counters` on a targeted land followed by a `grant_until` over that same land
    (``previous_subject``) bounded by RULE 611.2b's ``for_as_long_as`` condition: it ends for good once the land has no blight
    counter (``source_counters`` of the ``affected`` land). The grant is Lithoform Blight's three layered statics in timestamp
    order (RULE 613.7): layer-4 `type_change` removing every land type (RULE 205.3i), layer-6 `remove_all_abilities` (RULE 613.1f)
    and then the granted `grant_mana_ability` ``{T}: Add {C}``, which survives because it is later. The mana line is Forsaken
    Monument's triggered mana ability (RULE 605.1b) on `TAPPED_FOR_MANA` for a land you control that produced {C}; it
    includes the blighted land's own granted {C}.
    """
    return [
        AbilitySpec(
            "triggered",
            [EffectSpec("add_counters", {"kind": _BLIGHT, "count": 1, "target_kind": "land"}),
             EffectSpec("grant_until", {
                 "previous_subject": True, "target_kind": None, "duration": "for_as_long_as",
                 "condition": {"kind": "source_counters", "counter": _BLIGHT, "min": 1, "of": "affected"},
                 "static": {"type": "type_change", "params": {"remove_land_types": True}},
                 "extra_statics": [
                     {"type": "remove_all_abilities", "params": {}},
                     {"type": "grant_mana_ability", "params": {"mana": [{"C": 1}]}},
                 ],
             })],
            trigger={"event": EventType.ATTACKS, "condition": {"subject": "self"}},
            raw_text="whenever ~ attacks, put a blight counter on target land. for as long as that land has a blight "
                     "counter on it, it loses all land types and abilities and has \"{t}: add {c}.\"",
        ),
        AbilitySpec(
            "triggered", [EffectSpec("add_mana", {"colors": ["C"]})],
            trigger={"event": EventType.TAPPED_FOR_MANA,
                     "condition": {"subject": "group", "type": "land", "controller": "you"},
                     "mana_produced_includes": "C", "mana_ability": True},
            raw_text="whenever you tap a land for {c}, add an additional {c}.",
        ),
    ]


register("Ultima, Origin of Oblivion", _ultima_origin_of_oblivion)
