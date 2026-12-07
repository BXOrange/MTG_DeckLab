"""Runtime effects for the `exile_cast_spell_into_imprint_pool` effect type(s), owned by the card catalogue (ENG-73 M4b)."""

from __future__ import annotations

from typing import Any, Optional
from ...effects.core import EffectRegistry, GameContext, GameEffect
from ...targeting import TargetSpec


class ExileCastSpellIntoImprintPoolEffect(GameEffect):
    """RULE 603.3d reflexive trigger body: "Whenever a player casts a spell
    from their hand, that player exiles it. If the player does, they may
    cast a spell from among other cards exiled with this artifact without
    paying its mana cost." (Knowledge Pool, MEC-43 round 4G).

    The trigger condition/reflexive-target shape is identical to
    Possibility Storm's own "whenever a player casts a spell from their
    hand, that player exiles it" (`EventType.SPELL_CAST`, ``filter={
    "from_hand": True}``, ``reflexive=True`` — no ``condition`` at all,
    since "**a player**" is deliberately unscoped, matching every player at
    the table, not just this artifact's controller). It diverges from
    `ScrambleSpellEffect` right where Possibility Storm digs a *fresh*
    replacement from the caster's own library: Knowledge Pool's
    replacement pool is instead the *shared*, ever-growing set of cards
    already exiled with this permanent (`GameObject.exiled_with_ids`,
    MEC-21) — seeded by the ETB imprint (`ExileTopOfLibraryEffect`'s own
    ``track_exiled_with``) and grown by this effect's own exile, never dug
    fresh from anyone's library.

    "They may cast a spell from **among** other cards exiled with this
    artifact" is a genuine choice among 0+ candidates (every pool member
    except the one just added by this same resolution) —
    `RulesEngine._request_choose_objects`'s ``"grant_free_cast"`` action
    (MEC-20's Expertise-cycle primitive: arms the *one* chosen card's
    free-cast window rather than casting it immediately, so the caster
    still gets full RULE 115 targeting through the ordinary `legal_actions`
    cast option). That action already works for an exiled card exactly as
    well as a hand one — `GameEngine.can_cast`'s castable-zone check has an
    ``obj.zone == Zone.EXILE and self._has_temp_play_permission(...)``
    branch for exactly this (Rebound/Beseech the Mirror) — so arming only
    the chosen candidate (not every pool member at once) is what keeps this
    "cast **a** spell", singular, rather than silently granting a free cast
    of the *whole* remaining pool every time a spell is cast.
    """

    def __init__(self, source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        self.target_spec = TargetSpec(kind="spell")

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self.source is None:
            return
        target = targets[0] if targets else None
        item = context.engine._stack_item_for(target)
        if item is None or item.obj is None:
            return
        spell = item.obj
        try:
            caster = context.state.player_by_id(item.controller_id)
        except (KeyError, ValueError):
            return
        context.engine.move_spell_off_stack(item, "exile")
        # RULE 603.3d "that player exiles **it**" — join the shared pool
        # this permanent tracks (MEC-21), the same accounting the ETB
        # imprint already used, so a later cast sees every card ever
        # exiled this way, not just the newest one.
        context.state.track_exiled_with(self.source, spell, context.resolving_source_incarnation)
        from ...linked_exile import linked_cards
        candidates = [obj for obj in linked_cards(context.state, self.source, context.resolving_source_incarnation)
                      if obj.instance_id != spell.instance_id]
        if not candidates:
            return
        context.engine._request_choose_objects(
            caster, candidates, "grant_free_cast", count=1, optional=True,
            prompt=f"{self.source.name}: Karte ohne Bezahlen ihrer Manakosten wirken?",
            source=self.source,
        )


EffectRegistry.register(
    # Knowledge Pool: "Whenever a player casts a spell from their hand,
    # that player exiles it. If the player does, they may cast a spell
    # from among other cards exiled with this artifact without paying its
    # mana cost." — see `ExileCastSpellIntoImprintPoolEffect`.
    "exile_cast_spell_into_imprint_pool",
    lambda p: ExileCastSpellIntoImprintPoolEffect(),
)
