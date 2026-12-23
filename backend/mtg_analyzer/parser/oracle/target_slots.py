"""ENG-72 M3: which param keys hold a target requirement (a leaf: no imports, so every validator can read it).

The top-level ``target_kind`` and the per-slot patient keys of the multi-target types.  Each may carry a kind string
(the compatibility spelling, and the referent words such as ``trigger_subject``) or a `target_frames.Frame.to_dict()`
mapping, the spec-level form.  ``attach_kind`` (an equip / fortify cost kind) and ``defender_kind`` (an attack defender) look
like slots but are not target requirements and are not listed; `scripts/target_kind_inventory.py` checks this list against
`frames.KEYS`.  A mapping under one of these keys is a frame, judged by `target_frames` alone: the categorical walks of
`vocabulary` and `subtype_forms` skip it (its ``scope`` and ``zone`` words are frame vocabulary, not param values).

ENG-72 M3c: a kind slot takes exactly a frame mapping, a named kind (until M4), or one word of the closed referent
vocabulary `REFERENTS` below.  The referent words are not requirements: they name an object the resolution already has
(the host of an Aura, the spell's earlier target, the trigger's subject), so no player is asked and no frame decides them.
Each word declares the effect-type slots whose class reads it (``"<effect type>:<slot key>"``); a word under a slot nothing
reads is a false claim and fails closed (`target_frames.slot_problems`).  `tests/test_eng72_m3c.py` pins every pair to a
literal in the effect class that reads it.
"""

from __future__ import annotations

from typing import NamedTuple

KIND_SLOT_KEYS: frozenset[str] = frozenset({
    "target_kind", "attach_target_kind", "copy_target_kind", "creature_kind", "dealer_kind", "dest_target_kind",
    "fighter_kind", "first_target_kind", "from_target_kind", "mover_kind", "other_kind", "permanent_target_kind",
    "protected_target_kind", "recipient_target_kind", "source_target_kind", "target_creature_kind", "to_kind", "what_kind",
})

#: ENG-73 M5: a kind slot that lives inside a dict-valued param instead of at the top of the node: the outer param key
#: -> the inner key holding the requirement.  ``kind_if_flag`` is Tear Asunder's "if this spell was kicked, exile target
#: nonland permanent instead": ``{"flag": <cast-time flag>, "kind": <the replacement requirement>}``.  The inner slot is
#: judged and rewritten into a frame exactly as the top-level ones; no referent word is readable there.
NESTED_KIND_SLOTS: dict[str, str] = {"kind_if_flag": "kind"}


class Referent(NamedTuple):
    """One referent word: what it names, and the ``"<effect type>:<slot key>"`` pairs whose effect class resolves it."""

    meaning: str
    readers: frozenset[str]


def _readers(*pairs: str) -> frozenset[str]:
    return frozenset(pairs)


#: The shared subject vocabulary of the fight / "deals damage equal to its power" family (`effects.library._IMPLICIT_FIGHT_SUBJECTS`
#: and `_implicit_fight_subject`): both sides of a fight and the dealer of a one-sided blow resolve a referent word the same way.
_FIGHT_SIDES = ("fight:fighter_kind", "fight:other_kind", "damage_equal_to_power:dealer_kind")

#: word -> meaning and readers.  Card counts at PARSER_VERSION 1176 (parser-MODELED plus hand-authored): attached_permanent
#: 182, source 132, previous_target 94, trigger_subject 51, created 46, previous_target_2 8, self_enchant_target 2,
#: first_created 1.  ``equip`` is not a word of this vocabulary: it appears under ``attach_kind`` (an equip cost kind), which
#: is not a kind slot.
REFERENTS: dict[str, Referent] = {
    # RULE 303.4 / 301.5: "enchanted / equipped creature": whatever the source Aura or Equipment is attached to, read live.
    "attached_permanent": Referent("the permanent the source is attached to", _readers(
        *_FIGHT_SIDES, "tap:target_kind", "pump:target_kind", "add_counters:target_kind", "regenerate:target_kind",
        "exile:target_kind", "copy_permanent:target_kind", "destroy:target_kind", "unblockable:target_kind",
        "remove_counters:target_kind", "return_to_library:target_kind", "remove_from_combat:target_kind",
        "gain_control_until_eot:target_kind")),  # PAR-353 (Assault Suit): "gain control of equipped creature"
    # the effect's own source ("tap it", "attach it to ..."), spelt out where the default would be a RULE 115 target.
    "source": Referent("the effect's own source", _readers("tap:target_kind", "attach:target_kind")),
    # RULE 608.2c: "it" / "that creature": the first target the preceding clause of this resolution chose.
    "previous_target": Referent("the first target the preceding clause chose", _readers(
        *_FIGHT_SIDES, "exile:target_kind", "return_self_to_battlefield:target_kind")),
    # ... and "the second one" of "those creatures" (Ancient Animus).
    "previous_target_2": Referent("the second target the preceding clause chose", _readers(*_FIGHT_SIDES)),
    # RULE 603.1: the object that matched this ability's group-subject trigger condition, a different one every firing.
    "trigger_subject": Referent("the object that fired this group-subject trigger", _readers(
        *_FIGHT_SIDES, "exile:target_kind", "return_self_to_battlefield:target_kind", "return_to_hand:target_kind",
        "tap:target_kind", "sacrifice_self:target_kind", "blink:target_kind", "exchange_control:first_target_kind")),
    # RULE 608.2c: the token / object the preceding instruction of this resolution created ("attach it to the Germ").
    "created": Referent("what the preceding instruction created", _readers(
        "attach:target_kind", "transfer_event_counters:target_kind")),
    "first_created": Referent("the first object the preceding instruction created", _readers("attach:target_kind")),
    # RULE 303.4f: "return enchanted creature card to the battlefield" (Animate Dead): the graveyard card this Aura spell
    # targeted when cast, stashed on the object (`GameObject.reanimate_target_id`).
    "self_enchant_target": Referent("the graveyard card the Aura spell itself targeted", _readers(
        "return_from_graveyard:target_kind")),
}
