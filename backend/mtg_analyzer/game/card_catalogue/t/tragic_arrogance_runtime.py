"""Runtime effects for the `tragic_arrogance` effect type(s), owned by the card catalogue (ENG-73 M4b)."""

from __future__ import annotations

from typing import Any, Optional
from ...effects.core import EffectRegistry, GameContext, GameEffect


class TragicArroganceEffect(GameEffect):
    """"For each player, you choose from among the permanents that player
    controls an artifact, a creature, an enchantment, and a planeswalker.
    Then each player sacrifices all other nonland permanents they control."
    (Tragic Arrogance, PAR-60.)

    Documented simplification: the caster's per-(player, type) choice is
    auto-resolved rather than interactive — keep the **highest** mana value
    of each type among the caster's own permanents, and the **lowest** of
    each type among every opponent's (the strategic intent: keep your best,
    leave them their worst). Every other nonland permanent is sacrificed.
    """

    _TYPE_WORDS = ("artifact", "creature", "enchantment", "planeswalker")

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        caster_id = getattr(self.source, "controller_id", None)
        for player in list(context.state.players):
            perms = [
                o for o in context.state.permanents_controlled_by(player.id)
                if not o.is_land
            ]
            keep: set[int] = set()
            want_high = player.id == caster_id
            for word in self._TYPE_WORDS:
                of_type = [
                    o for o in perms
                    if word in o.type_words or o.has_subtype(word)
                ]
                if not of_type:
                    continue
                pick = (max if want_high else min)(
                    of_type,
                    key=lambda o: int(getattr(o, "mana_value", 0) or 0),
                )
                keep.add(pick.instance_id)
            for o in perms:
                if o.instance_id not in keep:
                    context.put_into_graveyard(o)


EffectRegistry.register(
    # "For each player, you choose … an artifact, a creature, an enchantment,
    # and a planeswalker. Then each player sacrifices all other nonland
    # permanents they control." (Tragic Arrogance, PAR-60)
    "tragic_arrogance",
    lambda p: TragicArroganceEffect(),
)
