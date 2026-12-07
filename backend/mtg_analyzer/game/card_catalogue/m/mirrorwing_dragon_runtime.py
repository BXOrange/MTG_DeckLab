"""Runtime effects for the `mirrorwing_copy` effect type(s), owned by the card catalogue (ENG-73 M4b)."""

from __future__ import annotations

from typing import Any, Optional
from ...effects.core import EffectRegistry, GameContext, GameEffect


class MirrorwingCopyEffect(GameEffect):
    """Mirrorwing Dragon — "Whenever a player casts an instant or sorcery
    spell that targets only this creature, that player copies that spell for
    each other creature they control that the spell could target. Each copy
    targets a different one of those creatures."

    Reuses `RulesEngine.copy_spell` once per creature with a per-copy
    ``new_targets`` list — the "each copy targets a different one" clause
    that `CopySpellEffect`'s shared-``new_targets`` path can't express on
    its own.

    Documented simplification: "that the spell could target" is read as
    "every other creature that player controls" — the per-copy legality
    re-check against the copied spell's own `TargetSpec` is skipped, which
    is exact for the common "target creature"/"any target" burn and pump
    Mirrorwing is built around.
    """

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self.source is None:
            return
        event = context.trigger_event or {}
        iid = event.get("instance_id")
        item = None
        for entry in list(context.state.stack):
            if getattr(entry, "obj", None) is not None and entry.obj.instance_id == iid:
                item = entry
                break
        if item is None:
            return
        # "targets only this creature": every target of the spell is this
        # permanent, and there is at least one.
        tgts = list(getattr(item, "targets", []) or [])

        def _tid(t: Any) -> Any:
            return t.get("instance_id") if isinstance(t, dict) else getattr(t, "instance_id", None)

        if not tgts or any(_tid(t) != self.source.instance_id for t in tgts):
            return
        caster_id = event.get("player_id") or getattr(item, "controller_id", None)
        if caster_id is None:
            return
        others = [
            o for o in context.state.permanents_controlled_by(caster_id)
            if o.is_creature and o.instance_id != self.source.instance_id
        ]
        for creature in others:
            context.engine.copy_spell(item, caster_id, 1, [creature])


EffectRegistry.register(
    # Mirrorwing Dragon — copy a spell that targets only this creature once
    # per other creature you control, each copy retargeted. (PAR-60 round 4)
    "mirrorwing_copy",
    lambda p: MirrorwingCopyEffect(),
)
