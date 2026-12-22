"""Turn a permanent on the battlefield face down in place (RULE 708.2a-b) -- MEC-196.

"Turn target creature face down" (Cyber Conversion, Backslide), "{3}: Turn this creature face down" (Wall of Deceit,
Mischievous Quanar), "turn all other nontoken creatures face down" (Ixidron) and "turn ~ face down" (Skittish Valesk).
`RulesEngine.turn_face_down` only ever served the before-entry cases (manifest, morph, returns); the in-place action is
`RulesEngine.turn_permanent_face_down`, which this effect drives for the target, the source itself or a whole group.
"""
from __future__ import annotations

from typing import Any, Optional

from ...models.game.game_object import Zone
from ..targeting import TargetSpec
from .core import EffectRegistry, GameContext, GameEffect, _group_objects


class TurnFaceDownEffect(GameEffect):
    """RULE 708.2a: each affected permanent becomes a face-down 2/2 creature; one that is already face down is
    unchanged (RULE 708.2b, handled by the engine primitive).

    Three shapes, like `TapEffect`/`ReturnToHandEffect`: a RULE 115 target (``target_kind``, with ``creature_filter``
    for "target creature with a morph ability"), the source itself (``target_kind=None`` -- no target at all), or a
    structured battlefield ``group`` ("all other nontoken creatures"). ``kind`` is the face-down flavour (``morph``:
    a card with a morph cost can later be turned face up for it; one without can't be, RULE 702.37e).
    ``add_types``/``add_subtypes`` are the characteristics the effect itself lists for the face-down permanent
    (Cyber Conversion's "2/2 Cyberman artifact creature", RULE 708.2).
    """

    def __init__(
        self, source: Optional[Any] = None, target_kind: Optional[str] = None, optional: bool = False,
        creature_filter: Optional[dict[str, Any]] = None, group: Optional[dict[str, Any]] = None,
        group_player: Optional[str] = None, kind: str = "morph", add_types: Optional[list[str]] = None,
        add_subtypes: Optional[list[str]] = None,
    ) -> None:
        super().__init__(source)
        self.group = dict(group) if isinstance(group, dict) and group.get("zone", "battlefield") == "battlefield" else None
        self.group_player = group_player
        self.kind = kind
        self.add_types = tuple(add_types or ())
        self.add_subtypes = tuple(add_subtypes or ())
        self.target_spec = (
            TargetSpec(kind=target_kind, optional=optional, creature_filter=creature_filter)
            if target_kind is not None and self.group is None else None
        )

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self.group is not None:
            victims = _group_objects(context, self.group, self.group_player, self.source) or []
        elif self.target_spec is None:
            victims = [self.source] if self.source is not None else []
        else:
            victims = [t for t in (targets or []) if hasattr(t, "instance_id")]
        for obj in victims:
            if obj.zone == Zone.BATTLEFIELD:
                context.engine.turn_permanent_face_down(
                    obj, self.kind, self.add_types, self.add_subtypes)


EffectRegistry.register(
    "turn_face_down",
    lambda p: TurnFaceDownEffect(
        target_kind=p.get("target_kind"), optional=bool(p.get("optional", False)),
        creature_filter=p.get("creature_filter"), group=p.get("group"), group_player=p.get("group_player"),
        kind=p.get("kind", "morph"), add_types=p.get("add_types"), add_subtypes=p.get("add_subtypes"),
    ),
)
