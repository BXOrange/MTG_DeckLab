from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _floating_shield() -> list[AbilitySpec]:
    """Enchant creature
    As this Aura enters, choose a color.
    Enchanted creature has protection from the chosen color. This effect doesn't remove this Aura.
    Sacrifice this Aura: Target creature gains protection from the chosen color until end of turn.

    PAR-342. "Enchant creature" is the cast-time keyword. The choice is the parser's `choose_color_on_enter` and the
    static its `grant_protection_static` on the host (RULE 702.16n/p: the "doesn't remove this Aura" exemption). The
    sacrifice ability is a `grant_until` of that same chosen-colour protection on a target creature, which reads the
    colour off the sacrificed Aura (its last-known information, RULE 608.2h).
    """
    return [
        AbilitySpec("enter_replacement", [EffectSpec("choose_color_on_enter", {})]),
        AbilitySpec("static", [EffectSpec("grant_protection_static", {
            "affects": "attached_permanent", "protection_from_chosen_color": True, "exempt_own_attachment": True})]),
        AbilitySpec("activated", [EffectSpec("grant_until", {
            "target_kind": "creature", "duration": "end_of_turn",
            "static": {"type": "grant_protection_static", "params": {"protection_from_chosen_color": True}}})],
            cost={"sacrifice": "self"}),
    ]


register('Floating Shield', _floating_shield)
