"""Effects of an Aura that enchants a spell on the stack (MEC-180, Animate Spell; RULE 303.4, 702.5a)."""
from __future__ import annotations

from typing import Optional

from .core import GameContext, GameEffect
from ...models.game.game_object import Zone


class PutEnchantedSpellOntoBattlefieldEffect(GameEffect):
    """"...put that card onto the battlefield under its owner's control." (Animate Spell's first ability)

    The Aura's host is the spell's card (`GameObject.attached_to` holds its ``instance_id``). The spell never
    resolves: it leaves the stack and enters the battlefield as a new object (RULE 400.7) under its owner's control,
    and the Aura, still naming that ``instance_id``, is now attached to the permanent (the card's own ruling: the Aura
    swaps "enchant ... spell on the stack" for "enchant permanent put onto the battlefield with it"). The spell's mana
    value, X included (RULE 202.3e), is stamped on the new permanent for the "power and toughness each equal to its
    mana value" static. A spell that is no longer on the stack (countered in response, RULE 608.2b) leaves the Aura
    attached to nothing, which sends it to the graveyard (RULE 704.5m)."""

    def apply(self, context: GameContext, targets: Optional[list] = None) -> None:
        aura = self.source
        state = context.state
        if aura is None or aura not in state.battlefield or aura.attached_to is None:
            return
        item = next((i for i in state.stack if i.kind == "spell" and i.obj is not None
                     and i.obj.instance_id == aura.attached_to), None)
        if item is None:
            return
        card = item.obj
        stack_mana_value = card.mana_value
        context.engine._capture_stack_copy_departure(item)
        state.stack.remove(item)
        if card.is_token or getattr(card, "is_copy", False):
            # RULE 707.10a / 111.7: a copy of a spell is no card; leaving the stack, it ceases to exist.
            card.zone = Zone.EXILE
            return
        owner = state.player_by_id(card.owner_id)
        card.reset_as_new_object()
        card.controller_id = owner.id
        context.engine._put_searched_card(owner, card, "battlefield", put_by_player_id=context.resolving_controller_id)
        card.stack_mana_value = stack_mana_value
        context.created_objects.append(card)


class SacrificeEnchantedCardUnlessCastEffect(GameEffect):
    """"When ~ leaves the battlefield, enchanted card's owner sacrifices it unless they cast it." (Animate Spell)

    Reads the departed Aura's ``attached_to`` (`GameState.remove_from_battlefield` never clears it). If that permanent
    is no longer on the battlefield (it left before or at the same time as the Aura) it can't be cast and nothing
    happens (the card's ruling). Otherwise its owner is offered the card to cast from the battlefield, paying its
    costs (RULE 608.2g, the ruling: "its controller must pay its costs if they wish to cast it"); when the offer
    closes without a cast the permanent is sacrificed (`_finish_resolution_play_permission`)."""

    def apply(self, context: GameContext, targets: Optional[list] = None) -> None:
        host_id = getattr(self.source, "attached_to", None)
        host = context.state.find_object(host_id) if host_id is not None else None
        if host is None or host not in context.state.battlefield:
            return
        owner = context.state.player_by_id(host.owner_id)
        if host.is_token:
            context.engine.put_into_graveyard(host)  # a token can't be cast: nothing to offer
            return
        context.engine._request_resolution_play(
            owner, [host], zone=Zone.BATTLEFIELD.value, free=False, sacrifice_unless_cast=True,
        )


EFFECT_FACTORIES = {
    "put_enchanted_spell_onto_battlefield": lambda p: PutEnchantedSpellOntoBattlefieldEffect(),
    "sacrifice_enchanted_card_unless_cast": lambda p: SacrificeEnchantedCardUnlessCastEffect(),
}
