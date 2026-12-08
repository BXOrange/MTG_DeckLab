from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _valgavoth_terror_eater() -> list[AbilitySpec]:
    """Flying, lifelink
    Ward—Sacrifice three nonland permanents.
    If a card you didn't control would be put into an opponent's graveyard from anywhere, exile it instead.
    During your turn, you may play cards exiled with Valgavoth. If you cast a spell this way, pay life equal to its mana value rather than pay its mana cost.

    — PAR-336. The keywords come from the keyword catalogue. The redirect is the `graveyard_redirect` static
    (Leyline of the Void's) with ``scope="opponent_uncontrolled"`` (RULE 614.1: a card of another owner that the
    controller does not control, so a stolen creature of theirs that dies is left alone) and ``track_exiled_with``
    (RULE 607.2a), which links each exiled card to Valgavoth. The play permission is the parser's own
    `linked_exile_permission` (standing, gated to the controller's turn, with the RULE 118.9 life-payment rider).
    Authored rather than parsed because no other card pairs a graveyard redirect with a linked exile.
    """
    return [
        AbilitySpec(
            "static",
            [EffectSpec("graveyard_redirect", {"scope": "opponent_uncontrolled", "track_exiled_with": True})],
            raw_text="if a card you didn't control would be put into an opponent's graveyard from anywhere, exile it instead.",
        ),
        AbilitySpec(
            "static",
            [EffectSpec("linked_exile_permission", {"life_payment": True, "active_if": {"kind": "your_turn"}})],
            raw_text="during your turn, you may play cards exiled with ~. if you cast a spell this way, pay life equal to its mana value rather than pay its mana cost.",
        ),
    ]


register("Valgavoth, Terror Eater", _valgavoth_terror_eater)
