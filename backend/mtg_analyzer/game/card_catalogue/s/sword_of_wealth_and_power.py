from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _sword_of_wealth_and_power() -> list[AbilitySpec]:
    """Equipped creature gets +2/+2 and has protection from instants and from sorceries.
    Whenever equipped creature deals combat damage to a player, create a Treasure token. When you next cast an instant or
    sorcery spell this turn, copy that spell. You may choose new targets for the copy.
    Equip {2}

    The static half is the parser's own claim. The damage trigger makes the Treasure, then arms Adaptive Training Post's
    one-shot turn trigger (RULE 603.7a, `create_turn_trigger` ``once``): the next instant or sorcery its controller casts
    this turn is copied (RULE 707.10, `copy_spell` over the firing spell) and the copy's controller may choose new
    targets (RULE 707.10c, ``choose_new_targets``).
    """
    instant_or_sorcery = {"card_type_any": ["instant", "sorcery"]}
    return [
        AbilitySpec(
            "static",
            [
                EffectSpec("anthem", {"power": 2, "toughness": 2, "affects": "attached_permanent"}),
                EffectSpec("grant_protection_static", {"affects": "attached_permanent", "protections": ["instants", "sorceries"]}),
            ],
        ),
        AbilitySpec(
            "triggered",
            [
                EffectSpec("create_token", {"token_name": "Treasure", "count": 1}),
                EffectSpec("create_turn_trigger", {
                    "trigger": {
                        "event": "SPELL_CAST", "condition": {"subject": "you"}, "spell_filter": dict(instant_or_sorcery),
                    },
                    "effects": [{"type": "copy_spell", "params": {
                        "spell_from_trigger_event": "instance_id", "choose_new_targets": True,
                    }}],
                    "once": True,
                    "description": "when you next cast an instant or sorcery spell this turn, copy that spell",
                }),
            ],
            trigger={
                "event": EventType.DAMAGE, "condition": {"subject": "attached_permanent"},
                "filter": {"combat": True, "is_player": True},
            },
        ),
    ]


register("Sword of Wealth and Power", _sword_of_wealth_and_power)
