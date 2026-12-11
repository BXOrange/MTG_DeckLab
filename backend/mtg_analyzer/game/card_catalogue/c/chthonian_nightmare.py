from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register
from ...costs import PAY_ENERGY_X


def _chthonian_nightmare() -> list[AbilitySpec]:
    """When this enchantment enters, you get {E}{E}{E}.
    Pay X {E}, Sacrifice a creature, Return this enchantment to its owner's hand: Return target creature card with
    mana value X from your graveyard to the battlefield. Activate only as a sorcery.

    RULE 107.14 / 118.3: the energy payment announces X as part of activation (``PAY_ENERGY_X``, as Sphinx of the
    Revelation); RULE 602.2b all three costs are paid together, so the sacrificed creature and the returned
    enchantment are gone before the ability resolves. The target is an exact-MV-X creature card in *your* graveyard
    (``graveyard_creature`` is the own-graveyard kind; ``exact_mana_value`` reads the announced X).
    """
    return [
        AbilitySpec(
            "triggered",
            [EffectSpec("add_player_counters", {"amount": 3, "kind": "energy"})],
            trigger={"event": EventType.ENTERS_BATTLEFIELD, "condition": {"subject": "self"}},
        ),
        AbilitySpec(
            "activated",
            [EffectSpec("return_from_graveyard", {
                "target_kind": "graveyard_creature", "destination": "battlefield", "exact_mana_value": "x",
            })],
            cost={
                "text": "Sacrifice a creature, Return ~ to its owner's hand",
                "pay_energy": PAY_ENERGY_X, "sorcery_speed_only": True,
            },
        ),
    ]


register("Chthonian Nightmare", _chthonian_nightmare)
