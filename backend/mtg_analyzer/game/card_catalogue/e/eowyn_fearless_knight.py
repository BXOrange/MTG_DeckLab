from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _eowyn_fearless_knight() -> list[AbilitySpec]:
    """Haste
    When Eowyn enters, exile target creature an opponent controls with greater power. Legendary creatures you control gain
    protection from each of that creature's colors until end of turn.

    PAR-353 batch 6. Haste is the printed keyword. The trigger is a `seq`: `exile` of a creature you don't control whose power is
    greater than Eowyn's (``power_vs_reference``, read at targeting and again on resolution, RULE 608.2b), then a
    `grant_until` over the legendary creatures you control, fixed as the grant is made (``lock_group``, RULE 611.2c). The
    grant's ``protection_from_previous_target_colors`` adds the exiled creature's colors as that clause
    began (RULE 608.2h last-known information, `GameContext.target_colors_before`), so a color-changing effect on it counts and
    a colorless creature grants nothing.
    """
    return [
        AbilitySpec("keyword", [], keyword={"name": "haste"}),
        AbilitySpec(
            "triggered",
            [
                EffectSpec("exile", {
                    "target_kind": "creature_you_dont_control", "creature_filter": {"power_vs_reference": "greater"},
                }),
                EffectSpec("grant_until", {
                    "duration": "end_of_turn", "lock_group": True, "target_kind": None,
                    "protection_from_previous_target_colors": True,
                    "static": {"type": "grant_protection_static", "params": {
                        "affects": {"zone": "battlefield", "of": "you", "filter": {"card_type": "creature", "legendary": True}},
                    }},
                }),
            ],
            trigger={"event": EventType.ENTERS_BATTLEFIELD, "condition": {"subject": "self"}},
        ),
    ]


register("Éowyn, Fearless Knight", _eowyn_fearless_knight)
