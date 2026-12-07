"""ENG-72 M3: which param keys hold a target requirement (a leaf: no imports, so every validator can read it).

The top-level ``target_kind`` and the per-slot patient keys of the multi-target types.  Each may carry a kind string
(the compatibility spelling, and the referent words such as ``trigger_subject``) or a `target_frames.Frame.to_dict()`
mapping, the spec-level form.  ``attach_kind`` (an equip / fortify cost kind) and ``defender_kind`` (an attack defender) look
like slots but are not target requirements and are not listed; `scripts/target_kind_inventory.py` checks this list against
`frames.KEYS`.  A mapping under one of these keys is a frame, judged by `target_frames` alone: the categorical walks of
`vocabulary` and `subtype_forms` skip it (its ``scope`` and ``zone`` words are frame vocabulary, not param values).
"""

from __future__ import annotations

KIND_SLOT_KEYS: frozenset[str] = frozenset({
    "target_kind", "attach_target_kind", "copy_target_kind", "creature_kind", "dealer_kind", "dest_target_kind",
    "fighter_kind", "first_target_kind", "from_target_kind", "mover_kind", "other_kind", "permanent_target_kind",
    "protected_target_kind", "recipient_target_kind", "source_target_kind", "target_creature_kind", "to_kind", "what_kind",
})
