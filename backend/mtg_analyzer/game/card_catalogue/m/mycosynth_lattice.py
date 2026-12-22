from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _mycosynth_lattice() -> list[AbilitySpec]:
    """All permanents are artifacts in addition to their other types.
    All cards that aren't on the battlefield, spells, and permanents are colorless.
    Players may spend mana as though it were mana of any color.

    MEC-192. The first line is a layer 4 type addition over every permanent only (the ruling: spells and cards in
    other zones are not made artifacts). The second is the layer 5 colour setter over the battlefield and, via
    ``off_battlefield: all_cards`` (RULE 611.3c), every card of every owner in every other zone plus every spell. The
    third (RULE 609.4b) is the standing "any color" permission for every player, both when casting
    (`standing_mana_wildcard`) and when activating (`any_color_for_activation`); colorless mana pays a colored pip
    (the ruling), which `ManaPool` allows under the ``color`` wildcard.
    """
    return [
        AbilitySpec("static", [EffectSpec("type_change", {
            "affects": {"zone": "battlefield", "of": "any", "filter": {}}, "add_types": ["artifact"]})]),
        AbilitySpec("static", [EffectSpec("color_change", {
            "colors": [], "set": True,
            "affects": {"zone": "battlefield", "of": "any", "filter": {}},
            "off_battlefield": "all_cards",
        })]),
        AbilitySpec("static", [EffectSpec("spend_mana_as_any_color", {"all_players": True})]),
        AbilitySpec("static", [EffectSpec("grant_any_color_for_activation", {
            "affects": "each_player", "creature_abilities_only": False})]),
    ]


register("Mycosynth Lattice", _mycosynth_lattice)
