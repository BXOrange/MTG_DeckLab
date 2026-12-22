"""ENG-34 — the atom inventory: this engine's instruction set architecture.

Design: [docs/concepts/14_PARSER_GRAMMAR_DESIGN.md] stage S0. Evidence:
[docs/concepts/13_ORACLE_PARSER_GRAMMAR_REVIEW.md].

`13_` established that the parser enumerates whole-clause shapes over an IR
with no composition node, while the operation vocabulary underneath is
closed and small — 130 distinct operations, the top 50 covering 94.9% of the
corpus, against 21,194 whole-clause skeletons that are 93.1% singletons. The
conclusion that follows is that `EffectRegistry`'s registered types and
`RulesEngine`'s public methods are not that many *different things*: they
are a partially-filled cross-product of four independent axes (operation ×
operands × composition × linkage), written out by hand because axis 3 does
not exist.

**This module is that factoring, made machine-checkable.** It is pure data
plus queries — it imports nothing from the engine at module load and
changes no behaviour. Its job is to be *wrong loudly*:
`tests/test_isa_inventory.py` asserts every registered effect type carries a
classification and every classification names a registered type, so adding
an effect type without deciding what it is fails the suite rather than
quietly growing the enumeration `13_`'s standing gate forbids growing.

Four things live here:

- **`INSTRUCTIONS`** — the ISA proper, derived from the Comprehensive Rules
  (RULE 701's keyword actions, plus the zone-change / damage / counter /
  life / mana operations the rules use without naming as keywords), each
  with the CR rule that defines it and its **argument frame**.
- **`ROLES`** — the frame vocabulary, one shared list for parser and engine.
- **`EFFECT_TYPES`** — every registered type, classified *instruction* /
  *continuation pair* / *fusion* / *alias* / *one-card special* against
  that ISA.
- **`OPERATORS`** — the composition operators ENG-37 proposes, each
  justified by the fusions it retires. Per `14_` S0c an operator with no
  fusions behind it is not yet justified, and the test enforces that.

The **fusion** list is the load-bearing output. A fusion is two instructions
welded into one registered type because the IR cannot sequence them; the
engine states the problem itself, in `LivingWeaponEffect`:

    "there's no vocabulary for whatever the previous effect just made — an
    atomic effect class per verb pair was the only alternative."

That list is ENG-37's backlog: every composite operator has to name the
fusions it kills, and closing ENG-37 means those types are gone.

**Classification precedence.** Several types answer to more than one label
(a one-card special that is also a fusion, say). They are classified by
which axis *retires* them, most-specific first::

    CONTINUATION > FUSION > ALIAS > INSTRUCTION > SPECIAL

so ENG-35 sweeps every type that blocks on a player choice and ENG-37
sweeps every type that only exists because two instructions could not be
sequenced, regardless of how card-specific either happens to be. `SPECIAL`
is therefore a genuine residue — "not decomposable into the ISA today" —
rather than a synonym for "named after a card".
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Optional

# --- axis 2: the shared role vocabulary ------------------------------------

#: The argument-frame roles an instruction's operands are drawn from
#: (`14_` §2 axis 2). One vocabulary for both sides of the pipeline: the
#: parser fills a frame, the engine reads one. `13_` §5.6b observed 11,532
#: distinct operand shapes against ~130 operations precisely because no such
#: vocabulary was declared — every handler invented its own param names.
#:
#: Deliberately six and no more. A role earns its place by being an operand
#: the *rules* distinguish, not by being a param some handler happens to
#: take: RULE 701's keyword actions are written as "<agent> <verb>s
#: <patient>", zone changes (RULE 400.7) name a source and a destination,
#: RULE 107 supplies the amount, and RULE 611 supplies the duration of a
#: continuous effect a resolving instruction creates.
ROLE_AGENT = "agent"
ROLE_PATIENT = "patient"
ROLE_SOURCE_ZONE = "source_zone"
ROLE_DEST_ZONE = "dest_zone"
ROLE_AMOUNT = "amount"
ROLE_DURATION = "duration"

ROLES: tuple[str, ...] = (
    ROLE_AGENT, ROLE_PATIENT, ROLE_SOURCE_ZONE,
    ROLE_DEST_ZONE, ROLE_AMOUNT, ROLE_DURATION,
)


@dataclass(frozen=True)
class Instruction:
    """One operation in the ISA: a name, the CR rule defining it, a frame.

    ``frame`` is the ordered subset of `ROLES` this operation takes. It is
    the *declared* frame — what the rules give the operation — not a survey
    of what today's handlers happen to pass, which is the 11,532-shape mess
    it exists to replace.
    """

    name: str
    #: The Comprehensive Rules passage defining this operation, as the bare
    #: number this repo's ``RULE <n>`` comments use.
    rule: str
    frame: tuple[str, ...]
    note: str = ""


def _ins(name: str, rule: str, *frame: str, note: str = "") -> Instruction:
    return Instruction(name=name, rule=rule, frame=tuple(frame), note=note)


#: The ISA. RULE 701's keyword actions are the spine (701.2–701.72, read off
#: the CR text itself rather than off this engine's method list, so the diff
#: between the two is meaningful); the rest are the operations the rules use
#: constantly without calling them keyword actions — damage (RULE 120),
#: drawing (RULE 121), counters (RULE 122), life (RULE 119), mana (RULE
#: 106), the zone change itself (RULE 400.7), copying (RULE 707), and the
#: randomizers (RULE 705/706).
#:
#: ``create_continuous_effect`` is the one entry that is not a rules verb: it
#: is how a *resolving* instruction (a pump spell, an "until end of turn"
#: keyword grant) creates a RULE 611 continuous effect. It carries a
#: duration and is genuinely part of the instruction stream, which is what
#: separates it from a RULE 613 static ability — those never enter the
#: instruction stream at all (`14_` §1.1) and are deliberately absent here.
INSTRUCTIONS: dict[str, Instruction] = {
    i.name: i for i in (
        # --- RULE 701 keyword actions, in CR order ----------------------
        _ins("activate", "701.2", ROLE_AGENT, ROLE_PATIENT),
        _ins("attach", "701.3", ROLE_AGENT, ROLE_PATIENT),
        _ins("behold", "701.4", ROLE_AGENT, ROLE_PATIENT),
        _ins("cast", "701.5", ROLE_AGENT, ROLE_PATIENT, ROLE_SOURCE_ZONE),
        _ins("counter", "701.6", ROLE_AGENT, ROLE_PATIENT),
        _ins("create", "701.7", ROLE_AGENT, ROLE_PATIENT, ROLE_AMOUNT,
             note="create a token; the patient is the token's descriptor"),
        _ins("destroy", "701.8", ROLE_AGENT, ROLE_PATIENT),
        _ins("discard", "701.9", ROLE_AGENT, ROLE_PATIENT, ROLE_AMOUNT),
        _ins("double", "701.10", ROLE_AGENT, ROLE_PATIENT),
        _ins("triple", "701.11", ROLE_AGENT, ROLE_PATIENT),
        _ins("exchange", "701.12", ROLE_AGENT, ROLE_PATIENT),
        _ins("exile", "701.13", ROLE_AGENT, ROLE_PATIENT, ROLE_SOURCE_ZONE),
        _ins("fight", "701.14", ROLE_AGENT, ROLE_PATIENT),
        _ins("goad", "701.15", ROLE_AGENT, ROLE_PATIENT, ROLE_DURATION),
        _ins("investigate", "701.16", ROLE_AGENT, ROLE_AMOUNT),
        _ins("mill", "701.17", ROLE_AGENT, ROLE_PATIENT, ROLE_AMOUNT),
        _ins("play", "701.18", ROLE_AGENT, ROLE_PATIENT, ROLE_SOURCE_ZONE),
        _ins("regenerate", "701.19", ROLE_AGENT, ROLE_PATIENT),
        _ins("reveal", "701.20", ROLE_AGENT, ROLE_PATIENT, ROLE_SOURCE_ZONE),
        _ins("sacrifice", "701.21", ROLE_AGENT, ROLE_PATIENT),
        _ins("scry", "701.22", ROLE_AGENT, ROLE_AMOUNT),
        _ins("search", "701.23", ROLE_AGENT, ROLE_PATIENT, ROLE_SOURCE_ZONE),
        _ins("shuffle", "701.24", ROLE_AGENT, ROLE_SOURCE_ZONE),
        _ins("surveil", "701.25", ROLE_AGENT, ROLE_AMOUNT),
        _ins("tap", "701.26", ROLE_AGENT, ROLE_PATIENT),
        _ins("untap", "701.26", ROLE_AGENT, ROLE_PATIENT),
        _ins("transform", "701.27", ROLE_AGENT, ROLE_PATIENT),
        _ins("convert", "701.28", ROLE_AGENT, ROLE_PATIENT),
        _ins("fateseal", "701.29", ROLE_AGENT, ROLE_PATIENT, ROLE_AMOUNT),
        _ins("clash", "701.30", ROLE_AGENT, ROLE_PATIENT),
        _ins("planeswalk", "701.31", ROLE_AGENT),
        _ins("set_in_motion", "701.32", ROLE_AGENT, ROLE_PATIENT),
        _ins("abandon", "701.33", ROLE_AGENT, ROLE_PATIENT),
        _ins("proliferate", "701.34", ROLE_AGENT),
        _ins("detain", "701.35", ROLE_AGENT, ROLE_PATIENT),
        _ins("populate", "701.36", ROLE_AGENT),
        _ins("monstrosity", "701.37", ROLE_AGENT, ROLE_PATIENT, ROLE_AMOUNT),
        _ins("vote", "701.38", ROLE_AGENT, ROLE_PATIENT),
        _ins("bolster", "701.39", ROLE_AGENT, ROLE_AMOUNT),
        _ins("manifest", "701.40", ROLE_AGENT, ROLE_PATIENT, ROLE_AMOUNT),
        _ins("support", "701.41", ROLE_AGENT, ROLE_AMOUNT),
        _ins("meld", "701.42", ROLE_AGENT, ROLE_PATIENT),
        _ins("exert", "701.43", ROLE_AGENT, ROLE_PATIENT),
        _ins("explore", "701.44", ROLE_AGENT, ROLE_PATIENT),
        _ins("assemble", "701.45", ROLE_AGENT, ROLE_PATIENT),
        _ins("adapt", "701.46", ROLE_AGENT, ROLE_PATIENT, ROLE_AMOUNT),
        _ins("amass", "701.47", ROLE_AGENT, ROLE_PATIENT, ROLE_AMOUNT),
        _ins("empower_jace", "701.71", ROLE_AGENT, ROLE_PATIENT, ROLE_AMOUNT),
        _ins("learn", "701.48", ROLE_AGENT),
        _ins("venture", "701.49", ROLE_AGENT),
        _ins("connive", "701.50", ROLE_AGENT, ROLE_PATIENT, ROLE_AMOUNT),
        _ins("open_attraction", "701.51", ROLE_AGENT),
        _ins("roll_to_visit_attractions", "701.52", ROLE_AGENT),
        _ins("incubate", "701.53", ROLE_AGENT, ROLE_AMOUNT),
        _ins("ring_tempts_you", "701.54", ROLE_AGENT),
        _ins("face_villainous_choice", "701.55", ROLE_AGENT, ROLE_PATIENT),
        _ins("time_travel", "701.56", ROLE_AGENT),
        _ins("discover", "701.57", ROLE_AGENT, ROLE_AMOUNT),
        _ins("cloak", "701.58", ROLE_AGENT, ROLE_PATIENT),
        _ins("collect_evidence", "701.59", ROLE_AGENT, ROLE_AMOUNT),
        _ins("suspect", "701.60", ROLE_AGENT, ROLE_PATIENT),
        _ins("forage", "701.61", ROLE_AGENT),
        _ins("manifest_dread", "701.62", ROLE_AGENT),
        _ins("endure", "701.63", ROLE_AGENT, ROLE_PATIENT, ROLE_AMOUNT),
        _ins("harness", "701.64", ROLE_AGENT, ROLE_PATIENT),
        _ins("airbend", "701.65", ROLE_AGENT, ROLE_PATIENT),
        _ins("earthbend", "701.66", ROLE_AGENT, ROLE_PATIENT, ROLE_AMOUNT),
        _ins("waterbend", "701.67", ROLE_AGENT, ROLE_AMOUNT),
        _ins("blight", "701.68", ROLE_AGENT, ROLE_PATIENT, ROLE_AMOUNT),
        _ins("heal", "701.69", ROLE_AGENT, ROLE_PATIENT, ROLE_AMOUNT),
        _ins("recruit", "701.70", ROLE_AGENT),
        # RULE 701.72 (Star Trek): gain control and add a +1/+1 counter, or
        # put a card onto the battlefield under the agent's control with one;
        # either way the result is a Borg artifact creature (`game/assimilate.py`).
        _ins("assimilate", "701.72", ROLE_AGENT, ROLE_PATIENT),

        # --- operations the rules use without naming as keyword actions --
        _ins("deal_damage", "120", ROLE_AGENT, ROLE_PATIENT, ROLE_AMOUNT),
        _ins("prevent_damage", "615", ROLE_PATIENT, ROLE_AMOUNT, ROLE_DURATION),
        _ins("redirect_damage", "616", ROLE_PATIENT, ROLE_AMOUNT),
        _ins("draw", "121", ROLE_AGENT, ROLE_AMOUNT),
        _ins("gain_life", "119.3", ROLE_AGENT, ROLE_AMOUNT),
        _ins("lose_life", "119.4", ROLE_AGENT, ROLE_AMOUNT),
        _ins("set_life", "119.5", ROLE_AGENT, ROLE_AMOUNT),
        _ins("put_counter", "122.2", ROLE_AGENT, ROLE_PATIENT, ROLE_AMOUNT),
        _ins("remove_counter", "122.2", ROLE_AGENT, ROLE_PATIENT, ROLE_AMOUNT),
        _ins("move_counter", "122.2", ROLE_PATIENT, ROLE_AMOUNT),
        _ins("add_mana", "106.1", ROLE_AGENT, ROLE_AMOUNT),
        _ins("pay_cost", "118", ROLE_AGENT, ROLE_AMOUNT),
        _ins("reduce_costs", "601.2f", ROLE_AGENT, ROLE_AMOUNT, ROLE_DURATION,
             note="a resolving instruction leaving a player-owned discount "
                  "for the rest of the turn, not a permanent's cost static"),
        _ins("move_object", "400.7", ROLE_PATIENT, ROLE_SOURCE_ZONE, ROLE_DEST_ZONE,
             note="the general zone change every zone-specific instruction "
                  "above is a rules-named special case of"),
        _ins("haunt", "702.55", ROLE_AGENT, ROLE_PATIENT,
             note="the keyword's linked exile-and-watch action"),
        _ins("copy_object", "707", ROLE_AGENT, ROLE_PATIENT),
        _ins("gain_control", "609.4", ROLE_AGENT, ROLE_PATIENT, ROLE_DURATION),
        _ins("flip_coin", "705", ROLE_AGENT),
        _ins("roll_die", "706", ROLE_AGENT, ROLE_AMOUNT),
        _ins("random_number", "706", ROLE_AGENT, ROLE_AMOUNT,
             note="RULE 706.11's own carve-out: a card's bare \"chosen at "
                  "random\" is not a die roll and is not subject to "
                  "dice-replacement effects, so it is a separate operation "
                  "sharing 706's section rather than an alias of roll_die"),
        _ins("win_game", "104.2", ROLE_AGENT),
        _ins("lose_game", "104.3", ROLE_AGENT),
        _ins("take_extra_turn", "500.7", ROLE_AGENT, ROLE_AMOUNT),
        _ins("end_the_turn", "725", ROLE_AGENT),
        _ins("end_combat_phase", "725.2", ROLE_AGENT),
        _ins("skip_step", "500.8", ROLE_AGENT, ROLE_PATIENT),
        _ins("set_day_night", "732.1", ROLE_PATIENT,
             note="the game gains the day or night designation"),
        _ins("create_continuous_effect", "611", ROLE_PATIENT, ROLE_DURATION,
             note="a resolving instruction creating a RULE 611 continuous "
                  "effect (pump, an until-end-of-turn keyword grant). NOT a "
                  "RULE 613 static ability — those never enter the "
                  "instruction stream at all, see 14_ §1.1."),
        _ins("become_monarch", "726", ROLE_AGENT),
        _ins("take_initiative", "727", ROLE_AGENT),
        _ins("control_player", "724", ROLE_AGENT, ROLE_PATIENT, ROLE_DURATION),
        _ins("ascend", "702.131", ROLE_AGENT,
             note="get the city's blessing"),
        _ins("set_status", "110.6", ROLE_PATIENT,
             note="the designation/status markers that are not their own "
                  "RULE 701 keyword action — saddled, solved, prepared, "
                  "un-suspected, a recorded bend"),
        _ins("level_up", "711", ROLE_PATIENT, ROLE_AMOUNT,
             note="Leveler (RULE 711) and Class (RULE 717) level counters"),
        _ins("create_delayed_trigger", "603.7", ROLE_AGENT, ROLE_PATIENT,
             ROLE_DURATION),
        _ins("add_phase", "500.8", ROLE_AGENT, ROLE_PATIENT),
        _ins("add_step", "500.9", ROLE_AGENT, ROLE_PATIENT),
        _ins("imprint", "702.61", ROLE_AGENT, ROLE_PATIENT),
        _ins("mutate", "702.140", ROLE_AGENT, ROLE_PATIENT),
        _ins("phase_out", "702.26", ROLE_AGENT, ROLE_PATIENT),
        _ins("exploit", "702.110", ROLE_AGENT, ROLE_PATIENT,
             note="the keyword's own ETB \"you may sacrifice a creature\"; the sacrifice fires EXPLOITS"),
        _ins("turn_face_up", "708.8", ROLE_AGENT, ROLE_PATIENT,
             note="by an effect, not the RULE 116.2b special action — no cost"),
        _ins("turn_face_down", "708.2", ROLE_AGENT, ROLE_PATIENT,
             note="a permanent on the battlefield turned face down in place by an effect (MEC-196); RULE 708.2b: "
                  "no-op on one already face down"),
        _ins("chaos_ensues", "901.15", ROLE_AGENT,
             note="Planechase (RULE 901) — the chaos ability of the face-up "
                  "plane. Sibling of planeswalk/set_in_motion/abandon, which "
                  "the CR does list under RULE 701."),
        _ins("choose", "601.2b", ROLE_AGENT, ROLE_PATIENT,
             note="the continuation point: the instruction stream suspends "
                  "here and resumes with the answer. ENG-35's subject."),
    )
}


# --- axis 3: the composition operators (ENG-37 / `14_` S3) -----------------

#: The nesting nodes ENG-37 adds to `EffectSpec`. Named here rather than in
#: `spec.py` because `14_` S0c makes the justification a property of *this*
#: inventory: an operator is warranted only by the fusions it retires, and
#: `tests/test_isa_inventory.py` fails an operator that names none.
OP_SEQ = "seq"
OP_IF_ELSE = "if_else"
OP_OPTIONAL = "optional"
OP_FOR_EACH = "for_each"
OP_BIND = "bind"

OPERATORS: tuple[str, ...] = (OP_SEQ, OP_IF_ELSE, OP_OPTIONAL, OP_FOR_EACH, OP_BIND)


class Classification(str, Enum):
    """What a registered effect type *is*, relative to the ISA.

    Five of these are `14_` S0a's own vocabulary. Two more —
    `STATIC` and `REPLACEMENT` — are a finding of doing the
    classification rather than a departure from it: `14_` §1.1 rules both
    out of the instruction stream on purpose (a RULE 613 static is a
    continuously re-derived constraint, a RULE 614 replacement is event
    middleware), so forcing either into "instruction" would put ~4,000
    lines of grammar in the wrong layer — the exact mistake §1.1 exists to
    prevent. They are recorded as what they are and excluded from the ISA
    coverage assertions.
    """

    #: A one-to-one realisation of an `INSTRUCTIONS` entry.
    INSTRUCTION = "instruction"
    #: Blocks on a player choice: a `request_*`/`resolve_*_choice` pair, or
    #: a type that opens a `pending_choice`. **ENG-35's backlog.**
    CONTINUATION = "continuation_pair"
    #: Two or more instructions welded into one type because the IR cannot
    #: sequence them. **ENG-37's backlog** — each names the operator that
    #: retires it.
    FUSION = "fusion"
    #: The same instruction as another entry, differing only on an operand
    #: (a narrower patient, a duration, a referent). Axis 1 × axis 2, spelled
    #: out as a new row.
    ALIAS = "alias"
    #: Bespoke: not decomposable into today's ISA. The honest residue.
    SPECIAL = "one_card_special"
    #: RULE 613 constraint, outside the instruction stream (`14_` §1.1).
    STATIC = "static"
    #: RULE 614/616 event middleware, outside the instruction stream.
    REPLACEMENT = "replacement"
    #: **Axis 3 itself** (ENG-37). `14_` §1.1 describes the effect types as a
    #: cross-product of operation × operands × composition × linkage and
    #: observes that the composition axis does not exist — which is exactly
    #: why `FUSION` has 84 members. These five types *are* that axis
    #: (`game/effects/composition.py`), so they are neither instructions nor
    #: fusions of instructions: they are what a fusion decomposes *into*.
    COMPOSITION = "composition"


@dataclass(frozen=True)
class TypeEntry:
    """One registered effect type's place in the factoring."""

    type_name: str
    classification: Classification
    #: For INSTRUCTION/ALIAS: the `INSTRUCTIONS` key it realises.
    instruction: Optional[str] = None
    #: For FUSION: the instructions it welds, in the order it runs them.
    parts: tuple[str, ...] = ()
    #: For FUSION: which `OPERATORS` entry retires it.
    operator: Optional[str] = None
    note: str = ""


# --- the classification tables ---------------------------------------------
#
# Source data, grouped by classification. `EFFECT_TYPES` is assembled from
# these at import; the tables are the readable, editable form. Adding a type
# to `EffectRegistry` without adding it to exactly one of these fails
# `tests/test_isa_inventory.py`.

#: INSTRUCTION — type name -> the ISA operation it realises one-to-one.
_INSTRUCTION_TYPES: dict[str, str] = {
    # PAR-203: "choose a creature type / color / card name" mid-resolution (RULE 608.2d) stamps the answer on the source
    # and suspends only through the ordinary `seq` body that follows it (no answer protocol of its own to count).
    "choose_for_source": "choose",
    # RULE 608.2d: ask one player a closed question mid-resolution and keep the answer for a later `if_else`
    # (Blufferfish / Gollum, Scheming Guide's guessing games); the note is a `choose` the source remembers.
    "ask_player": "choose",
    "reveal_hand": "reveal",  # RULE 701.20: a whole hand becomes public (Smart Ass)
    "exile_named_from_zones": "search",
    "same_name_search": "search",  # a reference operand over the existing search continuation
    "exiled_from_hand_follow_up": "search",  # the sweep's own "draws a card for each card exiled from their hand"

    "reveal_hand_discard_all": "discard",
    "reveal_hand_tally": "reveal",  # PAR-298 (RULE 701.20a): Blood Oath / Fertile Imagination
    "complete_turn_life_loss": "lose_life",
    "reveal_opponents_hands": "reveal",
    "reveal_top_library": "reveal",
    "creature_damage_life_floor": "deal_damage",
    "damage_life_floor_static": "deal_damage",
    "haunted_owner_damage": "deal_damage",
    "control_while_haunted": "gain_control",
    "gain_control_of_cast_targets": "gain_control",
    "delay_return_dying_subject": "create_delayed_trigger",
    "adapt": "adapt",
    "add_counters": "put_counter",
    "copy_placed_counters": "put_counter",  # event kind/amount are operands of the same instruction
    "add_counters_up_to_capped": "put_counter",
    "add_entry_counters": "put_counter",
    "add_mana": "add_mana",
    "amass": "amass",
    "empower_jace": "empower_jace",
    "attach": "attach",
    "become_copy_permanent": "copy_object",
    "exile_creature_token_copy": "copy_object",
    "exile_chosen_graveyard_card": "exile",
    "exile_own_and_other_creatures": "exile",
    "court_copy": "copy_object",
    "copy_player_creatures": "copy_object",
    "become_copy_paid_exile": "copy_object",
    "become_monarch": "become_monarch",
    "blight": "blight",
    "bolster": "bolster",
    "chaos_ensues": "chaos_ensues",
    "clash": "clash",
    "class_level": "level_up",
    "coin_flip": "flip_coin",
    "collect_evidence": "collect_evidence",
    "color": "create_continuous_effect",
    "connive": "connive",
    "control_change": "gain_control",
    "control_player": "control_player",
    "counter": "counter",
    "create_delayed_trigger": "create_delayed_trigger",
    "create_turn_trigger": "create_delayed_trigger",
    "create_token": "create",
    "exile_top_play_then_burn": "exile",  # Dragonhawk: exile X, play them, burn for what stays exiled
    "behold_then": "behold",  # RULE 701.4: behold, then the "if you do" payoff
    "fight_each_opposing_creature": "fight",  # Ezuri's Predation: a Beast per opposing creature, each fights one
    "reselect_attack": "set_status",  # Misleading Signpost: sets which defender an attacking creature attacks (RULE 506.3)
    "draw_per_damage_dealt_to_source": "draw",  # Grothama: each player draws per damage they dealt to it
    "attacked_curse_gold": "create",  # Curse of Opulence: Gold for the controller and the attacker
    "damage": "deal_damage",
    "destroy": "destroy",
    "detain": "detain",
    "discard": "discard",
    "discover": "discover",
    "draw": "draw",
    "earthbend": "earthbend",
    "end_the_turn": "end_the_turn",
    "end_combat_phase": "end_combat_phase",
    "endure": "endure",
    "exchange_control": "exchange",
    "exile": "exile",
    "explore": "explore",
    "extra_combat_phase": "add_phase",
    "additional_end_step": "add_step",
    "additional_beginning_phase": "add_phase",
    "fateseal": "fateseal",
    "fight": "fight",
    "forage": "forage",
    "gain_life": "gain_life",
    "get_city_blessing": "ascend",
    "goad": "goad",
    "grant_keyword": "create_continuous_effect",
    "harness": "harness",
    "heal": "heal",
    "imprint": "imprint",
    "learn": "learn",
    "lose_game": "lose_game",
    "lose_life": "lose_life",
    "meld": "meld",
    "manifest": "manifest",
    "manifest_dread": "manifest_dread",
    "exploit": "exploit",
    "turn_face_up_chosen": "turn_face_up",
    "turn_face_down": "turn_face_down",
    "reduce_spell_costs_this_turn": "reduce_costs",
    "mill": "mill",
    "monstrosity": "monstrosity",
    "move_counters": "move_counter",
    "mutate": "mutate",
    "phase_out": "phase_out",
    "planeswalk": "planeswalk",
    "populate": "populate",
    "proliferate": "proliferate",
    "random_number": "random_number",
    "recruit": "recruit",
    "redirect_damage_to_target_creature": "redirect_damage",
    "redirect_damage_shield": "redirect_damage",  # PAR-216: the general one-shot redirect (RULE 616.1)
    "regenerate": "regenerate",
    "remove_counters": "remove_counter",
    "remove_exact_counters": "remove_counter",
    "roll_die": "roll_die",
    "sacrifice": "sacrifice",
    "scry": "scry",
    "look_reorder_top": "scry",
    "search": "search",
    "set_life": "set_life",
    "set_day_night": "set_day_night",
    "shuffle": "shuffle",
    "skip_step": "skip_step",
    "surveil": "surveil",
    "suspect": "suspect",
    "take_extra_turn": "take_extra_turn",
    "take_initiative": "take_initiative",
    "tap": "tap",
    "the_ring_tempts_you": "ring_tempts_you",
    "time_travel": "time_travel",
    "transfer_event_counters": "put_counter",  # the departed object's snapshot counters (PAR-120)
    "transform": "transform",
    "flip": "transform",  # RULE 710: a flip card's one-way face change, the same agent/patient shape as 701.27
    "untap_self": "untap",
    "venture": "venture",
    "vote": "vote",
    "win_game": "win_game",
}

#: ALIAS — type name -> the ISA operation it is a narrowed/renamed form of.
#: These are axis 1 × axis 2: the same operation with a different operand
#: (a specific patient, a duration, a referent), spelled out as its own
#: registry row because the frame is not expressible. `create_continuous_
#: effect` dominates for the same reason: every "gains <keyword> until end
#: of turn" grant is one operation with a different keyword operand.
_ALIAS_TYPES: dict[str, str] = {
    # ENG-75: the effect types ENG-73 left pinned under `game/effects/` as "specials" are one instruction each.
    "face_down_pile": "exile",  # PAR-330, RULE 406.3: a face-down pile exiled, shuffled, then manifested / cloaked / put on top
    "connived_event": "connive",  # RULE 701.50f: the completion half, queued as the discard's `then_specs` tail
    "become_aura": "create_continuous_effect",  # RULE 303.4f: grants the Aura's Enchant ability beside the subtype change
    "dies_return_as_enchantment": "move_object",  # RULE 400.7: graveyard -> battlefield, as an enchantment
    "time_counters": "put_counter",  # RULE 122.1: add/remove time counters over a permanent-or-suspended-card pool
    "expropriate_gain_control": "gain_control",  # RULE 701.38: the vote queue's tail, one owned permanent per voter
    "draw_lose_life_counter_removed_delta": "draw",  # the remove-counters choice's tail: draw N, lose N life
    "draw_mill_if_discarded": "draw",  # the optional discard's tail: if a card was discarded, draw N then mill M
    # Copy's operands are the card snapshot retained by this activation's cost.
    "copy_paid_exile_twice": "copy_object",
    "copy_exiled_card_x_times": "copy_object",  # Infinite Diversity: X copies of the card exiled earlier this resolution
    # One source-duration continuous grant with type/ability payloads.
    "treasure_transformation_until_source_leaves": "create_continuous_effect",
    "destroy_same_name": "destroy",
    "exile_until_total_mana_value": "exile",  # Improvisation Capstone: exile until a running mana-value total
    "destroy_greatest_power_per_opponent": "destroy",  # Highcliff Felidar: each opponent's greatest-power creature
    "counters_per_other_entered_this_turn": "put_counter",  # Geralf, the Fleshwright: "for each other Zombie…"
    "exile_same_name_tokens": "exile",
    "mill_each_player_may_cast_milled": "mill",
    # Multiverse Reforged (PLAY-ALL): one-card-family aliases over the instruction their body is built on.
    "mill_attackers_each_player_cast_free": "mill",
    "exile_creatures_reveal_that_many": "exile",
    "replace_target_with_revealed": "exile",
    "reveal_opponent_library_steal": "reveal",
    "tokens_per_discarded_card_type": "create",
    # Batch 2 hand-authored singletons: one-card families over the instruction their body is built on.
    "damage_source_sacrifice_or_lose_life": "lose_life",
    "exile_target_spell_and_plot": "exile",
    "choose_distinctly_named_tokens_to_copy": "choose",
    # Counter Blitz (PLAY-ALL).
    "add_counter_matching_type": "put_counter",
    "damage_opponents_by_discarded_mana_value": "deal_damage",
    "exile_top_play_until_next_exile": "exile",
    "attach_equipment": "attach",
    "transfer_sacrificed_legacy": "move_counter",
    "destroy_artifact_or_land_per_opponent": "destroy",
    "each_opponent_returns_greatest_mv_creature": "move_object",
    "exile_creature_card_make_spirit": "exile",
    "return_trigger_subject_to_hand": "move_object",
    "put_entering_into_graveyard": "move_object",  # RULE 614.12 — Mox Diamond's declined entry
    "prevent_attacking_planeswalkers_this_turn": "create_continuous_effect",
    "coin_of_fate_split": "move_object",
    "cast_exiled_with_source": "cast",
    "mark_event_log": "set_status",
    "counter_recipients_action": "put_counter",
    "accept_offer": "set_status",  # RULE 608.2c: records that a player said yes to an optional offer
    "discarded_this_way_riders": "discard",
    "exile_random_graveyard_cards_cast_free": "exile",
    "exile_instant_sorcery_from_each_graveyard": "exile",
    "add_counters_to_trigger_damaged_player": "put_counter",
    "add_player_counters": "put_counter",
    # Garnet, Princess of Alexandria's own +1/+1 payoff tail (PAR-67) — a
    # `then_specs` continuation of `remove_lore_counter_from_chosen_sagas_
    # then_add_counters`'s own choice, not itself a second pause.
    "add_counters_from_saga_lore_removed_delta": "put_counter",
    "attach_triggering_permanent": "attach",
    # PAR-123: names the object a group trigger fired for as the referent of a later pronoun.
    "trigger_subject_referent": "choose",
    "trigger_related_referent": "choose",  # PAR-227: the other creature of a block relation
    # MEC-126: a targeted body fanned out over the target and the objects sharing a colour with it.
    "target_group": "choose",
    "unattach": "attach",
    "attacker_creates_attacking_token": "create",
    "become_copy_until_eot": "copy_object",
    "copy_for_duration": "copy_object",  # PAR-223: shared clock/recipient/template axes
    "become_copy_of_imprinted_until_eot": "copy_object",  # Dermotaxi — the copied object is the Imprint-exiled card
    "become_copy_group_until_eot": "copy_object",
    "become_copy_of_target": "copy_object",
    "become_prepared": "set_status",
    "become_unprepared": "set_status",  # RULE 723.3b
    "remove_from_combat": "set_status",  # RULE 506.4 — Observed Stasis
    "become_saddled": "set_status",
    "become_solved": "set_status",
    "unlock_door": "set_status",  # RULE 709.5f/709.5g — Rooms' designations (MEC-111)
    "reveal_top_type_picks": "reveal",  # RULE 701.20 — Hurkyl: reveal N, one optional pick per card type
    "random_room_half_token": "create",  # RULE 111.5/707.2 — Blu: token copy of a random Room's chosen half
    "remember_card_name": "set_status",
    "pump_attacker_per_other_attacker": "create_continuous_effect",
    "prevent_source_damage_until_next_turn": "create_continuous_effect",
    "return_exiled_batch_to_hand": "move_object",
    "timed_player_prohibition": "create_continuous_effect",
    "restrict_target_player_this_turn": "create_continuous_effect",
    "bounce_own_land_from_trigger": "move_object",
    "cant_block_this_turn": "create_continuous_effect",
    "cant_be_regenerated": "create_continuous_effect",
    "deny_regen_to_damaged": "create_continuous_effect",
    "cast_exiled_face_down": "cast",
    "cast_target_elemental_from_graveyard_free": "cast",
    "cheat_creature_from_hand": "move_object",
    "combat_restriction_this_turn": "create_continuous_effect",
    # RULE 611 / 510.1: a resolving turn-scoped combat-assignment restriction.
    "assign_no_combat_damage": "create_continuous_effect",
    "copy_ability": "copy_object",
    "copy_target_ability": "copy_object",
    "counter_ability": "counter",
    "copy_imprinted_card": "copy_object",
    "copy_permanent": "copy_object",
    "copy_sacrificed": "copy_object",
    "target_player_tokens_then_shrink": "create",
    "target_player_copies_creature": "copy_object",
    "paradigm_exile": "exile",
    "paradigm_cast_copy": "copy_object",
    "sacrificed_counters_damage": "deal_damage",
    "mill_recover_card_else": "mill",
    "exile_graveyard_card_then_modal": "exile",
    "graveyard_exile_modal_payoff": "create_delayed_trigger",
    "copy_spell": "copy_object",
    "demonstrate_copy": "copy_object",  # RULE 702.144a Demonstrate body
    "copy_self_spell": "copy_object",
    "create_emblem": "create",
    "create_token_for_linked_exile": "create",
    # ENG-37 re-derivation: not a `create`+`copy_object` weld. The "copy" is
    # the token's printed descriptor, resolved from a clamped card-*name*
    # string (parser data), never RULE 707 `copy_object` operating on a live
    # game object — that is `create_token_copy_of_linked_exile`, which stays a
    # fusion. This is `create` with a copy-descriptor operand.
    "create_token_copy_of_named": "create",
    "damage_equal_to_counters": "deal_damage",
    "damage_specific": "deal_damage",
    "damage_equal_to_power": "deal_damage",
    "damage_life_floor": "deal_damage",
    "deal_damage_to_chosen_player": "deal_damage",
    "destroy_each_with_mana_value": "destroy",
    "destroy_specific": "destroy",
    "dig_until": "reveal",
    # ENG-37 B5: reveal a library top card + stash it as the `revealed`
    # referent; move that stashed card; cast it for free. Each is one
    # atomic RULE 701.20 / RULE 400 / RULE 601 action — the branching that
    # used to weld them into `reveal_top_*` fusions is now an `if_else`/
    # `bind` node between them.
    "reveal_top": "reveal",
    "put_revealed_card": "move_object",
    "cast_revealed_free": "cast",
    "double_counters_on_target": "double",
    "draw_cards_discarded_delta": "draw",
    "draw_controlled_chosen_creature_type": "draw",
    "draw_each_player_with_creature_power": "draw",
    # ENG-37 re-derivation: a one-"part" fusion (`("draw",), if_else`) is not
    # a weld — it is one `draw` gated on a live board comparison ("its power
    # greater than each other creature's"), the same shape as the three
    # dynamically-scoped `draw_*` aliases above. The bespoke gate is a
    # condition operand, not a second instruction.
    "draw_if_trigger_object_greatest_power": "draw",
    "draw_per_attached_aura_controller": "draw",
    "each_creature_you_control_damages_each_opponent": "deal_damage",
    "each_opponent_counter_own_creature": "put_counter",
    "exchange_control_spell": "exchange",
    "exchange_life_total_with_toughness": "exchange",
    "exchange_life_totals": "exchange",
    "exile_all_graveyards": "exile",
    "exile_bottom_graveyard_card": "exile",
    "exile_any_number_you_control": "exile",
    # ENG-37 B7: "exile all the cards from your hand" — one atomic move of a
    # hidden zone, the sibling of `exile_library`. The fused
    # `exile_hand_then_draw_that_many` it replaced is retired (`bind` over
    # `resource: hand_size` around this + `draw`).
    "exile_hand": "exile",
    # PAR-74: "target opponent exiles a card from their hand" — an
    # interactive per-card pick (RULE 701.5a, `exile_hand_choice`), unlike
    # `exile_hand`'s untargeted whole-hand move, but the same RULE 701.13
    # primitive underneath.
    "exile_hand_card": "exile",
    "picked_cards_referent": "exile",  # ENG-58: publishes the just-picked card as the next sentence's referent
    "time_counters_on_exiled": "put_counter",  # PAR-118: time counters = mana value on the card just exiled
    "remove_time_counters_from_exile": "remove_counter",  # PAR-118: Alaundo's per-owner sweep
    "look_at_hand": "reveal",
    "exile_library": "exile",
    "exile_own_graveyard_card_mana_value_x": "exile",
    "exile_specific": "exile",
    "exile_target_graveyard": "exile",
    "exile_top_of_library": "exile",
    "exile_random_graveyard_card": "exile",
    "exile_trigger_damaged_creature": "exile",
    # ENG-37 re-derivation: exile with a "you may play/cast the exiled
    # card" rider is *one* atomic operation, not an `exile` +
    # `create_continuous_effect` weld — `RulesEngine.exile_with_play_
    # permission` (`impulsive_draw`, Light Up the Stage) does the whole
    # thing in one call, and `exile_triggering_discard_may_play_this_turn`
    # (Containment Construct) is the same move-to-exile-with-a-play-flag
    # for the discard trigger's own card. The play window is a
    # `GameState.temp_play_permissions` stamp read by `can_cast`, not a
    # RULE 611 continuous effect in the instruction stream.
    "impulsive_draw": "exile",
    "grant_play_window_previous_exiled": "exile",  # the play-window half of an exile-and-may-play (same stamp as above)
    "cast_window_exiled_pool": "cast",  # PAR-167: the casting window after an exile clause
    "exile_triggering_discard_may_play_this_turn": "exile",
    "exile_until_duplicate_name": "exile",
    "free_cast_from_hand": "cast",
    "look_top_cast_free": "cast",  # Velomachus Lorehold: look at top N, cast one free
    "gain_control_attached": "gain_control",
    "assimilate": "assimilate",  # MEC-140: RULE 701.72, the targeted and linked-pool forms
    "assimilate_from_library": "assimilate",  # Gift of Perfection / The Borg Queen: dig, then assimilate the hit
    "exile_return_assimilated": "exile",  # The Best of Both Worlds III: blink the Borg assimilated with the Saga
    "gain_control_by_source": "gain_control",
    "give_control": "gain_control",  # PAR-277: Donate, a recipient other than the ability's controller
    "take_contested_land": "gain_control",  # Turf War: chosen contested land, control + untap
    "gain_control_of_all_commanders": "gain_control",
    "random_nonland_control": "gain_control",
    "reveal_matching_spell_value": "cast",
    "coin_flip_destroy_or_pay_repeat": "flip_coin",
    "unattached_projectile": "deal_damage",
    "combat_prevention_tokens": "prevent_damage",
    "search_different_room_name": "search",
    "tap_creature_strike": "deal_damage",
    "cost_tapped_power_damage": "deal_damage",
    "exile_cost_sacrificed": "exile",
    "half_x_recoil": "deal_damage",
    "mountain_recoil": "deal_damage",
    "war_cry": "create_continuous_effect",
    "floating_combat_tax": "create_continuous_effect",
    "each_player_counter_then_attack_bar": "create_continuous_effect",
    "fell_beast_shriek": "goad",
    "blitzwing_life_echo": "lose_life",
    "blitzwing_random_ability": "create_continuous_effect",
    "blitzwing_convert": "transform",
    "flamewar_upgrade": "transform",
    "flamewar_intel_exile": "exile",
    "flamewar_recover_intel": "move_object",
    "optimus_attack_bolster": "put_counter",
    "optimus_return_converted": "transform",
    "megatron_convert_mana": "transform",
    "megatron_sacrifice": "sacrifice",
    "megatron_split_damage": "deal_damage",
    "megatron_excess_convert": "transform",
    "dragon_brothers_memory": "create_continuous_effect",
    "dragon_brothers_choose": "choose",
    "dragon_brothers_manifest_hand": "manifest",
    "dragon_brothers_elder": "create",
    "guile_shuffle": "shuffle",
    "each_player_chooses_type_return_all": "move_object",  # PAR-336 Patriarch's Bidding: each player names a type, then all return
    "chandra_exile_cast_or_burn": "exile",  # PAR-336: exile the top card, offer the cast, burn if it stays uncast
    "alara_exile": "exile",
    "alara_take_hand": "move_object",
    "alara_bottom_rest": "move_object",
    "maelstrom_artifact": "move_object",
    "maelstrom_copy": "copy_object",
    "maelstrom_counters": "put_counter",
    "arcavios_search": "search",
    "tarkir_reveal_dragons": "reveal",
    "tarkir_revealed_dragons_damage": "deal_damage",
    "gain_control_of_spell": "gain_control",
    "gain_control_until_eot": "gain_control",
    "gain_target_activated_abilities": "create_continuous_effect",
    "grant_activated_ability": "create_continuous_effect",
    "grant_equip_ability": "create_continuous_effect",
    "grant_crew_ability": "create_continuous_effect",
    "grant_borrowed_activated_ability": "create_continuous_effect",
    "grant_cant_be_countered": "create_continuous_effect",
    "grant_cant_be_target_of_spell_color": "create_continuous_effect",
    "grant_cant_be_target_of_opponents": "create_continuous_effect",
    "grant_cant_lose_this_turn": "create_continuous_effect",
    "grant_conditional_cast_from_exile": "create_continuous_effect",
    "grant_cycling_to_hand": "create_continuous_effect",
    "grant_zone_keyword": "create_continuous_effect",  # Sedris/Dregscape Sliver: graveyard Unearth (RULE 702.84a)
    "grant_damage_multiplier_this_turn": "create_continuous_effect",
    "grant_die_to_exile_this_turn": "create_continuous_effect",
    "grant_beam_me_up": "create_continuous_effect",  # Scotty, Miracle Worker (RULE 702.196a)
    "grant_escape": "create_continuous_effect",
    "grant_evoke": "create_continuous_effect",
    "grant_replicate": "create_continuous_effect",
    "grant_warp": "create_continuous_effect",
    "grant_next_spell_cascade": "create_continuous_effect",
    "grant_offspring": "create_continuous_effect",
    "grant_flash_until_eot": "create_continuous_effect",
    "grant_flashback_to_target": "create_continuous_effect",
    "grant_graveyard_cast_permission_this_turn": "create_continuous_effect",
    "grant_self_adventure_cast_from_graveyard": "create_continuous_effect",  # Hildibrand Manderville
    "play_cards_exiled_with_source": "create_continuous_effect",  # Urianger Augurelt
    "grant_sunburst_to_triggering_spell": "create_continuous_effect",
    "grant_entry_counters_to_triggering_spell": "create_continuous_effect",
    "grant_keyword_to_trigger_subject": "create_continuous_effect",
    "grant_keywords_to_chosen_type_until_eot": "create_continuous_effect",
    "grant_life_for_mana_pip": "create_continuous_effect",
    "grant_mana_ability": "create_continuous_effect",
    "grant_protection": "create_continuous_effect",
    # The mass-selector sibling of `grant_protection` — a fixed colour granted
    # to a group ("creatures you control") rather than one RULE 115 target.
    "grant_fixed_protection_group": "create_continuous_effect",
    "grant_retrace": "create_continuous_effect",
    "grant_self_activated_ability": "create_continuous_effect",
    "grant_skip_extra_turns": "create_continuous_effect",
    "grant_static_ability": "create_continuous_effect",
    "grant_triggered_ability": "create_continuous_effect",
    "grant_until": "create_continuous_effect",
    "haunt": "haunt",
    "graveyard_play_permission_this_turn": "create_continuous_effect",
    "graveyard_cast_pool_this_turn": "create_continuous_effect",
    "graveyard_to_library_bottom_random": "move_object",
    "haunt_linked_death": "create_delayed_trigger",
    # RULE 603.12: a reflexive "When you do, …" trigger is created during
    # resolution and triggers at once — the same instruction as a delayed one.
    "reflexive_trigger": "create_delayed_trigger",
    "install_temporary_player_trigger": "create_delayed_trigger",
    "look_at_cards": "reveal",
    "lose_all_player_counters": "remove_counter",
    "lose_game_trigger_damaged_player": "lose_game",
    # Polluted Cistern's own amount computation (distinct card types in one
    # mill batch) — the same instruction, a bespoke amount operand.
    "lose_life_for_milled_card_types": "lose_life",
    "mark_cant_be_countered": "create_continuous_effect",
    "cant_be_countered_this_turn": "create_continuous_effect",
    "mill_until_creature": "mill",
    "move_all_plus_one_counters_from_self": "move_counter",
    "phase_out_all_you_control": "phase_out",
    "phase_out_proliferated": "phase_out",
    "prevent_all_combat_damage": "prevent_damage",
    # The source-scoped sibling of `prevent_all_combat_damage`'s player-scoped
    # Fog effect — "prevent all combat damage this effect's source would deal".
    "prevent_combat_damage_dealt": "prevent_damage",
    "prevent_combat_damage_to_and_by": "prevent_damage",
    "prevent_combat_damage_by_blocker_and_blocked": "prevent_damage",  # Sewers of Estark
    "prevent_attacking_player_this_turn": "create_continuous_effect",
    "prevent_damage_from_target": "prevent_damage",
    "prevent_damage_shield": "prevent_damage",
    "pt_set": "create_continuous_effect",
    "pt_switch": "create_continuous_effect",
    "pump": "create_continuous_effect",
    # PAR-81: the *resolving* one-shot sibling of "pt_switch" just above
    # (a granted/printed standing ability) — same layer-7e swap, stamped
    # as a temporary until-end-of-turn effect instead.
    "switch_power_toughness": "create_continuous_effect",
    "put_commander_into_hand": "move_object",
    "put_equal_or_lesser_mv_from_hand": "move_object",
    "put_from_hand_onto_battlefield": "move_object",
    "group_put_from_hand": "move_object",
    "put_from_defending_hand": "move_object",
    "put_hand_cards_on_library": "move_object",
    "put_hand_on_bottom": "move_object",
    "put_self_onto_battlefield_from_hand": "move_object",
    "radiation_life_gain": "gain_life",
    "record_bend": "set_status",
    "regain_control_of_owned_creatures": "gain_control",
    "remove_all_abilities": "create_continuous_effect",
    "remove_keyword": "create_continuous_effect",
    "remove_suspected": "set_status",
    "return_chosen_creature_type_from_graveyard": "move_object",
    "return_creatures_by_power_parity": "move_object",
    "return_dying_subject_to_battlefield": "move_object",
    "return_from_graveyard": "move_object",
    # MEC-180 Animate Spell: the spell the Aura is attached to moves from the stack to the battlefield.
    "put_enchanted_spell_onto_battlefield": "move_object",
    "return_creature_to_dead_creature_owner": "move_object",  # Reincarnation: the pick returns for the dead creature's owner
    "return_remembered_graveyard_cards": "move_object",
    "return_captured_graveyard_card": "move_object",
    "return_linked_exile": "move_object",
    "return_exiled_named": "move_object",
    "return_self_from_graveyard": "move_object",
    "return_self_from_graveyard_to_hand": "move_object",
    "return_self_from_graveyard_untargeted": "move_object",
    "return_self_to_battlefield": "move_object",
    "return_shared_type_permanent": "move_object",
    "exile_instead_of_leaving": "create_continuous_effect",
    "return_specific_to_battlefield": "move_object",
    "return_specific_to_command_zone": "move_object",
    "return_specific_to_hand": "move_object",
    "put_library_top_on_bottom": "move_object",  # RULE 401.4: changes position within the same library
    "put_specific_on_library_bottom": "move_object",  # PAR-276: moves, then the reflexive draw (RULE 603.12)
    "return_to_hand": "move_object",
    "return_commanders_to_command_zone": "move_object",
    "return_to_library": "move_object",
    "return_uncast_exiled": "move_object",
    # ENG-37 batch 3 (`14_` S3, B8): one atomic engine primitive each,
    # untargeted + always-self, despite a multi-part `parts` tuple — the same
    # "welds only on paper" case as the shuffle family. The rules-salient
    # action is a RULE 701.27 transform (a permanent ends up as its other
    # face); the exile / graveyard round-trip is the *mechanism* that yields a
    # fresh RULE 400.7 object, an operand of `transform` rather than a second
    # instruction. `reveal_top_then_transform` is a `transform` gated on a
    # library-top `criteria` check with no "else" branch — a condition
    # operand, exactly like `draw_if_trigger_object_greatest_power` → `draw`
    # (batch 2). (`dies_return_as_enchantment` /
    # `return_dies_as_new_permanent` / `put_hand_card_on_bottom_then_draw` were
    # checked the same way. Today: the first is an alias of `move_object` (ENG-75;
    # it appends a type-setting static to the *returned* object, an operand of the
    # return); the second is a one-card special behind the catalogue (Harold and
    # Bob, ENG-73 M4b; it builds a synthetic card and can take a RULE 115 target);
    # the third stays a continuation, a genuine move-then-draw.)
    "return_from_graveyard_transformed": "transform",
    "reveal_top_then_transform": "transform",
    "reveal_until": "reveal",
    # "Target opponent reveals a card at random from their hand." (Planeswalker's
    # Favor, PAR-80) and its "…if you named it" sibling — a random, not a chosen,
    # patient, so no continuation opens.
    "reveal_random_hand_card": "reveal",
    "reveal_random_hand_card_if_named": "reveal",
    "sacrifice_attached_permanent": "sacrifice",
    # MEC-180 Animate Spell: the owner's cast offer is the RULE 608.2g window; the instruction itself is the sacrifice.
    "sacrifice_enchanted_card_unless_cast": "sacrifice",
    "sacrifice_permanents_per_counter": "sacrifice",
    "sacrifice_self": "sacrifice",
    "sacrifice_specific": "sacrifice",
    "damage_source_pays_or_loses_life": "lose_life",  # Elesh Norn: the damaging source's controller pays {1} or loses 2
    "add_counters_to_captured": "put_counter",  # Foe-Razer Regent: delayed counters on the captured fighter
    # Killing Wave's own per-creature "unless" iteration item — already
    # selected by the surrounding untargeted loop, no fresh target/choice.
    "sacrifice_target": "sacrifice",
    "sacrifice_previous_dealer": "sacrifice",
    "sacrifice_chosen_then": "sacrifice",
    "discard_chosen_then": "discard",
    # The subject's controller sacrifices a permanent of their own choosing —
    # same instruction, the "of their choice" idiom RULE 601.2c already covers
    # generically rather than opening a fresh continuation.
    "sacrifice_controller_permanent": "sacrifice",
    # "Sacrifice ~ unless it attacked this turn." (Instill Furor) — an
    # objective conditional consequence (RULE 508's own `attacked_this_turn`
    # marker), not a payment choice, so this is a gated instruction, not a
    # continuation.
    "sacrifice_unless_attacked": "sacrifice",
    "set_copy_target": "copy_object",
    # RULE 613 layer-1 continuous copy, conditionally active; its condition
    # is an operand of one static instruction, not an if/else composition.
    "conditional_copy": "create_continuous_effect",
    "set_forced_voter": "vote",
    # ENG-37 re-derivation: RULE 701.24 shuffle already subsumes moving the
    # cards in — "shuffle <X> into <a> library" is one atomic action, not a
    # `move_object`+`shuffle` weld. `shuffle_self_into_library` is the Aura/
    # self form; `shuffle_graveyard_into_library` the whole-graveyard form
    # (Paradigm Shift). Both read as one instruction with a ``subject``
    # operand. (`shuffle_target_graveyard_cards_into_library` is *not* here —
    # it opens a RULE 601.2c pick, so it is continuation-shaped, not an alias.)
    "shuffle_graveyard_into_library": "shuffle",
    # ENG-37 B7: the wheel family's first sentence ("shuffle your hand and
    # graveyard into your library") — one RULE 701.20 action with a
    # ``scope`` operand, the "then draws N" tail now a sibling `draw`. The
    # fused `wheel`/`wheel_of_fortune`/`windfall` types it replaced are
    # retired (`seq`/`bind` over this + `draw`).
    "shuffle_hand_and_graveyard_into_library": "shuffle",
    "shuffle_self_into_library": "shuffle",
    "skip_next_untap": "skip_step",
    "skip_next_step": "skip_step",
    "establish_day_on_entry": "skip_step",
    "skip_untap_step": "skip_step",
    "subject_damages_each_opponent_equal_to_power": "deal_damage",
    "tap_matching_lands": "tap",
    "tap_permanents_per_counter": "tap",
    "target_player_counter_each_creature": "put_counter",
    "text_change": "create_continuous_effect",
    "text_change_chosen": "create_continuous_effect",
    "top_up_player_counter": "put_counter",
    "transform_named_tokens": "transform",
    "type_change": "create_continuous_effect",
    "unblockable": "create_continuous_effect",
    # Territorial Hellkite: a random-opponent pick that becomes a combat requirement (or, with no candidate, a
    # tap) — the requirement is the continuous effect, in goad's family.
    "force_attack_unattacked_opponent": "create_continuous_effect",
    "archnemesis_attach": "attach",
    "autumn_tail_attach": "attach",
    "maddening_hex_attach": "attach",
    "eriette_attachment_control": "gain_control",
    "arni_put_attacking": "move_object",
    "azula_exile": "exile",
    "draw_then_discard_drawn": "draw",
    "exchange_top_library_permissions": "exchange",
    "exile_opponent_top_cast_then_bottom": "exile",
    "exile_opponents_choose_lands": "exile",
    "fire_penguin_return": "move_object",
    "grant_bound_trigger_doubler": "create_continuous_effect",
    "grant_next_undaunted": "create_continuous_effect",
    "grant_owned_card_type": "create_continuous_effect",
    "grant_hexproof_ignored_until_eot": "create_continuous_effect",
    "grant_player_hexproof_until_eot": "create_continuous_effect",
    "grant_player_protection_from_everything": "create_continuous_effect",
    "lock_player_life_until_eot": "create_continuous_effect",
    "grant_spell_keyword": "create_continuous_effect",
    "homura_return_flipped": "move_object",
    "human_torch_create_trigger": "create_delayed_trigger",
    "maddening_hex_damage": "deal_damage",
    "opponent_free_cast_copy_or_draw": "cast",
    "owner_draw_then_shuffle": "draw",
    "phase_in_prohibition": "create_continuous_effect",
    "player_cant_attack_this_turn": "create_continuous_effect",
    # PAR-330 (Camouflage): the declare-blockers step is replaced by block piles for the rest of the turn.
    "block_by_piles_this_turn": "create_continuous_effect",
    # MEC-182 (RULE 509.1): "you choose how those creatures block" -- a turn-long who-declares modifier (Odric, Brutal Hordechief).
    "choose_blocks_this_turn": "create_continuous_effect",
    "put_latest_exiled_onto_battlefield": "move_object",
    "sasaya_mana": "add_mana",
    "share_creature_combat_abilities": "create_continuous_effect",
    "shuffle_exile_grant_copy": "copy_object",
    "skyway_robber_cast": "cast",
}

#: FUSION — type name -> (the instructions it welds, the operator that
#: retires it). **This is ENG-37's backlog.** Every entry here exists only
#: because `EffectSpec` has no node for the composition in the third field;
#: closing ENG-37 means deleting these registry rows, not reimplementing
#: them.
_FUSION_TYPES: dict[str, tuple[tuple[str, ...], str]] = {
}

#: CONTINUATION — every type that suspends on a player answer. **ENG-35's
#: backlog.** Value is the CR rule the choice comes from, so the sweep can
#: be checked against the rules rather than against a naming convention.
_CONTINUATION_TYPES: dict[str, str] = {
    # PAR-320: these frames resume existing sacrifice/payment/number/object choices;
    # they add no new rules instruction or independent choice protocol.
    "sacrifice_with_riders": "609.3",
    "choice_of_damnations": "107.1c",
    "infernal_denizen_offer": "608.2d",
    "suspended_sacrifice_offer": "118.3",

    # Counter-kind choices and untargeted allocations are made at resolution.
    "existing_counter_kinds": "608.2d",
    "move_group_counters": "608.2d",

    "alternative_payment": "118.3",  # choose and finish a payable cost before its payoff
    "amplify_entry": "702.38a",  # reveal choices before entry counters
    "devour_entry": "702.82a",  # sacrifice choices before entry counters
    "divided_damage_then_retaliate": "603.3d",  # announce targets and damage shares

    # Bounded flicker compositions suspend on existing entry/die/selection
    # continuations; physical reports are explicit player observations.
    "drive_to_work": "608.2d",
    "exile_attached_group": "614.12",
    "conditional_flicker": "608.2d",
    "return_captured_exile_visits": "614.12",
    "linked_exile_move": "614.12",
    "return_all_exiled_with": "614.12",
    "linked_pool_return_one": "607.2a",
    "return_exile_counter_pool": "614.12",
    "blink": "614.12",
    "exile_return_transformed": "614.12",
    "flicker_acrobatics": "706.1",
    "flicker_fortune_delayed": "608.2d",
    "flicker_repeated_rounds": "608.2d",
    "landfill": "608.2d",
    "mirror_flicker": "107.1",

    "measure_physical_property": "107.1",
    "miracle_cast": "702.94",
    "reveal_split_piles": "608.2d",
    "separate_piles": "700.3",
    "sacrifice_source_then": "616",
    "reveal_creatures_give_opponents": "608.2d",
    "exile_hand_may_play_owner_draws": "603.7",
    "choose_player_on_enter": "614.12",
    # Aminatou's Augury (the optional land) and Spirit-Sister's Call (the optional sacrifice) suspend on a resolution choice.
    "aminatous_augury": "608.2d",
    "sacrifice_shared_type_to_return": "608.2d",
    # Winter, Cynical Opportunist: judges the selected set, exiles it and asks which permanent card returns with a finality counter.
    "exile_selected_then_return_one": "608.2d",
    "sacrifice_to_return_targets": "608.2d",
    "destroy_and_half_copies": "616",
    "mill_recover_permanent_subtype_bonus": "601.2b",
    "mill_recover_permanent": "601.2b",
    "sacrifice_attached_draw_power": "601.2b",
    "repeat_food_exile_process": "118.3",
    "exile_graveyard_then_repeat_food": "118.3",
    "sacrifice_permanent_or_discard": "701.17",
    "all_players_decline_or": "118.3",
    "attach_chosen": "601.2b",
    "cascade": "702.85",
    "change_target": "115.4",
    "choose_basic_land_type_on_enter": "601.2b",
    "choose_card_name_on_enter": "601.2b",
    "choose_color_on_enter": "601.2b",
    "choose_creature_type_on_enter": "601.2b",
    "choose_card_type_on_enter": "601.2b",
    "choose_hand_card_to_library_bottom": "601.2b",
    "owner_puts_on_top_or_bottom": "401.4",
    "choose_enter_counter": "614.1",
    "choose_named_mode": "700.2",
    "choose_number_on_enter": "601.2b",
    "choose_objects": "601.2b",
    "choose_player_objects": "608.2e",
    "choose_effect_on_resolution": "608.2d",
    "choose_opponent_on_enter": "601.2b",
    "choose_permanent": "601.2b",
    "choose_source_coinflip": "705",
    "choose_targets": "601.2c",
    "choose_void_counter_card": "601.2b",
    "cast_graveyard_instant_sorcery_free_exile": "601.2b",
    "counter_unless_pay": "118.3",
    "cumulative_upkeep": "702.23",
    "currency_converter_cash_out": "601.2b",
    "currency_converter_resolve": "601.2b",
    "dance_with_calamity": "601.2b",
    "destroy_controller_may_search_basic_land": "601.2b",
    "destroy_unless_pay": "118.3",
    "discard_or_lose_life": "701.9",
    "disorienting_choice": "608.2e",
    "choose_number_then": "601.2b",
    "slaughter_the_strong": "608.2e",
    "exile_opponents_graveyards_impulsive_cast": "601.2b",
    "exile_own_graveyard_cards": "601.2b",
    "exile_top_from_each_player_cast_free": "601.2b",
    "draw_reveal_one_then": "121",
    "draw_reveal_cast_one_free": "601.2b",
    "each_player_pay_or": "118.3",
    "enter_as_copy": "614.1c",
    "exchange_control_then_energy_sacrifice": "118.3",
    "exile_controller_searches_basic_land": "701.23",
    "face_villainous_choice": "701.55",
    "gift_give": "702.174",
    "impulsive_look": "601.2b",
    "inspect_top_choose": "601.2b",
    "inspect_cards": "701.20",
    "play_hideaway_card": "608.2g",
    "intuition_search": "701.23",
    "land_or_free_cast": "601.2b",
    "look_top_keep_one_on_top": "601.2b",
    "look_top_pay_life_loop": "118.3",
    "look_top_select": "601.2b",
    "may_behold_untap_linked": "701.4",
    "may_discard_then_draw_mill": "601.2b",
    "may_exile_source_then": "118.3",
    "name_card_then": "701.20",
    "pay_cost_then": "118.3",
    "pay_cost_then_previous_mv": "118.3",
    "pay_energy_then": "122",
    "amount_payment": "608.2d",
    "pay_life_equal_to_opponents_combat_damaged_draw_that_many": "118.3",
    "peek_top_land_battlefield_tapped": "601.2b",
    "peek_top_land_or_hand": "601.2b",
    "remove_counter_or_sacrifice": "118.3",
    "remove_counters_from_among_then_draw_lose_life": "601.2b",
    "remove_lore_counter_from_chosen_sagas_then_add_counters": "601.2b",
    "repeat_process": "601.2b",
    "put_hand_card_on_bottom_then_draw": "601.2b",
    "_request_choose_creature_type_grant": "601.2b",
    "_request_choose_player": "601.2b",
    "request_prevent_damage_source": "615",
    # Avacyn, Guardian Angel's "sources of the color of your choice" — the
    # same RULE 615 prevention window as `request_prevent_damage_source`,
    # choosing a colour to filter by instead of one specific source.
    "request_prevent_damage_chosen_color": "615",
    "request_redirect_damage_source": "616",
    "return_creatures_total_mana_value": "601.2b",
    "return_milled_cards": "601.2b",
    "reveal_any_number_hand_cards": "601.2b",
    "reveal_hand_choose_discard": "701.9",
    "reveal_top_hand_lose_life_loop": "601.2b",
    "sacrifice_unless_pay": "701.17",
    "scroll_rack_exile": "601.2b",
    "scroll_rack_finish": "601.2b",
    "shuffle_target_graveyard_cards_into_library": "701.20",
    "shuffle_target_into_library_reveal_top": "601.2b",
    "slithermuse": "601.2b",
    "sylvan_library": "118.3",
    "taxed_draw": "118.3",
    "transmute_artifact": "118.3",
    "vote_object": "701.38",
    "word_of_command": "724",
}

#: STATIC — RULE 613 constraints. Registered because `StaticAbility` builds
#: through the same registry, but outside the instruction stream entirely
#: (`14_` §1.1): they are continuously re-derived by `continuous.recompute`,
#: never executed. Composition operators do not apply to them.
_STATIC_TYPES: frozenset[str] = frozenset({
    "loyalty_instant_timing", "activation_instant_timing", "sideboard_cast_permission", "opponent_draw_step",
    "grant_blitz", "blitz_cost_reduction", "blitz_graveyard_permission",
    "activation_prohibition", "anthem", "attack_tax", "block_tax", "cant_attack_defender", "cant_lose_game", "opponents_cant_win",
    "cant_be_countered", "cant_be_copied", "cast_limit", "cast_prohibition", "color_change", "name_change", "prevent_damage_from_chosen_name",
    "combat_restriction", "commander_damage_multiplier", "cost_reduction", "cost_restriction",
    "damage_cant_be_prevented", "disable_damage_prevention", "draw_limit",
    # ENG-37 re-derivation: not an `exile`+`create_continuous_effect` weld.
    # It resolves nothing — it is a RULE 613 static cost-reduction read off
    # the spell's own `static_effects` while still in hand ("this spell
    # costs {2} less for each blue card exiled to its additional cost",
    # March of Swirling Mist), the same shape as Delve/Affinity's
    # `self_cost_reduction_for`. `EffectRegistry.register` builds a
    # `StaticAbility` for it.
    "exile_discount_cost",
    "extra_land_drop", "extra_land_play", "extra_vote", "extra_villainous_choice", "flash_permission", "retain_mana", "unspent_mana_colorless",
    "counter_placement_prohibition", "sacrifice_prohibition", "land_play_prohibition",
    "enters_with_counters_count",
    "linked_exile_permission", "free_cast_permission", "goaded", "grant_any_color_for_activation",
    "grant_graveyard_to_library_replacement",
    "grant_protection_static", "grant_search_limited_to_top_n",
    "grant_search_prohibited", "granted_alt_cast_cost",
    "graveyard_cast_permission", "graveyard_library_cast_prohibition",
    "graveyard_library_entry_prohibition", "hand_size_modifier", "hand_size_set",
    "ignore_legend_rule", "no_max_hand_size", "no_max_hand_size_rest_of_game", "lose_own_replacement",
    "no_untap", "no_untap_optional", "untap_each_untap_step", "activate_as_though_haste", "player_cast_restriction", "pt_cda",
    "self_graveyard_or_exile_cast_permission", "set_max_life_total",
    "sorcery_speed_only", "top_library_permission", "trigger_prohibition", "proliferate_twice", "pip_life_option", "lands_enter_untapped",
    "untap_cap", "player_hexproof", "hexproof_ignored_permission", "spend_mana_as_any_color",
    "spend_mana_as_colorless_except",
    # Aminatou, Veil Piercer's granted Miracle / Fear of Sleep Paralysis's stun-counter lock.
    "grant_miracle", "stun_counters_cant_be_removed",
})

#: REPLACEMENT — RULE 614/616 event middleware. Also outside the instruction
#: stream (`14_` §1.1): a replacement rewrites an event before it happens
#: rather than sequencing instructions, which is why `14_` §8 leaves open
#: whether these get their own operators (`instead`, `rather than`) instead
#: of reusing the branch node.
_REPLACEMENT_TYPES: frozenset[str] = frozenset({
    "recover_instead_of_losing", "next_loss_replacement", "die_to_exile_this_turn", "damage_replacement_this_turn", "next_draw_replacement",
    "entry_effect",
    "double_tokens_this_turn", "plus_counters_this_turn", "dungeon_room_trigger_doubler", "enters_tapped_static", "creatures_enter_attacking", "extra_etb_counter",
    "global_wither", "graveyard_redirect", "graveyard_redirect_to_exile_this_turn",
    "mana_multiplier", "mana_type_override", "mirror_produced_mana",
    "multiply_damage_from_target", "prevent_all_life_gain", "prevent_life_gain",
    "search_redirect", "trigger_doubler", "uncast_creature_entry_exile",
    "void_counter_redirect",
})

#: SPECIAL — the honest residue: types that do not decompose into today's
#: ISA. Value names the card (or family) each was written for. This list
#: shrinking is a better health signal than coverage moving.
_SPECIAL_TYPES: dict[str, str] = {
    "counter_then_delayed_spent_mana": "Mana Sculpt: countered-spell payment snapshot and conditional delayed mana",
    "graveyard_cast_borrow_activated": "Havengul Lich: exact graveyard-visit permission and cast-time ability snapshots",
    "exile_self_and_grantor_until_attack": "Meandered Towershell's captured creature/Aura pair",
    "exile_pool_from_created": "Bridge: an impulsive draw's exiled pool becomes the PAR-167 casting-window pool (Ignite the Future)",
    "glimpse_arm_cleanup": "Glimpse the Impossible's RULE 603.7 next-end-step leftover cleanup",
    "exile_opponent_graveyards_copy_creature": "Espers to Magicite",
    "living_death": "Living Death's three simultaneous zone-change batches",
    "copy_exiled_creature_as_artifact": "Espers to Magicite's reflexive exile-batch copy",
    "snort": "Snort's APNAP-ordered simultaneous discards, draws and damage",
    # Bookkeeping, not a rules action, and no card: records that an ability's action was performed this turn so its
    # "Do this only once each turn." gate (`action_unused_this_turn`) can refuse a second one (PAR-135).
    "action_stamp": "\"Do this only once each turn\" (Ondu Spiritdancer family)",
    # Bookkeeping link with no rules action of its own: RULE 607.2a's exiled-with link handed to a created token
    # (Mechtitan Core). (ENG-75: the crewed event moved behind Kotori's catalogue module, `time_counters` and the
    # event/continuation tails became aliases, `trained_event` was retired.)
    "transfer_exiled_with_to_created": "Mechtitan Core",
    "crewed_event": "Kotori, Pilot Prodigy: vehicle becomes crewed (RULE 702.122e)",
    "random_graveyard_exile_copy_loop": "Sin, Spira's Punishment",
    "exile_self_collect_evidence_return": "Lamplight Phoenix",
    "exile_self_with_counters": "Suspended Sentence",
    "advanced_reconstruction_l1": "Advanced Reconstruction",
    "animists_awakening": "Animist's Awakening",
    "back_from_the_brink": "Back from the Brink",
    "base0_combat_damage_fractal": "Fractal (base 0/0 combat damage)",
    "brudiclad_become_copies": "Brudiclad, Telchor Engineer",
    "brudiclad_combat": "Brudiclad, Telchor Engineer",
    "budget_dig_onto_battlefield": "Budget-constrained dig",
    "celestial_reunion_search": "Celestial Reunion",
    "collect_evidence_x_then_board_damage": "Incinerator of the Guilty",
    "cultural_exchange": "Cultural Exchange",
    "cultural_exchange_round2": "Cultural Exchange",
    "descendants_fury_sacrifice": "Descendants' Fury",
    "damage_then_investigate_if_excess": "Torch the Witness",
    "destroy_exile_then_controller_reveal_creature": "Polymorph / Transmogrify",
    "each_player_counter_then_protection": "Noble Heritage's per-player optional sequence",
    "each_player_exile_from_graveyard_then_counters": "Graveyard-exile counter family",
    "exchange_control_then_copy_token": "Exchange-control token copy",
    "exile_cast_spell_into_imprint_pool": "Imprint-pool casting",
    "exile_graveyard_card_counter_if_permanent": "Permanent-sensitive graveyard exile",
    "double_cast_x": "X-doubling cast family",
    "expressive_iteration": "Expressive Iteration",
    "expressive_iteration_exile_step": "Expressive Iteration",
    "expressive_iteration_finish": "Expressive Iteration",
    "gift_of_immortality_dies": "Gift of Immortality",
    "hofri_ghostforge_dies": "Hofri Ghostforge",
    "intermediate_chirography_l3": "Intermediate Chirography",
    "juxtapose": "Juxtapose",
    "kindred_summons": "Kindred Summons",
    "legendary_spell_free_dig": "Legendary-spell dig family",
    "licid_become_aura": "Licid family",
    "licid_revert": "Licid family",
    "memory_vampire_combat": "Memory Vampire",
    "mirrorwing_copy": "Mirrorwing Dragon",
    "mutual_reveal_compare_mana_value": "mutual-reveal comparison family",
    "nils_end_step_counters": "Nils, Discipline Enforcer",
    "ojer_kaslem_land_pick": "Ojer Kaslem, Deepest Growth",
    "oversimplify": "Oversimplify",
    "owner_draw_others_lose_per_dying_counter": "Dying-counter multiplayer rider",
    "plargg_and_nassari": "Plargg and Nassari",
    "return_dies_as_new_permanent": "Harold and Bob, First Numens",
    "return_to_library_then_dig_shared_type": "Reality Scramble",
    "reveal_top_then_creature_and_or_land_battlefield": "Ojer Kaslem, Deepest Growth",
    "redoubled_stormsinger_copies": "Redoubled Stormsinger",
    "scramble_spell": "Scrambleverse family",
    "surge_to_victory": "Surge to Victory",
    "tragic_arrogance": "Tragic Arrogance",
    "triple_exchange": "three-way exchange family",
    "zimone_all_questioning_end_step": "Zimone, All-Questioning",
}


#: COMPOSITION — axis 3's own types (ENG-37), one per `OPERATORS` entry.
#: Registered in `game/effects/composition.py`; each retires the `_FUSION_
#: TYPES` rows naming its operator (`fusions_retired_by`).
_COMPOSITION_TYPES: dict[str, str] = {
    "seq": OP_SEQ,
    "if_else": OP_IF_ELSE,
    "optional": OP_OPTIONAL,
    "for_each": OP_FOR_EACH,
    "bind": OP_BIND,
}


def _build_effect_types() -> dict[str, TypeEntry]:
    """Assemble `EFFECT_TYPES` from the tables above.

    Raises on a type classified twice — the tables are meant to partition,
    and a duplicate would silently pick one label under the precedence rule
    instead of surfacing the disagreement.
    """
    out: dict[str, TypeEntry] = {}

    def _add(entry: TypeEntry) -> None:
        if entry.type_name in out:
            raise ValueError(
                f"effect type {entry.type_name!r} is classified twice: "
                f"{out[entry.type_name].classification.value} and "
                f"{entry.classification.value}"
            )
        out[entry.type_name] = entry

    for name, instruction in _INSTRUCTION_TYPES.items():
        _add(TypeEntry(name, Classification.INSTRUCTION, instruction=instruction))
    for name, instruction in _ALIAS_TYPES.items():
        _add(TypeEntry(name, Classification.ALIAS, instruction=instruction))
    for name, (parts, operator) in _FUSION_TYPES.items():
        _add(TypeEntry(name, Classification.FUSION, parts=parts, operator=operator))
    for name, rule in _CONTINUATION_TYPES.items():
        _add(TypeEntry(name, Classification.CONTINUATION, note=f"RULE {rule}"))
    for name in sorted(_STATIC_TYPES):
        _add(TypeEntry(name, Classification.STATIC))
    for name in sorted(_REPLACEMENT_TYPES):
        _add(TypeEntry(name, Classification.REPLACEMENT))
    for name, operator in _COMPOSITION_TYPES.items():
        _add(TypeEntry(name, Classification.COMPOSITION, operator=operator))
    for name, card in _SPECIAL_TYPES.items():
        _add(TypeEntry(name, Classification.SPECIAL, note=card))
    return out


#: Every registered effect type, classified. Keyed by the `EffectRegistry`
#: type string.
EFFECT_TYPES: dict[str, TypeEntry] = _build_effect_types()


#: `13_` §5.6(b)'s operation ranking, re-derived by `scripts/isa_report.py
#: --corpus` against the coverage ledger at PARSER_VERSION 298 (51,288 atoms
#: decomposed out of 25,896 unclaimed clauses; 81.9% invoke a known
#: operation; 83 distinct operations occur; **these 50 carry 99.5% of them**).
#:
#: Frozen here as data because it is **ENG-34's exit criterion** — "every
#: top-50 corpus operation has a named instruction with a frame" — and
#: `tests/test_isa_inventory.py` has to be able to check it without the
#: ledger, which is a developer artifact rather than a committed fixture.
#: Re-derive with the script (and update this list) after a coverage run.
#:
#: This is also `14_`'s **cheap-exit checkpoint**: the design says S0b is
#: where the whole atom/composition programme can still be abandoned cheaply
#: if operand frames turn out not to canonicalize. They do — all 50 map onto
#: a single framed instruction, and the head of the distribution
#: (`choose`, `gain_control`, `create_continuous_effect`, `put_counter`,
#: `cast`) is exactly the shape `14_` predicted.
TOP_CORPUS_OPERATIONS: tuple[str, ...] = (
    "choose",
    "gain_control",
    "create_continuous_effect",
    "put_counter",
    "cast",
    "deal_damage",
    "exile",
    "create",
    "sacrifice",
    "move_object",
    "end_the_turn",
    "draw",
    "reveal",
    "counter",
    "gain_life",
    "destroy",
    "activate",
    "discard",
    "shuffle",
    "lose_life",
    "search",
    "untap",
    "tap",
    "pay_cost",
    "play",
    "remove_counter",
    "mill",
    "prevent_damage",
    "copy_object",
    "roll_die",
    "phase_out",
    "attach",
    "add_mana",
    "scry",
    "regenerate",
    "double",
    "flip_coin",
    "win_game",
    "transform",
    "fight",
    "goad",
    "vote",
    "surveil",
    "move_counter",
    "investigate",
    "manifest",
    "proliferate",
    "amass",
    "take_extra_turn",
    "skip_step",
)

# --- queries ---------------------------------------------------------------

def classification_of(effect_type: str) -> Optional[Classification]:
    """The classification of one registered effect type, or None."""
    entry = EFFECT_TYPES.get(effect_type)
    return entry.classification if entry else None


def types_classified(classification: Classification) -> tuple[str, ...]:
    """Every effect type carrying ``classification``, sorted."""
    return tuple(sorted(
        name for name, e in EFFECT_TYPES.items()
        if e.classification is classification
    ))


def fusions_retired_by(operator: str) -> tuple[str, ...]:
    """The fusion types ``operator`` retires — ENG-37's per-operator exit.

    `14_` S0c: an operator with nothing here is not yet justified.
    """
    return tuple(sorted(
        name for name, e in EFFECT_TYPES.items()
        if e.classification is Classification.FUSION and e.operator == operator
    ))


def instruction_histogram() -> dict[str, int]:
    """How many registered types collapse onto each ISA instruction.

    The tall bars are where axis 2 is doing the work a declared frame
    should: every "gains <keyword> until end of turn" is one operation
    wearing a different operand.
    """
    counts: dict[str, int] = {}
    for entry in EFFECT_TYPES.values():
        for name in ((entry.instruction,) if entry.instruction else entry.parts):
            counts[name] = counts.get(name, 0) + 1
    return dict(sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])))
