from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: The group both sentences name: "Creatures you control" and, one sentence later, "each of those creatures".
_CREATURES_YOU_CONTROL = {"zone": "battlefield", "of": "you", "filter": {"card_type": "creature"}}
#: Addendum is an ability word (RULE 207.2c) with no rules meaning of its own: "If you cast this spell during your main phase".
_ADDENDUM = {"kind": "flag", "flag": "cast_during_your_main_phase"}


def _unbreakable_formation() -> list[AbilitySpec]:
    """Creatures you control gain indestructible until end of turn.
    Addendum -- If you cast this spell during your main phase, put a +1/+1 counter on each of those creatures and they
    gain vigilance until end of turn.

    -- PAR-336. The cross-sentence pronoun "those creatures" is not a parser referent, so both Addendum effects
    name the group it stands for (the creatures you control, as the first sentence selected them; the counters do not
    change who is in it).
    """
    return [
        AbilitySpec(
            "spell_effect",
            [
                EffectSpec("pump", {"keywords": ["indestructible"], "selector": _CREATURES_YOU_CONTROL}),
                EffectSpec("add_counters", {"count": 1, "kind": "+1/+1", "group": _CREATURES_YOU_CONTROL},
                           condition=_ADDENDUM),
                EffectSpec("pump", {"keywords": ["vigilance"], "selector": _CREATURES_YOU_CONTROL}, condition=_ADDENDUM),
            ],
        ),
    ]


register("Unbreakable Formation", _unbreakable_formation)
