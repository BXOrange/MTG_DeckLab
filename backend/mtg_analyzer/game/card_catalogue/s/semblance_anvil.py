from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _semblance_anvil() -> list[AbilitySpec]:
    """Imprint — When this artifact enters, you may exile a nonland card from your hand.
    Spells you cast that share a card type with the exiled card cost {2} less to cast.

    PAR-353: the Imprint trigger is Chrome Mox's `imprint` effect (exclude lands, the optional "you may" is the
    effect's own prompt). The discount is a plain `cost_reduction` static with ``spell_shares_type_with_imprinted``:
    `continuous.cost_reduction_for` (RULE 601.2f) compares the card types (RULE 205.2a) of the spell being cast with
    those of the card remembered by this permanent's Imprint link, read live, so no exiled card means no discount.
    """
    return [
        AbilitySpec(
            "triggered",
            [EffectSpec("imprint", {"exclude_card_types": ["land"]})],
            trigger={"event": EventType.ENTERS_BATTLEFIELD, "condition": {"subject": "self"}},
        ),
        AbilitySpec(
            "static",
            [EffectSpec("cost_reduction", {"generic": 2, "spell_shares_type_with_imprinted": True})],
        ),
    ]


register("Semblance Anvil", _semblance_anvil)
