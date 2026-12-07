"""Cross-target "that share a creature type" relation for a multi-target requirement.

RULE 115.1a / 601.2c: the number of targets is fixed as the ability is put on the stack, and RULE 205.3m
defines creature types; a requirement such as Secret Tunnel's "two target creatures you control that
share a creature type" additionally relates the picks to *each other*, which a per-candidate filter
cannot express. It is enforced the same way as `TargetSpec.same_graveyard`: through
`targeting.target_group_within_budget` (activation-time validation, trigger rounds, resolution recheck).
"""
from __future__ import annotations

from typing import Any, Iterable

from .creature_types import CREATURE_SUBTYPES


def targets_share_creature_type(targets: Iterable[Any]) -> bool:
    """Whether every object in ``targets`` has at least one creature type in common.

    RULE 205.3m / 702.73a: read through `continuous.has_subtype`, the engine's one authority for subtypes, so
    a changeling or an "is every creature type" grant shares a type with anything (and a layer-4 type
    overwrite hides the printed types). Fewer than two objects trivially satisfy the relation (a
    partly-chosen group during the offer rounds)."""
    from .continuous import has_subtype  # function-scoped: continuous reaches back into effects

    objs = [getattr(t, "obj", t) for t in targets]
    objs = [o for o in objs if o is not None and hasattr(o, "card")]
    if len(objs) < 2:
        return True
    return any(all(has_subtype(o, subtype) for o in objs) for subtype in CREATURE_SUBTYPES)


def objects_share_creature_type(first: Any, second: Any) -> bool:
    """Whether two objects have a creature type in common (RULE 205.3m), by the same `continuous.has_subtype`
    authority as `targets_share_creature_type`: a changeling (RULE 702.73a) shares a type with any object that has one."""
    from .continuous import has_subtype  # function-scoped: continuous reaches back into effects

    return any(has_subtype(first, subtype) and has_subtype(second, subtype) for subtype in CREATURE_SUBTYPES)


#: RULE 601.2c / 115: the cross-target relations `TargetSpec.group_relation` can name.
RELATION_NO_SHARED_CREATURE_TYPE = "no_shared_creature_type"  # Rivals' Duel: "two target creatures that share no creature types"
RELATION_EQUAL_TOUGHNESS = "equal_toughness"  # V.A.T.S.: "any number of target creatures with equal toughness"
GROUP_RELATIONS: frozenset[str] = frozenset({RELATION_NO_SHARED_CREATURE_TYPE, RELATION_EQUAL_TOUGHNESS})


def targets_satisfy_relation(relation: str, targets: Iterable[Any]) -> bool:
    """Whether the picks of one target requirement satisfy ``relation`` together (RULE 601.2c).

    Fewer than two objects trivially satisfy it (a partly-chosen group during the offer rounds). An unknown relation
    fails closed. Toughness is the derived value (RULE 613), so a pump or counter changes who is "equal" before the
    spell is cast; the relation is rechecked as the spell resolves (RULE 608.2b)."""
    objs = [getattr(t, "obj", t) for t in targets]
    objs = [o for o in objs if o is not None and hasattr(o, "card")]
    if relation == RELATION_NO_SHARED_CREATURE_TYPE:
        return not any(objects_share_creature_type(a, b) for i, a in enumerate(objs) for b in objs[i + 1:])
    if relation == RELATION_EQUAL_TOUGHNESS:
        return len({int(o.toughness or 0) for o in objs}) <= 1
    return False


#: Wire flag on an option that has every creature type (changeling, RULE 702.73a); the full list would bloat the
#: wire and the persisted cast draft (`set_ui_draft` caps it) by a few hundred names per such creature.
ALL_CREATURE_TYPES_FLAG = "all_creature_types"
#: `continuous.creature_types_of` matches a multi-word type ("time lord") only when its parts are separate type-line
#: words, so "has every creature type" is tested on the single-word vocabulary.
_SINGLE_WORD_CREATURE_TYPES = frozenset(kind for kind in CREATURE_SUBTYPES if " " not in kind)


def relation_option_fields(obj: Any, relation: str | None = None) -> dict[str, Any]:
    """The per-option data the cast form needs to enforce a `GROUP_RELATIONS` relation while picking (the server
    re-validates every announcement and the resolution): only what ``relation`` reads, so the requirement stays small
    (derived toughness for equal toughness; the creature types for "share no creature types", with a changeling
    sent as `all_creature_types` instead of the whole vocabulary)."""
    if obj is None:
        return {}
    from .continuous import creature_types_of  # function-scoped: continuous reaches back into effects

    fields: dict[str, Any] = {}
    if relation in (None, RELATION_EQUAL_TOUGHNESS):
        fields["toughness"] = int(obj.toughness or 0)
    if relation in (None, RELATION_NO_SHARED_CREATURE_TYPE):
        kinds = creature_types_of(obj)
        if _SINGLE_WORD_CREATURE_TYPES <= kinds:  # only a changeling / "every creature type" has them all
            fields[ALL_CREATURE_TYPES_FLAG] = True
            fields["creature_types"] = []
        else:
            fields["creature_types"] = sorted(kinds)
    return fields
