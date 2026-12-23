"""Characteristics another effect stamps on an object as it enters (RULE 614.12 / 614.1c).

"As a historic permanent you control enters, it becomes a 7/7 Dinosaur creature in addition to its other types"
(Displaced Dinosaurs), "each other creature you control enters ... as a Mutant in addition to its other types"
(Master Biomancer) and "each of them is a 1/1 Spirit in addition to its other types" (Ghost Vacuum) are replacement
effects: the object has the new characteristics from the moment it exists on the battlefield, so a trigger that looks
at them as it enters sees them. They last for as long as the object stays (it is a new object after any zone change,
RULE 400.7), so the stamp is a layer-4 floating effect pinned to the exact battlefield visit about to start, the same
shape `assimilate` uses; a plain `_added_subtypes` field would be wiped by the next `continuous.recompute`.
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Any, Optional

from ..models.game.game_object import Zone
from .effects.core import StaticAbility

if TYPE_CHECKING:
    from ..models.game.game_object import GameObject
    from ..models.game.game_state import GameState

#: The params of a layer-4 type effect an entry stamp may carry (RULE 613.1d / 613.4b): the added types and subtypes,
#: and the base power/toughness a "becomes a 7/7" effect sets (layer 7b).
STAMP_KEYS = ("add_types", "add_subtypes", "power", "toughness")


def next_visit(obj: "GameObject") -> int:
    """RULE 400.7: the battlefield visit ``obj`` is about to start (its own, if it is already on the battlefield)."""
    return obj.zone_incarnation + int(obj.zone != Zone.BATTLEFIELD)


def stamp_entering_characteristics(state: "GameState", obj: "GameObject", changes: dict[str, Any],
                                   controller_id: Optional[str], source: Optional["GameObject"] = None) -> StaticAbility:
    """Make ``obj``'s next battlefield visit have ``changes`` (a subset of `STAMP_KEYS`) from the moment it enters."""
    params = {key: changes[key] for key in STAMP_KEYS if changes.get(key) is not None}
    params["object_incarnations"] = {obj.instance_id: next_visit(obj)}
    params["entry_stamp"] = True  # `GameState.add_to_battlefield` settles the layers for it as the object enters
    ability = StaticAbility("type", affects="objects", source=source if source is not None else obj, params=params,
                            duration="rest_of_game", description="Entry characteristics")
    ability.object_ids = [obj.instance_id]
    # RULE 611.2a: a floating effect's "you" is the player who created it, even if its source later changes hands.
    ability.duration_data = {"player_id": controller_id or obj.controller_id, "turn": state.internal_turn.number}
    ability.timestamp = state.next_timestamp()
    state.floating_statics.append(ability)
    return ability
