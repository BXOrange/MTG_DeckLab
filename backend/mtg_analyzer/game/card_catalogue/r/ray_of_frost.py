from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _ray_of_frost() -> list[AbilitySpec]:
    """Flash
    Enchant creature
    When this Aura enters, if enchanted creature is red, tap it.
    As long as enchanted creature is red, it loses all abilities.
    Enchanted creature doesn't untap during its controller's untap step.

    — RULE 613.7f / 611.3a: a layer-6 `remove_all_abilities` on the enchanted creature, gated by ``active_if`` on the
    enchanted creature's colour (``is_color`` of ``attached``), so it applies exactly while the creature is red. The
    enters trigger taps the *attached* creature (the parser's claim has no target and would tap the Aura itself), and
    the no-untap static is the parser's own claim.
    """
    return [
        AbilitySpec(
            'triggered',
            [EffectSpec('tap', {"target_kind": "attached_permanent", "untap": False}, condition={"kind": 'is_color', "color": 'R', "of": 'attached'})],
            trigger={"event": EventType.ENTERS_BATTLEFIELD, "condition": {'subject': 'self'}},
            raw_text='when ~ enters, if enchanted creature is red, tap it.',
        ),
        AbilitySpec("static", [EffectSpec("remove_all_abilities", {
            "affects": "attached_permanent",
            "active_if": {"kind": "is_color", "color": "R", "of": "attached"},
        })]),
        AbilitySpec(
            'static',
            [EffectSpec('no_untap', {"affects": 'attached_permanent'})],
            raw_text="enchanted creature doesn't untap during its controller's untap step.",
        ),
    ]


register("Ray of Frost", _ray_of_frost)
