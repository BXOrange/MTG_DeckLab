from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _collective_inferno() -> list[AbilitySpec]:
    """As this enchantment enters, choose a creature type.
    Double all damage that sources you control of the chosen type would deal.

    The choice is the parser's ``choose_creature_type_on_enter`` (RULE 601.2b, stamped on `GameObject.chosen_type`). The
    replacement is the standing ``double_damage`` (RULE 614.1) over *your* sources (``your_sources_only``) whose dealer
    matches ``source_filter={"subtype_from_source": True}``, read against this enchantment's chosen type (the dealer
    filter now receives the host as ``reference``). Any source qualifies, not only creatures: a non-creature dealer with
    the type (a changeling artifact, a tribal spell) is doubled too.
    """
    return [
        AbilitySpec("enter_replacement", [EffectSpec("choose_creature_type_on_enter", {})]),
        AbilitySpec("replacement", [EffectSpec("double_damage", {
            "your_sources_only": True, "source_filter": {"subtype_from_source": True},
        })]),
    ]


register("Collective Inferno", _collective_inferno)
