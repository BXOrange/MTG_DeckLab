from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _gond_gate() -> list[AbilitySpec]:
    """Gates you control enter untapped.
    {T}: Add {C}.
    {T}: Add one mana of any color that a Gate you control could produce.

    -- PAR-342. RULE 614.1: the replacement of the tapped entry that Horizon Explorer's `lands_enter_untapped` already
    is, narrowed by a structured group selector (``affects``) to the Gates its controller puts onto the battlefield
    (`continuous.enters_untapped_from_static`). The two mana abilities are read from the oracle text by the engine's
    mana-ability grammar, not authored here.
    """
    return [
        AbilitySpec(
            "static",
            [EffectSpec("lands_enter_untapped", {"affects": {
                "zone": "battlefield", "of": "you", "filter": {"card_type": "land", "subtype": "Gate"},
            }})],
            raw_text="gates you control enter untapped.",
        ),
    ]


register("Gond Gate", _gond_gate)
