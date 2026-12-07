"""Runtime effects for the `brudiclad_combat` effect type(s), owned by the card catalogue (ENG-73 M4b)."""

from __future__ import annotations

from typing import Any, Optional
from ...effects.core import EffectRegistry, GameContext, GameEffect


class BrudicladCombatEffect(GameEffect):
    """"At the beginning of combat on your turn, create a 2/1 blue Phyrexian
    Myr artifact creature token. Then you may choose a token you control. If
    you do, each other token you control becomes a copy of that token."
    (Brudiclad, Telchor Engineer, PAR-60.)

    Makes the Myr, then opens an optional pick among the tokens this
    ability's controller controls; `brudiclad_become_copies` (its
    ``then_specs`` tail) turns every *other* token into a copy of the pick
    (RULE 707.2 permanent mutation via `RulesEngine.become_copy`).
    """

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        from ....services.token_database import synthesize_token_card

        cid = getattr(self.source, "controller_id", None)
        if cid is None:
            return
        card = synthesize_token_card(
            "Myr", power=2, toughness=1, colors=["U"], subtypes=["Phyrexian", "Myr"],
        )
        card.type_line = "Artifact Creature — Phyrexian Myr"
        context.create_token(cid, card, 1)
        try:
            player = context.state.player_by_id(cid)
        except (KeyError, ValueError):
            return
        tokens = [
            o for o in context.state.permanents_controlled_by(cid)
            if getattr(o, "is_token", False)
        ]
        if len(tokens) < 2:
            return
        context.engine._request_choose_objects(
            player, tokens, "choose_permanent", count=1, optional=True,
            prompt="Brudiclad: einen Spielstein waehlen (andere werden zu Kopien)",
            source=self.source,
            then_specs=[{"type": "brudiclad_become_copies", "params": {}}],
        )


EffectRegistry.register(
    # "…create a 2/1 blue Phyrexian Myr … Then you may choose a token you
    # control. If you do, each other token you control becomes a copy of
    # that token." (Brudiclad, Telchor Engineer, PAR-60)
    "brudiclad_combat",
    lambda p: BrudicladCombatEffect(),
)
