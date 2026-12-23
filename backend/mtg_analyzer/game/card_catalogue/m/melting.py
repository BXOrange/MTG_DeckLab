from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _melting() -> list[AbilitySpec]:
    """All lands are no longer snow.

    MEC-195. A layer-4 `type_change` ``remove_supertypes`` over every land (RULE 205.4g, 613.1d). Only the supertype
    goes: the lands keep their types and subtypes.
    """
    return [AbilitySpec("static", [EffectSpec("type_change", {
        "affects": {"zone": "battlefield", "of": "any", "filter": {"card_type": "land"}},
        "remove_supertypes": ["snow"]})])]


register('Melting', _melting)
