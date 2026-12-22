"""RULE 113 / 613.1f: whether an object has any abilities at all ("a creature with no abilities", Muraganda Petroglyphs,
Ruxa, Jasmine Boreal of the Seven, Rise from the Wreck).

A permanent has no abilities when it has no rules text: a true vanilla creature, a face-down creature, a token with no
text, or a permanent that lost all abilities and has gained none since. Any text is an ability even when it cannot
apply right now (a creature with cycling {2} has an ability), and keyword abilities count. An effect that merely says
something is true of the creature ("can't be blocked this turn", a combat restriction) gives it no ability, so those
are not read here. One predicate, read by `combat.matches_object_filter`'s ``no_abilities`` key.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..models.game.game_object import GameObject


def has_no_abilities(obj: "GameObject") -> bool:
    """Whether ``obj`` currently has no abilities (RULE 113.1, 613.1f); reads the post-layer-6 derived state."""
    from . import combat, mana_abilities  # function-scoped: both import continuous, which reads this module's callers

    if _has_granted_ability(obj, combat._EFFECT_RESTRICTION_FLAGS):
        return False
    if obj.loses_all_abilities:
        # Everything printed is gone; only what a later effect granted (checked above) would remain. A spared mana
        # ability (Blood Sun) is an ability still.
        return not (obj.keeps_mana_abilities and mana_abilities.mana_abilities_for(obj))
    if (getattr(obj.card, "oracle_text", "") or "").strip() or getattr(obj.card, "keywords", None):
        return False
    if getattr(obj, "intrinsic_keywords", None):
        return False
    # RULE 305.6: a land with a basic land type has that type's intrinsic mana ability (Petroglyphs' second ruling).
    return not mana_abilities.mana_abilities_for(obj)


def _has_granted_ability(obj: "GameObject", restriction_flags: frozenset) -> bool:
    """Whether a layer-6 effect gave ``obj`` an ability: a keyword (a can't-attack/can't-block rider is a rules effect,
    not an ability), parametric keyword, ward, protection, or a quoted triggered/activated/static/replacement ability."""
    return bool(
        (set(obj.granted_keywords) - restriction_flags)
        or obj._granted_parametric_keywords or obj.granted_ward_cost or obj._granted_protections
        or obj._granted_triggered_abilities or obj._granted_activated_abilities
        or obj._granted_static_abilities or obj._granted_replacement_effects
        or obj.temp_granted_activated_abilities or obj.temp_parametric_keywords
    )
