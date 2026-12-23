"""Step 4: the coverage gate + the front-end entry point (docs/09).

Reference: docs/concepts/09_ORACLE_EFFECT_PARSER.md ("THE COVERAGE GATE: FAIL-CLOSED,
ALL-OR-NOTHING" and "THE FRONT-END PIPELINE"). This is where the pipeline
comes together: `parse_oracle(card)` runs normalise → segment → match over a
card's oracle text and returns the parsed `AbilitySpec`s **plus a coverage
verdict**.

The gate is all-or-nothing: a card is `MODELED` only if *every* ability line
is claimed — a keyword line (accounted for by the keyword catalogue, anchored
on Scryfall's array), a triggered ability, or a resolve-time effect. Any
unclaimed line makes the whole card `UNMODELED`, and its unclaimed lines are
surfaced (the seed of docs/09's processing list). A half-modeled card that
silently resolves *some* of its text is worse than one honestly not modeled,
so the binder only trusts effect specs from a `MODELED` card.

Pure — **no `game/` imports** (front-end security boundary).
"""

from __future__ import annotations

import json

import copy
import hashlib
import re
from .catalogue.clause_reading import ClauseReading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from .catalogue.counters import entry_counters_condition
from .catalogue.subgrammars import COUNTERS_REMOVED_BOUND_SELECTOR
from .catalogue.dig import THAT_MANY_FIELD, reads_dig_x
from .catalogue.cost_text import scan_cost_text
from .catalogue.effect_rows.costs_mana_limits import MAY_COST_THEN_CLAUSE
from .catalogue.keywords import parse_keywords
from .catalogue.kicker_mana import kicker_x_mana_restriction_condition
from .catalogue.lands import tap_clause_condition, tapped_entry_choice_tail, tapped_entry_untap_tail
from .catalogue.levels import (
    CLASS_BECOMES_LEVEL_RE,
    LEVEL_UP_LINE_RE,
    PT_LINE_RE,
    split_class_blocks,
    split_leveler_blocks,
)
from .catalogue.modal import (
    CONDITIONAL_MODAL_HEADER_RE, MODAL_HEADER_RE, OPTIONAL_TRIGGER_MODAL_HEADER_RE, conditional_modal_override,
    collect_mode_bodies, split_modal_block, split_named_choice_block, split_spree_block, split_tiered_block,
)
from .catalogue.opening_hand import (
    opening_hand_battlefield_conditional_permission_line,
    opening_hand_battlefield_permission_line,
    opening_hand_graveyard_permission_line,
    opening_hand_reveal_permission_line,
)
from .catalogue import cleave as cleave_text
from .catalogue.overload import variant as overload_variant
from .catalogue.station import split_station_blocks, station_creature_threshold
from .catalogue.clause_primitives import ACTION_ONCE_PER_TURN_MARKER
from .catalogue.effect_rows.shared import DEFENDING_PLAYER_COMBAT_EVENTS, EVENT_PLAYER_EVENTS_KEY
from .catalogue.static_handlers import commander_eligibility_line, deck_any_number_line
from .normalize import normalize
from .residue import UnclaimedSpan, minimal_unclaimed_span
from .target_frames import frame_node
from .vocabulary import ATTACH_KINDS
from .segmenter.overrides_and_amounts import CAST_PAYMENT_SELECTORS
from .segmenter import (
    FLASHBACK_DISCOUNT_LINE_RE,
    Segment,
    peel_optional,
    TRIGGER_RE,
    parse_effect_body,
    segment_line,
)
from .spec import AbilitySpec, EffectSpec, ParserProvenance, contains_marker, fold_action_limit
from .catalogue.fight_sequences import reordered_fight_text
from ...models.cards.support_policy import unsupported_reason

MODELED = "MODELED"
UNMODELED = "UNMODELED"
#: Permanent product exclusions (including stickers, RULE 123) — see
#: `docs/implementation-state/DEFERRED.md` — not a "not yet" gap like an ordinary
#: UNMODELED card. Sticker Sheets and cards mentioning them are `NEVER_SUPPORTED`
#: instead of `UNMODELED` so its unclaimed clauses never surface in the
#: processing-list backlog ranking (they'd otherwise sit there forever,
#: since no handler will ever claim them).
NEVER_SUPPORTED = "NEVER_SUPPORTED"

#: RULE 702.6/702.67/702.151: the attach keywords whose printed cost must be captured for the ability to bind.
_ATTACH_KEYWORDS = ATTACH_KINDS

#: Bumped when the catalogue/pipeline changes shape; stamped on every spec's provenance so a cached parse
#: can be invalidated (docs/09 "Versioning"). Per-version changelog: `PARSER_VERSION_HISTORY.md` (this directory).
PARSER_VERSION = "1222"


def parser_source_hash() -> str:
    """SHA-1 over every front-end `.py` file's path + bytes, sorted for
    determinism.

    Exists so a stale-coverage measurement (`PARSER_LONG_TAIL.md`'s own
    documented failure mode: "measuring twice within one batch... silently
    reuses the first run's rows" when `PARSER_VERSION` isn't bumped) is
    structurally detectable rather than a discipline someone has to
    remember. `test_parser_version_lock.py` pins this hash, for the current
    `PARSER_VERSION`, in the checked-in `PARSER_VERSION.lock` file — any
    front-end edit that changes this hash without a matching lock-file
    update (via `scripts/update_parser_version_lock.py`) fails that test.
    Deliberately *not* used as `PARSER_VERSION` itself: coverage-ledger rows
    are keyed on `PARSER_VERSION` (`services/coverage_db.py`), and a version
    that changes on every edit — including comment-only ones — would
    invalidate all ~34k rows for edits that never touch parse behavior.
    """
    root = Path(__file__).resolve().parent
    files = sorted(p for p in root.rglob("*.py") if "__pycache__" not in p.parts)
    digest = hashlib.sha1()
    for path in files:
        digest.update(path.relative_to(root).as_posix().encode("utf-8"))
        # Git's Windows checkout can use CRLF; identical source must keep the same fingerprint.
        digest.update(path.read_bytes().replace(b"\r\n", b"\n"))
    # This shared model policy also determines the parser verdict.
    policy_path = root.parents[1] / "models" / "cards" / "support_policy.py"
    digest.update(b"models/cards/support_policy.py")
    digest.update(policy_path.read_bytes().replace(b"\r\n", b"\n"))
    return digest.hexdigest()


@dataclass
class ParseResult:
    """The front-end's output for one card: specs + a fail-closed coverage verdict."""

    specs: list[AbilitySpec] = field(default_factory=list)
    unsupported_reason: Optional[str] = None
    coverage: str = MODELED
    #: Unclaimed ability lines (template seeds for the processing list, docs/09).
    unclaimed: list[str] = field(default_factory=list)

    @property
    def modeled(self) -> bool:
        return self.coverage == MODELED

    @property
    def never_supported(self) -> bool:
        """A permanent product exclusion, distinct from incomplete grammar."""
        return self.coverage == NEVER_SUPPORTED

    #: The effect-bearing specs (triggered / spell_effect / activated /
    #: static / replacement / enter_replacement) parsed from text — as
    #: opposed to the keyword specs, which are safe individually. The binder
    #: only trusts these when the whole card is `MODELED`. ``enter_
    #: replacement`` (RULE 601.2b/614.1c/614.12 "as ~ enters" — Card-pool
    #: Batch 7's "choose a creature type/color", `static_handlers.
    #: enter_choice_specs`) was added alongside the other five here so
    #: `card_registry.specs_for` actually binds it for an unregistered
    #: MODELED card, not just keeps it visible on `specs`.
    @property
    def effect_specs(self) -> list[AbilitySpec]:
        return [
            s for s in self.specs
            if s.ability_kind in (
                "triggered", "spell_effect", "activated", "static", "replacement",
                "enter_replacement",
            )
        ]


def _mentions_stickers(raw: str) -> bool:
    """RULE 123 Stickers — declared a permanent non-goal (see
    `docs/implementation-state/DEFERRED.md`), not merely deprioritized. A simple
    substring check is deliberate: real sticker cards say "sticker sheet"/
    "sticker" in their own oracle text (there is no other card-text idiom
    that uses the word), so this never needs the segmenter/normalize
    machinery to decide — it's an early exit, not a parsed clause.
    """
    return "sticker" in raw.lower()


#: RULE 207.2c: an *ability word* ("For Mirrodin!") has no rules meaning of
#: its own — the reminder text immediately following it *is* the actual
#: ability, unlike a keyword's reminder text (which merely restates a
#: standing rule the engine already knows). `normalize` unconditionally
#: strips every parenthetical as reminder text (`_REMINDER`), which would
#: silently discard this ability word's entire rules text before the
#: segmenter ever sees it — the same "read it before normalize strips
#: parentheticals" problem `game/dungeons.py`'s room-arrow parsing solves by
#: staying outside this pipeline entirely. "For Mirrodin!" instead only
#: needs its *one* fixed reminder-text body promoted to real, ordinary
#: oracle text (9 SOLO cache cards, MEC-28 — all print the identical
#: wording, RULE 207.2's ability-word reminder text is never
#: card-specific), so it's cheaper to rewrite the raw line in place than to
#: build a second raw-text-reading subsystem for one template: "when this
#: Equipment enters, create a 2/2 red Rebel creature token, then attach
#: this to it." then flows through `normalize`/`segment_line` exactly like
#: any other printed ETB trigger (`effect_rows.tokens_animate_misc._CREATE_TOKEN_AND_ATTACH_RE`
#: already covers the create-and-attach body once it's real text again).
_FOR_MIRRODIN_RE = re.compile(
    r"For Mirrodin! \((?P<reminder>[^()]*)\)", re.IGNORECASE,
)


def _expand_ability_word_reminders(raw: str) -> str:
    """Promote known ability-word reminder text to real oracle text, before
    `normalize` strips every parenthetical (see `_FOR_MIRRODIN_RE`)."""
    return _FOR_MIRRODIN_RE.sub(lambda m: m.group("reminder"), raw)


#: An ability-word paragraph that continues a spell's previous instruction
#: (see `parse_oracle`): only after a sentence end, only a leading "If".
_SPELL_RIDER_PARAGRAPH_RE = re.compile(
    r"(?<=\.)\n(?:Infusion|Addendum|Delirium|Fateful hour|Spell mastery) — (?P<rider>If )", re.I,
)


def _is_spell(card: Any) -> bool:
    return bool(getattr(card, "is_instant", False) or getattr(card, "is_sorcery", False))


#: `_split_triggered_modal_block`'s ``exhausted`` slot value for "choose one that hasn't been chosen" with no turn bound
#: (RULE 700.2); ``True`` stays the per-turn form. A string so it can never be mistaken for the boolean.
TRIGGER_MODE_EXHAUST_PERMANENT = "permanent"


#: RULE 702.55 Haunt's combined enters / linked-creature-dies wrapper in front of a modal header.
_HAUNT_MODAL_WRAPPER_RE = re.compile(r"^when ~ enters or the creature it haunts dies,\s*(?P<body>choose .+)$")
#: Marker key on the linked-death half's trigger dict; `_process_triggered_modal_block` turns it into the
#: `haunt_linked_death` marker effect `RulesEngine._collect_haunt_triggers` looks for.
HAUNT_LINK_TRIGGER_KEY = "haunt_linked"

#: An intervening-if clause in front of a trigger's modal header (RULE 603.4); the condition itself is parsed by the
#: trigger wrapper's own grammar, so this only separates it from the "choose ..." header.
_INTERVENING_IF_MODAL_RE = re.compile(r"^if .+?,\s*(?P<header>choose .+)$")


def _split_triggered_modal_block(
    lines: list[str], start: int, provenance: ParserProvenance
) -> Optional[tuple[list[dict[str, Any]], bool, bool, bool, bool, Optional[dict[str, Any]], int, list[str], int]]:
    """A permanent's modal *triggered* ability: "When ~ enters, choose 1 —"
    on one line, then two or more "• " mode lines (RULE 700.2 wrapped in a
    RULE 603.1 trigger) — the trigger-wrapped sibling of `split_modal_block`
    (a modal *spell*'s bare header). A recognised trigger wrapper and a modal
    header are both required; unlike a plain triggered ability's body, the
    modal header's "effect" is the whole bullet block, not `trig.group("body")`
    itself.

    The trigger wrapper is recognised by segmenting ``"<wrapper>, draw a
    card."`` as an ordinary triggered line and lifting its whole ``trigger``
    dict — the *same* grammar `segment_line` uses, not the narrow generic
    `_trigger_event`/`_trigger_condition` pair — so every cast-spell / damage
    / nth-event / phase-step / combined-event trigger a plain triggered
    ability would claim also drives a modal block (Elder Gargaroth, Ojutai
    Exemplars, Etherwrought Page, Cosmogrand Zenith, …).

    Returns ``(triggers, or_both, or_more, repeatable, exhausted, optional, override, choose, mode_bodies, next_index)``,
    or ``None`` if ``lines[start]`` isn't this shape at all, its wrapper
    isn't a recognised trigger, or ``choose`` exceeds the number of mode
    lines actually printed — fail-closed, the caller falls back to ordinary
    per-line segmentation.
    """
    line = lines[start].strip()
    # RULE 702.55: Haunt's "When ~ enters or the creature it haunts dies" is two triggers on one line; the wrapper
    # grammar below knows only the battlefield half, so the line is probed as "when ~ enters" and the linked-death
    # half is added as a second `DIES` trigger tagged with `HAUNT_LINK_TRIGGER_KEY` (stripped again when bound).
    haunt_wrapper = _HAUNT_MODAL_WRAPPER_RE.match(line)
    if haunt_wrapper is not None:
        line = "when ~ enters, " + haunt_wrapper.group("body")
    trig = TRIGGER_RE.match(line)
    if trig is None:
        return None
    modal_body = trig.group("body").strip()
    probe_end = trig.start("body")
    # RULE 603.4: an intervening "if <condition>," between the trigger event and the modal header ("at the beginning
    # of your end step, if a creature died this turn, choose one —"). The condition stays part of the trigger wrapper
    # the probe segments, so it lands on the trigger dict exactly as for any ordinary "..., if X, draw a card." line.
    intervening = _INTERVENING_IF_MODAL_RE.match(modal_body)
    if intervening is not None:
        modal_body = intervening.group("header").strip()
        probe_end += intervening.start("header")
    header = MODAL_HEADER_RE.match(modal_body)
    conditional = CONDITIONAL_MODAL_HEADER_RE.match(modal_body)
    # RULE 700.2: "choose up to one" -- the zero-or-one choice, carried as ``modes["optional"]``.
    optional = OPTIONAL_TRIGGER_MODAL_HEADER_RE.match(modal_body) is not None
    if header is None and conditional is None and not optional:
        return None
    override = (
        conditional_modal_override(conditional.group("condition"), conditional.group("choice"), triggered=True)
        if conditional is not None else None
    )
    if conditional is not None and override is None:
        return None
    probe = segment_line(
        line[:probe_end] + "draw a card.",
        allow_spell_effect=False,
        provenance=provenance,
    )
    if not probe.claimed or probe.spec is None or probe.spec.ability_kind != "triggered":
        return None
    triggers = [spec.trigger for spec in [probe.spec, *probe.extra_specs]]
    if haunt_wrapper is not None:
        triggers.append({"event": "DIES", HAUNT_LINK_TRIGGER_KEY: True})
    if any(not trigger or trigger.get("event") is None for trigger in triggers):
        return None
    # Exhausted mode history belongs to the printed ability, while separate
    # event bindings currently have independent mode histories.
    if len(triggers) > 1 and header and (header.group("exhausted") or header.group("exhausted_for_good")):
        return None
    collected = collect_mode_bodies(lines, start + 1)
    if collected is None:
        return None
    mode_bodies, next_i = collected
    choose = int((header or conditional).group("n")) if not optional else 1
    if choose < 1 or choose > len(mode_bodies):
        return None
    return (
        triggers,
        bool(header and header.group("or_both")),
        bool(header and header.group("or_more")),
        "same mode more than once" in modal_body.lower(),
        (
            TRIGGER_MODE_EXHAUST_PERMANENT if header and header.group("exhausted_for_good")
            else bool(header and header.group("exhausted"))
        ),
        optional,
        override,
        choose,
        mode_bodies,
        next_i,
    )


#: An activated ability whose whole effect is a bare modal header: "<cost>: choose 1 —" (RULE 700.2 behind a
#: RULE 602.1 cost). Only the plain single-pick header: the binder/engine activated-mode path has no "or both" /
#: "N or more" / repeat branch (`bind_ability`'s activated branch raises on those), so those stay unclaimed.
#: PAR-255 adds the RULE 700.2 "that hasn't been chosen [this turn]" exhaust suffix (Kargan Intimidator /
#: Survivor's Med Kit / Three Bowls of Porridge): with "this turn" the chosen set resets every turn, without it
#: it lasts as long as the permanent stays on the battlefield (RULE 400.7).
_ACTIVATED_MODAL_HEADER_RE = re.compile(
    r"^(?P<cost>[^:•—]+?):\s*(?P<header>choose 1(?P<exhaust> that hasn't been chosen(?P<turn> this turn)?)?\s*—)\s*$"
)
#: `AbilitySpec.modes["exhaust"]` values of an activated modal ability.
ACTIVATED_MODE_EXHAUST_TURN = "turn"
ACTIVATED_MODE_EXHAUST_PERMANENCE = "permanence"


def _split_activated_modal_block(
    lines: list[str], start: int, provenance: ParserProvenance
) -> Optional[tuple[dict[str, Any], Optional[str], list[str], int]]:
    """A permanent's modal *activated* ability: ``"{1}, sacrifice ~: choose 1 —"`` then two or more "• " mode lines.

    The cost is recognised by segmenting ``"<cost>: draw a card."`` as an ordinary activated line and lifting its
    ``cost`` dict -- the same grammar every activated ability uses -- so any cost shape that grammar claims
    also fronts a modal block. A probe that yields anything beyond the lone draw (a restriction marker, a loyalty
    ability, a non-activated kind) is rejected: this block carries no timing restriction of its own and must not
    silently drop one. Returns ``(cost, mode_bodies, next_index)`` or ``None`` (fail-closed).
    """
    match = _ACTIVATED_MODAL_HEADER_RE.match(lines[start].strip())
    if match is None:
        return None
    probe = segment_line(
        f"{match.group('cost')}: draw a card.", allow_spell_effect=False, provenance=provenance
    )
    spec = probe.spec
    if (
        not probe.claimed or spec is None or probe.extra_specs or spec.ability_kind != "activated"
        or not spec.cost or [e.type for e in spec.effects] != ["draw"]
    ):
        return None
    collected = collect_mode_bodies(lines, start + 1)
    if collected is None:
        return None
    mode_bodies, next_i = collected
    exhaust = None
    if match.group("exhaust"):
        exhaust = ACTIVATED_MODE_EXHAUST_TURN if match.group("turn") else ACTIVATED_MODE_EXHAUST_PERMANENCE
    return spec.cost, exhaust, mode_bodies, next_i


#: RULE 603.12: "you may <cost>. When you do, choose N —". A mana/life payment is carried as the bare cost text; a
#: sacrifice or discard cost keeps its verb (Caesar's "sacrifice another creature") and must be one of the shapes
#: `MAY_COST_THEN_CLAUSE` already lets `pay_cost_then` charge (checked in `_split_reflexive_modal_block`).
_REFLEXIVE_SACRIFICE_IT = "sacrifice it"
_REFLEXIVE_MODAL_RE = re.compile(
    r"^you may (?:pay (?P<paid>[^.]+)|(?P<verbed>(?:sacrifice|discard) [^.]+))\.\s*when you do,?\s*(?P<header>choose .+)$"
)


#: RULE 706.1 roll instruction inside a header line — the line a RULE 706.3a results table hangs off. The header
#: is any ordinary ability line (a trigger, a ``<cost>:`` activation, a spell, a pre-effect "choose target creature,
#: then roll a d20", an "…and add the number of cards in your hand" modifier) whose last instruction is the roll;
#: `_process_dice_table_block` parses it through `segment_line` like any other line and attaches the table.
_DICE_HEADER_ROLL_RE = re.compile(
    r"\broll (?:a|two|three|\d+) (?:d\d+|\d+-sided (?:die|dice))\b", re.IGNORECASE,
)
#: One striation of a RULE 706.3a results table: "1—9 | <effect>",
#: "20 | <effect>", "10+ | <effect>" (`N+` is the single-endpoint form).
#: The `|` separator and em/en-dash range are exactly what `normalize`
#: leaves (see `Contact Other Plane` / `Delina, Wild Mage`).
_DICE_TABLE_ROW_RE = re.compile(
    r"^(?P<lo>\d+)(?:\s*[—–-]\s*(?P<hi>\d+)|(?P<plus>\+)|\s+or\s+(?P<minus>less))?\s*\|\s*(?P<body>.+?)\.?$",
    re.IGNORECASE,
)
#: The "indicated effect" table style — "Roll a six-sided die. This ability has the indicated effect." followed by
#: "1 — <effect>" lines (Jack-in-the-Mox, Strategy, Schmategy, Urza's Science Fair Project): one face per row.
_DICE_INDICATED_TAIL_RE = re.compile(
    r"\s*(?:this ability has|~ has|~ gets) the indicated (?:effect|result)\.?$", re.IGNORECASE,
)
_DICE_INDICATED_ROW_RE = re.compile(r"^(?P<lo>\d+)\s*[—–-]\s*(?P<body>.+?)\.?$")
#: "Create a 1/1 red Goblin creature token." then, in a later row, "Create 2 of those tokens." (Swarming Goblins): the
#: later row names the earlier row's token, so it is that row's text with the count changed.
_DICE_ONE_TOKEN_ROW_RE = re.compile(r"^create an? (?P<token>.+?) tokens?$", re.IGNORECASE)
_DICE_OF_THOSE_TOKENS_RE = re.compile(r"^create (?P<n>\d+) of those tokens$", re.IGNORECASE)
_DICE_COPY_TOKEN_ROW_RE = re.compile(r"^create an? (?:tapped and attacking )?token that'?s a copy of ", re.IGNORECASE)
#: "…you may roll again" closing a results-table row (Delina, Wild Mage): the roll repeats, table and all.
_DICE_ROLL_AGAIN_TAIL_RE = re.compile(r"\.?\s*you may roll again\.?$", re.IGNORECASE)


def _expand_of_those_tokens(
    rows: list[tuple[Optional[int], Optional[int], str]],
) -> list[tuple[Optional[int], Optional[int], str]]:
    """``rows`` with each "create N of those tokens" spelled out as the token an earlier row of the table created."""
    token: Optional[str] = None
    copy_body: Optional[str] = None
    out: list[tuple[Optional[int], Optional[int], str]] = []
    for lo, hi, body in rows:
        plural = _DICE_OF_THOSE_TOKENS_RE.match(body.strip())
        if plural is not None and copy_body is not None and plural.group("n") == "1":
            # PAR-153 (Delina): "create one of those tokens" after a "create a … token that's a copy of …" row is
            # that same row again (the tokens are its copy, with its exceptions).
            body = copy_body
        elif plural is not None and token is not None:
            body = f"create {plural.group('n')} {token} tokens"
        else:
            single = _DICE_ONE_TOKEN_ROW_RE.match(body.strip())
            if single is not None and "token" not in single.group("token"):
                token = single.group("token")
            if _DICE_COPY_TOKEN_ROW_RE.match(body.strip()):
                copy_body = body.strip()
        out.append((lo, hi, body))
    return out


#: ``target_kind`` values that name a referent an earlier instruction established rather than asking for a RULE 115
#: target (a created token, the previous clause's pick, the trigger's firing object).
_REFERENT_TARGET_KINDS: frozenset[str] = frozenset({
    "created", "previous_target", "trigger_subject", "attached_permanent", "trigger_subject_controller",
})


def _announces_target(spec: EffectSpec) -> bool:
    """Whether ``spec`` asks for a RULE 115 target (which a results-table row cannot announce: the roll comes later)."""
    kind = spec.params.get("target_kind")
    if kind is not None and kind not in _REFERENT_TARGET_KINDS:
        return True
    return any(spec.params.get(key) is not None for key in ("kinds", "target_kinds"))


def _split_dice_table_block(
    lines: list[str], start: int,
) -> Optional[tuple[str, list[tuple[Optional[int], Optional[int], str]], int]]:
    """A RULE 706 roll instruction followed by one or more results-table rows (RULE 706.3a/706.3b — the roll,
    its modifiers and its table are one ability).

    Returns ``(header, rows, next_index)`` where ``rows`` is a list of ``(lo, hi_or_None, body_text)`` — ``lo`` is
    ``None`` for "N or less" (open below) and ``hi`` ``None`` is the ``N+`` open-ended endpoint — or ``None`` if
    ``lines[start]`` isn't this shape or a row is malformed (fail-closed). The "you may roll again" tail of a row is
    recognised by `_process_dice_table_block` (PAR-153, Delina).
    """
    header = lines[start].strip()
    if _DICE_HEADER_ROLL_RE.search(header) is None:
        return None
    indicated = _DICE_INDICATED_TAIL_RE.search(header)
    if indicated is not None:
        header = header[: indicated.start()].strip()
    rows: list[tuple[Optional[int], Optional[int], str]] = []
    j = start + 1
    while j < len(lines):
        text = lines[j].strip()
        if indicated is not None:
            row = _DICE_INDICATED_ROW_RE.match(text)
            if row is None:
                break
            face = int(row.group("lo"))
            rows.append((face, face, row.group("body").strip()))
        else:
            row = _DICE_TABLE_ROW_RE.match(text)
            if row is None:
                break
            if row.group("minus"):
                rows.append((None, int(row.group("lo")), row.group("body").strip()))
            else:
                lo = int(row.group("lo"))
                hi = None if row.group("plus") else int(row.group("hi") or lo)
                rows.append((lo, hi, row.group("body").strip()))
        j += 1
    if not rows:
        return None
    return (header, rows, j)


def _split_reflexive_modal_block(
    lines: list[str], start: int,
) -> Optional[tuple[Optional[dict[str, Any]], str, bool, bool, bool, int, list[str], int]]:
    """Recognise ``You may pay <cost>. When you do, choose N —`` plus bullets.

    This is intentionally a gate-level block wrapper: its payoff is a fresh
    RULE 603.11 triggered ability, so treating it as the ordinary synchronous
    ``pay_cost_then`` clause would choose targets/modes at the wrong time.
    """
    line = lines[start].strip()
    trigger: Optional[dict[str, Any]] = None
    match = _REFLEXIVE_MODAL_RE.match(line)
    if match is None:
        wrapper = TRIGGER_RE.match(line)
        if wrapper is None:
            return None
        match = _REFLEXIVE_MODAL_RE.match(wrapper.group("body").strip())
        if match is None:
            return None
        probe = segment_line(
            line[: wrapper.start("body")] + "draw a card.",
            allow_spell_effect=False,
            provenance=ParserProvenance(version=PARSER_VERSION, source="reflexive-modal", confidence=1.0),
        )
        if not probe.claimed or probe.spec is None or probe.spec.ability_kind != "triggered":
            return None
        trigger = probe.spec.trigger
    header = MODAL_HEADER_RE.match(match.group("header").strip())
    if header is None:
        return None
    cost = (match.group("paid") or match.group("verbed")).strip()
    if match.group("verbed") and re.fullmatch(MAY_COST_THEN_CLAUSE, cost) is None:
        # RULE 701.21 + 603.12: "you may sacrifice it" names the trigger's own subject (Gorbag), not a paid cost.
        if cost != _REFLEXIVE_SACRIFICE_IT or trigger is None:
            return None
    collected = collect_mode_bodies(lines, start + 1)
    if collected is None:
        return None
    bodies, next_i = collected
    choose = int(header.group("n"))
    if choose < 1 or choose > len(bodies):
        return None
    return (
        trigger, cost, bool(header.group("or_both")),
        bool(header.group("or_more")), "same mode more than once" in match.group("header").lower(),
        choose, bodies, next_i,
    )


def _parse_mode_body(body: str, reading: Optional[ClauseReading] = None) -> Optional[list[EffectSpec]]:
    """One modal "• " line's effect body → its `EffectSpec`s, or ``None``.

    Tries the bullet as-is first; some cards print an optional mode *name*
    ahead of the effect ("Fight the Current — Return target nonland
    permanent to its owner's hand.", RULE 700.2's "mode text" convention) —
    if the whole bullet doesn't parse and it contains a dash, retry with
    just the text after it.
    """
    kwargs = {} if reading is None else {"reading": reading}
    effects = parse_effect_body(body, **kwargs)
    if effects is not None:
        return effects
    if " — " in body:
        _, _, rest = body.partition(" — ")
        effects = parse_effect_body(rest.strip(), **kwargs)
        if effects is not None:
            return effects
    return None


def _parse_mode_options(
    mode_bodies: list[str], reading: Optional[ClauseReading] = None,
) -> Optional[tuple[list[list[EffectSpec]], list[str]]]:
    """Each "• " mode body → its `EffectSpec`s, or ``None`` if any one fails
    (fail-closed — a modal block is never half-claimed). Shared by a modal
    spell's and a modal triggered ability's block processing."""
    options: list[list[EffectSpec]] = []
    descriptions: list[str] = []
    for body in mode_bodies:
        effects = _parse_mode_body(body, reading)
        if effects is None:
            return None
        options.append(effects)
        descriptions.append(body)
    return options, descriptions


#: Parse-on-load memoization (docs/09 "parse-on-load / bind-per-game
#: linking"): `parse_oracle` is a pure function of a handful of a card's
#: fields (see `_parse_cache_key`), but re-runs the full normalise →
#: segment → match pipeline from scratch on every call — and it's called
#: once per `GameObject` built (`card_registry.specs_for`), so the same
#: popular card (Sol Ring, Swords to Plowshares, …) gets re-parsed on every
#: copy, every game. Cache the `ParseResult` per distinct input; unbounded
#: is fine here — the key space is the real card pool (tens of thousands),
#: each entry a handful of small dataclasses, and a process's `CardDatabase`
#: already holds every card it has ever loaded in memory anyway (docs/09
#: versioning: bump `PARSER_VERSION` and clear this alongside a pipeline
#: change if a stale entry from a previous version ever mattered — today
#: nothing persists this cache across a process restart, so it never does).
_PARSE_CACHE: dict[tuple[Any, ...], ParseResult] = {}


def _parse_cache_key(card: Any) -> tuple[Any, ...]:
    """Every field `_parse_oracle_uncached`/`parse_keywords` actually reads.

    Content-keyed rather than identity- or name-keyed on purpose: a fixture
    `Card` built fresh per test (or a real card whose row gets refetched
    with updated text) must not collide with a stale cache entry that
    merely shares a name.
    """
    return (
        getattr(card, "_unsupported_reason", None),
        getattr(card, "digital", None),
        tuple(sorted(getattr(card, "games", None) or ())),
        tuple(sorted((getattr(card, "legalities", None) or {}).items())),
        getattr(card, "back_oracle_text", "") or "",
        getattr(card, "back_type_line", "") or "",
        getattr(card, "type_line", "") or "",
        getattr(card, "name", "") or "",
        getattr(card, "oracle_text", "") or "",
        getattr(card, "mana_cost_string", "") or "",
        tuple(getattr(card, "keywords", None) or ()),
        bool(getattr(card, "is_instant", False)),
        bool(getattr(card, "is_sorcery", False)),
        bool(getattr(card, "is_saga", False)),
        bool(getattr(card, "is_leveler", False)),
        bool(getattr(card, "is_class", False)),
        bool(getattr(card, "is_station", False)),
        # Station's `type_change` P/T (vehicle_*) and the Room split-layout test read these;
        # the back_* fields feed `back_face()`/`flip_face()`, which the Room/flip halves parse.
        getattr(card, "layout", "") or "",
        getattr(card, "vehicle_power", None),
        getattr(card, "vehicle_toughness", None),
        getattr(card, "back_name", "") or "",
        getattr(card, "back_mana_cost_string", "") or "",
        tuple(getattr(card, "back_keywords", None) or ()),
        getattr(card, "back_power", None),
        getattr(card, "back_toughness", None),
    )


#: Effect types whose static form reads ``active_if`` (`registry._SELECTOR_KEYS` -> the layer
#: engine or a permission module's own gate); a named-choice option built from anything else would
#: apply unconditionally, so the gate fails closed on it instead.
_NAMED_MODE_STATIC_EFFECTS = frozenset({
    "anthem", "grant_keyword", "trigger_doubler", "graveyard_cast_permission",
    "self_graveyard_or_exile_cast_permission", "top_library_permission", "cost_reduction",
})


def _named_mode_gated(spec: AbilitySpec, label: str) -> Optional[AbilitySpec]:
    """``spec`` live only while ``GameObject.chosen_mode`` is ``label`` (None = cannot be gated)."""
    condition = {"kind": "chosen_mode", "mode": label.strip().lower()}
    if spec.ability_kind == "triggered":
        spec.trigger = {**(spec.trigger or {}), "named_mode": condition["mode"]}
        return spec
    if spec.ability_kind == "static" and spec.effects:
        for effect in spec.effects:
            if effect.type not in _NAMED_MODE_STATIC_EFFECTS:
                return None
            existing = effect.params.get("active_if")
            effect.params["active_if"] = (
                {"kind": "all", "conditions": [existing, condition]} if existing else condition
            )
        return spec
    return None


def _effect_nodes(value):
    """Walk serialized and bound spec shapes without losing mutable params."""
    if isinstance(value, AbilitySpec):
        yield from _effect_nodes(value.effects)
        yield from _effect_nodes(value.modes)
    elif isinstance(value, EffectSpec):
        yield value.type, value.params
        yield from _effect_nodes(value.params)
    elif isinstance(value, dict):
        if isinstance(value.get("type"), str) and isinstance(value.get("params"), dict):
            yield value["type"], value["params"]
        for child in value.values():
            yield from _effect_nodes(child)
    elif isinstance(value, (list, tuple)):
        for child in value:
            yield from _effect_nodes(child)


def _restore_printed_token_names(specs: list[AbilitySpec], raw: str) -> None:
    """Keep literal proper names after case-folded grammar recognition."""
    names = {
        match.group("name").casefold(): match.group("name")
        for match in re.finditer(
            r"\bcreate (?P<name>[^.\n]+?), a legendary \d+/\d+ ", raw, re.IGNORECASE,
        )
    }
    if not names:
        return

    def restore(value):
        if isinstance(value, dict):
            name = value.get("token_name")
            if isinstance(name, str) and name.casefold() in names:
                value["token_name"] = names[name.casefold()]
            for child in value.values():
                restore(child)
        elif isinstance(value, list):
            for child in value:
                restore(child)
        elif isinstance(value, EffectSpec):
            restore(value.params)

    for spec in specs:
        restore(spec.effects)
        restore(spec.modes)


# PAR-64 / Raid amount overrides keep their specialised row; the generic
# "instead" paragraph merge below must not pre-empt it.
_RAID_OVERRIDE_RE = re.compile(
    r"(?:if you attacked this turn, instead )?~ deals (?P<n>\d+) damage"
    r"(?: to that (?:permanent|player)(?: or player)?)?(?P<unpreventable> and the damage can'?t be prevented)?"
    r"(?: instead if you attacked this turn)?\.?",
    re.I,
)


#: PAR-216 (RULE 615.6, 118-area): "If X is 5 or more, this spell can't be countered and the damage can't be prevented."
#: (Banefire) / "Hellbent -- If you have no cards in hand, ..." (Demonfire) -- a rider on the preceding damage
#: instruction, not an independent effect: the condition gates that damage's unpreventability and the spell's own
#: uncounterability.
_X_AT_LEAST_RE = re.compile(r"x is (?P<n>\d+) or more", re.I)
_UNPREVENTABLE_RIDER_RE = re.compile(
    r"if (?P<cond>[^,]+), (?P<uncounterable>this spell can'?t be countered and )?the damage can'?t be prevented\.?",
    re.I,
)


def _unpreventable_rider_condition(text: str) -> Optional[dict[str, Any]]:
    """The structured condition of a "... the damage can't be prevented" rider, or ``None`` (fail closed)."""
    x_at_least = _X_AT_LEAST_RE.fullmatch(text.strip())
    if x_at_least is not None:
        return {"kind": "x_paid", "min": int(x_at_least.group("n"))}  # RULE 107.3c: the spell's announced X
    probe = parse_effect_body(f"if {text}, draw a card.")  # the shared leading-"if" condition reader
    if probe is not None and len(probe) == 1 and probe[0].type == "draw":
        return probe[0].condition
    return None


def parse_oracle(card: Any) -> ParseResult:
    """Memoized entry point — see `_parse_oracle_uncached` for the real work.

    Returns a deep copy of the cached `ParseResult` so a caller is always
    free to treat its `AbilitySpec`s as its own (matches
    `card_registry.register`'s "factory returns fresh specs each call"
    contract for the hand-authored registry) even though the parse itself
    now runs at most once per distinct input.
    """
    reason = unsupported_reason(card)
    if reason:
        return ParseResult(coverage=NEVER_SUPPORTED, unsupported_reason=reason)
    card = cleave_text.base_view(card)  # RULE 702.148a: cast normally, the brackets are only punctuation
    key = _parse_cache_key(card)
    cached = _PARSE_CACHE.get(key)
    if cached is None:
        halves = _room_halves(card)
        flip = _flip_halves(card)
        if halves:
            cached = _merge_room_halves([parse_oracle(half) for half in halves])
        elif flip:
            cached = _merge_flip_halves(parse_oracle(flip[0]), parse_oracle(flip[1]))
        else:
            cached = _parse_oracle_uncached(card)
            if cached.modeled and any(
                (spec.keyword or {}).get("name") == "overload" for spec in cached.specs
            ):
                altered = overload_variant(card)
                transformed = parse_oracle(altered) if altered is not None else None
                if transformed is None or not transformed.modeled:
                    residue = list(transformed.unclaimed) if transformed else []
                    cached = ParseResult(
                        specs=cached.specs, coverage=UNMODELED,
                        unclaimed=[f"Overload: {line}" for line in residue] or ["Overload"],
                    )
            if cached.modeled and any((spec.keyword or {}).get("name") == "cleave" for spec in cached.specs):
                altered = cleave_text.variant(card)  # RULE 702.148b: the same card without its bracketed words
                transformed = parse_oracle(altered) if altered is not None else None
                if transformed is None or not transformed.modeled:
                    residue = list(transformed.unclaimed) if transformed else []
                    cached = ParseResult(
                        specs=cached.specs, coverage=UNMODELED,
                        unclaimed=[f"Cleave: {line}" for line in residue] or ["Cleave"],
                    )
        _PARSE_CACHE[key] = cached
    return copy.deepcopy(cached)


def _room_halves(card: Any) -> list[Any]:
    """The two halves of a whole Room card (RULE 709.5: a split card with a shared "Room" type line), each
    as a card of its own, or ``[]`` for anything else. The front fields of a cached `Card` are the left
    half and its ``back_*`` fields the right one; a Room's rules text is its two halves' (a locked half has
    none), so the coverage verdict must read both — never just the front, which is all ``oracle_text`` holds."""
    type_line = str(getattr(card, "type_line", "") or "").lower()
    if getattr(card, "layout", "") != "split" or "room" not in type_line.split("—")[-1].split():
        return []
    back = card.back_face() if hasattr(card, "back_face") else None
    if back is None:
        return []
    front = copy.copy(card)
    front.name = str(card.name).split("//")[0].strip()
    front.back_name = front.back_type_line = front.back_oracle_text = front.back_mana_cost_string = ""
    front.keywords = []
    return [front, back]


#: Layouts whose second printed face is its own castable / playable / transformable characteristics set, bound
#: separately from the front when it is cast, played or turned face up (RULE 709.3 split halves, RULE 712.8b modal
#: DFC back, RULE 712.6 transform back, RULE 716.2b Adventure half, RULE 723.3c prepare spell). A Room (RULE 709.5)
#: and a flip card (RULE 710) share fields with these but are merged by their own helpers above.
_BACK_HALF_LAYOUTS = frozenset({"split", "adventure", "modal_dfc", "transform", "prepare"})


def castable_back_half(card: Any) -> Any:
    """The other half of a split / aftermath / fuse / Adventure / MDFC / transform / prepare card as a card of its own
    (`Card.back_face`), or ``None`` when the card has one face only. The card-level verdict reads this half too
    (``game.card_registry.card_coverage`): a card whose back half is unbound would otherwise count as playable on its
    front alone. `parse_oracle` itself stays the front's verdict, since only the registry knows a hand-authored half."""
    if getattr(card, "layout", "") not in _BACK_HALF_LAYOUTS or not hasattr(card, "back_face"):
        return None
    return card.back_face()


def _flip_halves(card: Any) -> list[Any]:
    """A Kamigawa flip card's two halves (RULE 710), each as a plain card, or ``[]`` for anything else: the normal
    half (named and typed as printed, with no second face) and the flipped half (`Card.flip_face`, which keeps the
    normal half's mana cost)."""
    flipped = card.flip_face() if hasattr(card, "flip_face") else None
    if flipped is None:
        return []
    front = copy.copy(card)
    front.name = str(card.name).split("//")[0].strip()
    front.layout = ""
    front.back_name = front.back_type_line = front.back_oracle_text = front.back_mana_cost_string = ""
    front.back_keywords = []
    return [front, flipped]


def _merge_flip_halves(front: ParseResult, flipped: ParseResult) -> ParseResult:
    """A flip card is `MODELED` only when both halves are — a flipped half nobody can play would leave the permanent
    half-working — but only the normal half's specs are bound up front: the flipped half's are bound by
    `RulesEngine._flip_permanent` when (and if) the permanent flips, so concatenating both (as for a Room, whose
    doors are all live) would hand an unflipped permanent its flipped half's abilities."""
    if front.never_supported or flipped.never_supported:
        coverage = NEVER_SUPPORTED
    else:
        coverage = MODELED if front.modeled and flipped.modeled else UNMODELED
    return ParseResult(specs=list(front.specs), coverage=coverage, unclaimed=[*front.unclaimed, *flipped.unclaimed])


def _merge_room_halves(results: list[ParseResult]) -> ParseResult:
    """A Room is `MODELED` only when both halves are; the specs are simply concatenated (the
    binder reads each half through `game/rooms.py`, which keeps them apart)."""
    if any(r.never_supported for r in results):
        coverage = NEVER_SUPPORTED
    else:
        coverage = MODELED if all(r.modeled for r in results) else UNMODELED
    return ParseResult(
        specs=[spec for r in results for spec in r.specs],
        coverage=coverage,
        unclaimed=[line for r in results for line in r.unclaimed],
    )


#: PAR-130: trigger events whose firing names the player a "that player"
#: target scope resolves to (`targeting.trigger_player_antecedent`). A
#: ``DAMAGE`` head only counts when its recipient filter is a player.
_THAT_PLAYER_EVENTS: frozenset[str] = frozenset({
    "CREATURES_DEALT_COMBAT_DAMAGE_TO_PLAYER", "ATTACKS", "PLAYER_ATTACKED",
    "BECOMES_TARGET", "STEP_BEGIN", "SPELL_CAST",
    # PAR-321 / RULE 603.2c: both stamp the acting player's ``player_id``, which `trigger_player_antecedent` reads.
    "LAND_PLAYED", "LIFE_LOST",
})
#: The head must name that player itself — the event alone isn't enough ("at
#: the beginning of **your** upkeep" is a `STEP_BEGIN` with no other player).
_THAT_PLAYER_HEAD_RE = re.compile(
    r"\b(?:a player|an opponent|each opponent's|each player's|defending player|"
    r"1 of your opponents|an opponent controls|attacks the monarch)\b"
)
#: …and the body mustn't name another player first, or "that player" is that
#: one instead (a prior "target opponent", a "for each opponent" iteration).
_THAT_PLAYER_BODY_RIVAL_RE = re.compile(r"\b(?:players?|opponents?)\b")


def _that_player_head_ok(event: str, filt: Any, text: str, *, allow_prior_target: bool = True) -> bool:
    """Whether a trigger (``event`` + recipient ``filt``, printed as ``text``)
    names the player a "that player" in its body refers to."""
    text = text.lower()
    if event in DEFENDING_PLAYER_COMBAT_EVENTS and "defending player" in text:
        # PAR-315 / RULE 508.1b: under an attack / blocked head the printed "defending player" is the very player the
        # firing event names (`defending_player_id`), so it is the "that player" antecedent no other player precedes.
        text = text.replace("defending player", "that player")
        return not _THAT_PLAYER_BODY_RIVAL_RE.search(text.split("that player", 1)[0].partition(", ")[2])
    before_that = text.split("that player", 1)[0]
    if re.search(
        r"\btarget (?:opponent|player)\b|\btarget [^.]+? (?:an opponent controls|you don'?t control)\b",
        before_that,
    ):
        return allow_prior_target
    player_damage = event == "DAMAGE" and isinstance(filt, dict) and filt.get("is_player")
    if event not in _THAT_PLAYER_EVENTS and not player_damage:
        return False
    head, sep, body = text.lower().partition(", ")
    if not sep or not _THAT_PLAYER_HEAD_RE.search(head):
        return False
    if event == "SPELL_CAST" and re.search(r"\byou cast\b", head):
        # RULE 603.2c: a spell trigger's "that player" is the one who cast it; under "whenever you cast ... during each
        # opponent's turn" that is you, while the printed "that player" names the opponent whose turn it is (Blightwing Bandit).
        return False
    return not _THAT_PLAYER_BODY_RIVAL_RE.search(body.split("that player", 1)[0])


#: `TargetSpec.per_player`'s vocabulary, mirrored here (no `game/` imports).
_PER_PLAYER_SCOPES = ("opponents", "players", "any_opponents")
#: The context a spell/activated ability's effects are walked under: no trigger
#: head names "that player", but per-player rounds and a prior target can.
_SPELL_CONTEXT: tuple[str, Any, str] = ("PRIOR_TARGET", None, "")


def _nested_trigger_context(node: dict, context: Optional[tuple[str, Any, str]], text: str):
    """A created/granted trigger establishes its own antecedents, independent of the outer ability."""
    if not any(isinstance(node.get(key), list) for key in ("effects", "grant_effects")):
        return context
    trigger = node.get("trigger")
    if isinstance(trigger, dict) and isinstance(trigger.get("event"), str):
        event, filt = trigger["event"], trigger.get("filter")
    elif isinstance(node.get("trigger_event"), str):
        event, filt = node["trigger_event"], node.get("filter")
    else:
        return context
    quoted = re.search(r'"([^"]*)"', text)
    description = ((quoted.group(1) if quoted else node.get("description", ""))
                   if isinstance(node.get("trigger_event"), str)
                   else node.get("description") or (quoted.group(1) if quoted else ""))
    description = re.sub(r"^until end of turn,\s*", "", str(description), flags=re.I)
    return event, filt, description


#: Target-kind markers whose "that player" needs a firing event (PAR-130; PAR-281 adds the graveyard form).
_THAT_PLAYER_KIND_SUFFIX = "_that_player_controls"
_THAT_PLAYER_GRAVEYARD_PREFIX = "that_player_graveyard_"


#: PAR-286: the "that player" pools an operand phrase announces through ``choose_targets`` (`object_phrase`); they read
#: the trigger event's player only (`targeting.trigger_player_antecedent`).
_EVENT_ONLY_THAT_PLAYER_KINDS = frozenset({"permanent_that_player_controls", "nonland_permanent_that_player_controls"})


def _is_that_player_kind(kind: Any) -> bool:
    return isinstance(kind, str) and (
        kind.endswith(_THAT_PLAYER_KIND_SUFFIX) or kind.startswith(_THAT_PLAYER_GRAVEYARD_PREFIX)
    )


def _that_player_tree_ok(node: Any, context: Optional[tuple[str, Any, str]], text: str) -> bool:
    """Walk a spec tree; every ``…_that_player_controls`` kind must sit under
    a trigger whose head names that player. A granted trigger (a dict with
    ``trigger_event`` — `grant_triggered_ability`) is its own context, read
    against the quoted ability text it was parsed from."""
    if isinstance(node, EffectSpec):
        return _that_player_tree_ok(node.params, context, text)
    if isinstance(node, (list, tuple)):
        return all(_that_player_tree_ok(item, context, text) for item in node)
    if not isinstance(node, dict):
        return True
    context = _nested_trigger_context(node, context, text)
    for key, val in node.items():
        if key.endswith("kind") and _is_that_player_kind(val):
            if node.get("per_player") in _PER_PLAYER_SCOPES:
                # "for each opponent/player, …" is its own antecedent, but
                # only a triggered ability or a spell (`targeting.
                # spell_target_rounds`) gathers its targets per round.
                if context is None:
                    return False
            elif context is None or not _that_player_head_ok(*context):
                return False
        elif key == "kinds" and isinstance(val, list) and any(_is_that_player_kind(kind) for kind in val):
            if any(kind in _EVENT_ONLY_THAT_PLAYER_KINDS for kind in val):
                # PAR-286: these pools are only resolved against the firing event's player (the attacked player);
                # a prior "target player" or "for each opponent" round does not feed them.
                if (node.get("per_player") in _PER_PLAYER_SCOPES or context is None
                        or not _that_player_head_ok(*context, allow_prior_target=False)):
                    return False
            elif node.get("per_player") in _PER_PLAYER_SCOPES:
                if context is None:
                    return False
            elif context is None or not _that_player_head_ok(*context):
                return False
        elif not _that_player_tree_ok(val, context, text):
            return False
    return True


def _opponents_batch_ok(spec: AbilitySpec) -> bool:
    """MEC-104: "…deals damage to one or more of your opponents" is one trigger per simultaneous
    batch. The combat aggregate dedupes that itself (`binding.core._contributor_condition`); a
    plain per-hit ``DAMAGE`` trigger cannot, so it is only sound with "this ability triggers
    only once each turn" (Molten Lavamancer) — otherwise fail closed."""
    trigger = spec.trigger or {}
    if spec.ability_kind != "triggered" or not trigger.get("opponents_batch"):
        return True
    return trigger.get("event") != "DAMAGE" or bool(trigger.get("limit"))


def _action_limit_ok(spec: AbilitySpec) -> bool:
    """PAR-135: "Do this only once each turn" limits the action a *trigger* offers (`spec.fold_action_limit` turns
    it into a gated `seq` with a stamp). On any other ability kind, or where no stamp can be placed, nothing
    would honour the marker, so it fails closed rather than silently dropping the limit."""
    if spec.ability_kind != "triggered":
        return not contains_marker(spec.effects, ACTION_ONCE_PER_TURN_MARKER)
    return fold_action_limit(spec.effects, ACTION_ONCE_PER_TURN_MARKER, spec.raw_text or "") is not None


_EXILED_CARDS_COLORS_MANA_RE = re.compile(r"add 1 mana of any of the exiled cards' colou?rs")


_TAP_X_COST_RE = re.compile(r"\btap x untapped\b")


def _tap_x_cost_ok(spec: AbilitySpec) -> bool:
    """RULE 602.2b: admit X-sized tap costs only when the shared cost
    grammar recognizes the entire cost and its TAP_OTHERS_X component."""
    cost = spec.cost if isinstance(spec.cost, dict) else None
    text = str((cost or {}).get("text", "")).lower()
    if not _TAP_X_COST_RE.search(text):
        return True
    scan = scan_cost_text(text)
    tapped = scan.hits.get("tap_others")
    return scan.leftover is None and tapped is not None and tapped.group("n").lower() == "x"


_TRAILING_WINDOW_CONDITION_RE = re.compile(r"\byou may (?:play|cast)\b[^.]*\bif\b", re.IGNORECASE)


def _cast_window_ok(spec: AbilitySpec) -> bool:
    """PAR-167: two ways a casting-window effect could be claimed with the wrong meaning.

    * A trailing "... if <condition>" is peeled off a multi-sentence body and stamped on *every* effect, so an
      exile clause plus its casting window would be gated as a whole ("exile the top card ... you may play it if
      you control a Kavu" exiling only while the Kavu stands). The condition belongs to the window alone, which
      this spec shape cannot express: fail closed.
    * "... with mana value less than or equal to that damage" reads the firing damage event's amount; under any
      other ability kind "that damage" names nothing the cast could measure.
    """
    for effect in spec.effects:
        if effect.type == "cast_window_exiled_pool":
            # PAR-169: a *leading* "if <condition>, exile ... you may play it" gates the exile, so stamping it on
            # the window too is harmless (nothing exiled, nothing to play); only a condition trailing the window
            # sentence belongs to the window alone.
            if effect.condition is not None and _TRAILING_WINDOW_CONDITION_RE.search(spec.raw_text or ""):
                return False
            # RULE 107.3: a trigger has no announced X for this casting cap.
            if (spec.ability_kind == "triggered"
                    and effect.params.get("card_filter", {}).get("max_mana_value") == "x"):
                return False
        amount = effect.params.get("max_mana_value_amount") if effect.type == "free_cast_from_hand" else None
        if isinstance(amount, dict) and amount.get("kind") == "trigger_event" and not (
            spec.ability_kind == "triggered" and (spec.trigger or {}).get("event") == "DAMAGE"
        ):
            return False
    return True


#: PAR-284 / RULE 601.2i: the one trigger event whose payload names a spell's mana value ("that spell's mana value").
_SPELL_MV_EVENTS: frozenset[str] = frozenset({"SPELL_CAST"})
#: The `SPELL_CAST` payload fields an amount may read ("that spell's mana value", "the amount of mana spent to cast that
#: spell", "each color of mana spent to cast that spell", RULE 601.2h-i); no other event carries them.
_SPELL_EVENT_FIELDS: frozenset[str] = frozenset({"mana_value", "mana_spent", "colors_spent"})


def _event_amount_antecedent_ok(spec: AbilitySpec) -> bool:
    """PAR-284 milestone 19 (RULE 120.3, 119.3): a `trigger_event` amount that names its ``event`` ("the amount of life
    you gained" -> ``LIFE_GAINED``) reads that event's ``amount`` payload, which only the ability's own trigger carries.
    Any other head (a spell, an activated ability, another event) has no such payload, so the clause stays unclaimed."""

    def wanted_events(node: Any) -> "list[str]":
        if isinstance(node, EffectSpec):
            return wanted_events(node.params)
        if isinstance(node, dict):
            own = [node["event"]] if node.get("kind") == "trigger_event" and isinstance(node.get("event"), str) else []
            return own + [e for child in node.values() for e in wanted_events(child)]
        if isinstance(node, (list, tuple)):
            return [e for child in node for e in wanted_events(child)]
        return []

    wanted = wanted_events([spec.effects, spec.modes])
    if not wanted:
        return True
    event = (spec.trigger or {}).get("event") if spec.ability_kind == "triggered" else None
    return isinstance(event, str) and all(w == event for w in wanted)


def _spell_mv_antecedent_ok(spec: AbilitySpec) -> bool:
    """PAR-284: an amount that reads the firing event's ``mana_value`` ("create X tokens, where X is that spell's mana
    value") names a spell only under a "whenever you cast ..." trigger. Anywhere else (an activated ability, a spell,
    another trigger event) the event has no such field, so the clause stays unclaimed rather than measure 0."""

    def reads_event_mv(node: Any) -> bool:
        if isinstance(node, EffectSpec):
            return reads_event_mv(node.params)
        if isinstance(node, dict):
            if node.get("kind") == "trigger_event" and node.get("field") in _SPELL_EVENT_FIELDS:
                return True
            if node.get("protection_from_trigger_spell_colors"):
                return True
            if node.get("kind") == "color_count" and node.get("of") == "trigger_spell":
                return True  # "that spell's colors" (RULE 105.1, 601.2i): the firing cast event's spell
            return any(reads_event_mv(child) for child in node.values())
        if isinstance(node, (list, tuple)):
            return any(reads_event_mv(child) for child in node)
        return False

    if not reads_event_mv([spec.effects, spec.modes]):
        return True
    event = (spec.trigger or {}).get("event") if spec.ability_kind == "triggered" else None
    events = event if isinstance(event, list) else [event]
    return bool(events) and all(e in _SPELL_MV_EVENTS for e in events)


def _becomes_x_antecedent_ok(spec: AbilitySpec, card: Any) -> bool:
    """RULE 107.3a: X plus a constant in a base-P/T change needs an announced X."""
    reads_x = any(
        kind == "bind" and params.get("name") == "becomes_power"
        and (params.get("amount") or {}).get("amount") == "x"
        for kind, params in _effect_nodes(spec)
    )
    if not reads_x:
        return True
    if spec.ability_kind == "activated":
        return "{x}" in (spec.cost or {}).get("text", "").lower()
    return spec.ability_kind == "spell_effect" and "{x}" in (getattr(card, "mana_cost_string", "") or "").lower()


def _spell_name_antecedent_ok(spec: AbilitySpec) -> bool:
    """PAR-284 (RULE 201.2): a count measured against the firing spell's name ("the same name as that spell") names a
    spell only under a "whenever a player casts a spell" trigger; anywhere else ``trigger_subject`` is another object."""

    def reads_trigger_subject_name(node: Any) -> bool:
        if isinstance(node, EffectSpec):
            return reads_trigger_subject_name(node.params)
        if isinstance(node, dict):
            if node.get("kind") == "count_selector" and node.get("reference") == "trigger_subject" \
                    and "named_as_reference" in ((node.get("selector") or {}).get("filter") or {}):
                return True
            return any(reads_trigger_subject_name(child) for child in node.values())
        if isinstance(node, (list, tuple)):
            return any(reads_trigger_subject_name(child) for child in node)
        return False

    if not reads_trigger_subject_name([spec.effects, spec.modes]):
        return True
    event = (spec.trigger or {}).get("event") if spec.ability_kind == "triggered" else None
    events = event if isinstance(event, list) else [event]
    return bool(events) and all(e in _SPELL_MV_EVENTS for e in events)


#: `effect_amounts.ANY_COUNTER_KIND`: the ``counter`` of a count over every kind of counter ("for each counter on it").
_ANY_COUNTER_KIND = "*"


def _any_counter_referent_ok(spec: AbilitySpec) -> bool:
    """PAR-284 (RULE 122.1): "for each counter on it" measures ``of: source``, which is the ability's own object only
    under a self trigger, an activated ability or a spell. Under a group trigger ("whenever a creature you control
    attacks alone, ... counters on it") "it" is the firing creature, a referent this amount does not name, so the
    clause stays unclaimed rather than count the wrong permanent."""

    def reads_source_counters(node: Any) -> bool:
        if isinstance(node, EffectSpec):
            return reads_source_counters(node.params)
        if isinstance(node, dict):
            if node.get("kind") == "counters" and node.get("counter") == _ANY_COUNTER_KIND and node.get("of") == "source":
                return True
            return any(reads_source_counters(child) for child in node.values())
        if isinstance(node, (list, tuple)):
            return any(reads_source_counters(child) for child in node)
        return False

    if spec.ability_kind != "triggered" or not reads_source_counters([spec.effects, spec.modes]):
        return True
    subject = ((spec.trigger or {}).get("condition") or {}).get("subject")
    return subject in (None, "self")


#: ENG-64: the object events whose firing object a mass group's ``reference: trigger_subject`` ("it" / "that creature")
#: names; a dies / leaves event is read as last-known information (RULE 608.2h, `effect_conditions.last_known_subject`).
_GROUP_REFERENCE_EVENTS: frozenset[str] = frozenset({"DIES", "LEAVES_BATTLEFIELD", "ENTERS_BATTLEFIELD"})


#: The relative filter keys that read the "reference" object ("shares a color with it", "with that name"): what a mass group
#: compares with, so under a group trigger it must say which object that is (``reference: trigger_subject``).
_GROUP_RELATIVE_FILTER_KEYS: frozenset[str] = frozenset({
    "shares_color_with_reference", "shares_creature_type_with_reference", "shares_card_type_with_reference",
    "named_as_reference",
})


def _group_reference_ok(spec: AbilitySpec) -> bool:
    """ENG-64 (RULE 603.2 / 608.2c): a mass group carrying ``reference: trigger_subject`` ("destroy all other creatures
    that share a color with it") compares with the firing object, which exists only under a group-subject trigger of a
    `_GROUP_REFERENCE_EVENTS` event. Under a self trigger, an activated ability or a spell "it" is another object, so
    the clause stays unclaimed rather than compare with the wrong one."""

    def reads_group_reference(node: Any) -> bool:
        if isinstance(node, EffectSpec):
            return reads_group_reference(node.params)
        if isinstance(node, dict):
            if ("zone" in node and node.get("reference") == "trigger_subject") or node.get("shares_type_with"):
                return True
            return any(reads_group_reference(child) for child in node.values())
        if isinstance(node, (list, tuple)):
            return any(reads_group_reference(child) for child in node)
        return False

    def reads_unreferenced_relative_group(node: Any) -> bool:
        # An effect's own ``group`` / ``selector`` whose filter compares with "it" but names no reference compares with the
        # ability's source, which is not what a group trigger's "it" means.
        if isinstance(node, EffectSpec):
            return reads_unreferenced_relative_group(node.params)
        if isinstance(node, dict):
            for key in ("group", "selector"):
                group = node.get(key)
                # A count amount ("for each other creature that shares a creature type with it") names its reference on
                # the amount node itself (`effect_amounts`), so only a bare effect group needs the key on the group.
                if (isinstance(group, dict) and "zone" in group and "reference" not in group and "reference" not in node
                        and _GROUP_RELATIVE_FILTER_KEYS & set(group.get("filter") or {})):
                    return True
            return any(reads_unreferenced_relative_group(child) for child in node.values())
        if isinstance(node, (list, tuple)):
            return any(reads_unreferenced_relative_group(child) for child in node)
        return False

    trigger_subject = ((spec.trigger or {}).get("condition") or {}).get("subject") if spec.ability_kind == "triggered" else None
    if trigger_subject not in (None, "self") and reads_unreferenced_relative_group([spec.effects, spec.modes]):
        return False
    if not reads_group_reference([spec.effects, spec.modes]):
        return True
    if spec.ability_kind != "triggered":
        return False
    trigger = spec.trigger or {}
    events = trigger.get("event") if isinstance(trigger.get("event"), list) else [trigger.get("event")]
    return (((trigger.get("condition") or {}).get("subject")) in ("group", "self_or_group")
            and bool(events) and all(e in _GROUP_REFERENCE_EVENTS for e in events))


#: The object events whose firing object is the one a "counters on that creature" amount names, with its counters as
#: they were (a dies / leaves event carries the last-known tally, RULE 603.10a; an enters event reads them live).
_TRIGGER_SUBJECT_COUNTER_EVENTS: frozenset[str] = frozenset({"DIES", "LEAVES_BATTLEFIELD", "ENTERS_BATTLEFIELD"})


def _trigger_subject_counters_ok(spec: AbilitySpec) -> bool:
    """PAR-284 (RULE 122.1 / 603.10a): a counters amount ``of: trigger_subject`` ("for each fungus counter on that creature")
    names the firing object only under a group-subject trigger of a `_TRIGGER_SUBJECT_COUNTER_EVENTS` event; under any
    other head the referent is something else, so the clause stays unclaimed rather than count the wrong permanent."""

    def reads_subject_counters(node: Any) -> bool:
        if isinstance(node, EffectSpec):
            return reads_subject_counters(node.params)
        if isinstance(node, dict):
            if node.get("kind") == "counters" and node.get("of") == "trigger_subject":
                return True
            return any(reads_subject_counters(child) for child in node.values())
        if isinstance(node, (list, tuple)):
            return any(reads_subject_counters(child) for child in node)
        return False

    if not reads_subject_counters([spec.effects, spec.modes]):
        return True
    if spec.ability_kind != "triggered":
        return False
    trigger = spec.trigger or {}
    events = trigger.get("event") if isinstance(trigger.get("event"), list) else [trigger.get("event")]
    return (((trigger.get("condition") or {}).get("subject")) == "group"
            and bool(events) and all(e in _TRIGGER_SUBJECT_COUNTER_EVENTS for e in events))


def _iteration_reference_ok(spec: AbilitySpec) -> bool:
    """PAR-284 (RULE 608.2): an amount measured ``reference: iteration`` ("for each Aura attached to that creature" inside a
    per-member loop) names the loop item, so it is only meaningful inside a ``for_each`` body; anywhere else the referent
    is unbound and the clause stays unclaimed rather than measure 0."""

    def unbound(node: Any, inside_loop: bool) -> bool:
        if isinstance(node, EffectSpec):
            return unbound(node.params, inside_loop)
        if isinstance(node, dict):
            if node.get("reference") == "iteration" and not inside_loop:
                return True
            looped = inside_loop or (isinstance(node.get("over"), dict) and isinstance(node.get("effects"), list))
            return any(unbound(child, looped) for child in node.values())
        if isinstance(node, (list, tuple)):
            return any(unbound(child, inside_loop) for child in node)
        return False

    return not unbound([spec.effects, spec.modes], False)


def _reveal_mana_ability_ok(spec: AbilitySpec) -> bool:
    """RULE 605.1a / 605.3: an untargeted activated ability that adds mana is a mana ability and resolves at once, so
    it can pay for a spell mid-cast. "Reveal any number of <quality> cards in your hand. Add {C}{C} for each card
    revealed this way." (Metalworker, Sacellum Godspeaker) needs the reveal answered during payment, which the mana
    path cannot ask; the stack-based reading would be wrong, so it stays unclaimed."""
    if spec.ability_kind != "activated":
        return True
    types = json.dumps([e.to_dict() for e in spec.effects], default=str)
    return not ('"reveal_any_number_hand_cards"' in types and '"add_mana"' in types)


def _this_way_window_ok(spec: AbilitySpec) -> bool:
    """PAR-284 (RULE 608.2c): a discard / sacrifice "this way" amount reads the events logged since a `mark_event_log`
    window opened in front of the instruction it measures (`effect_body.open_this_way_window`). An ability that reads
    one with no window (an additional cost's sacrifice happened at cast time) would measure 0, and one that also keeps a
    bare announced X (``"x"``) has no X for it to name (a trigger's later sentence), so both stay unclaimed."""
    reads = False
    opened = False
    dangling_x = False

    def walk(node: Any) -> None:
        nonlocal reads, opened, dangling_x
        if isinstance(node, EffectSpec):
            walk(node.type)
            walk(node.params)
        elif isinstance(node, dict):
            if node.get("kind") in ("this_way_count", "this_way_sum", "this_way_max") and node.get("pool") in ("discarded", "sacrificed"):
                reads = True
            if node.get("kind") == "counter_recipients_since_mark":
                reads = True  # PAR-287: the "countered" pool is a window too
            dangling_x = dangling_x or any(v == "x" for v in node.values())
            for child in node.values():
                walk(child)
        elif isinstance(node, (list, tuple)):
            for child in node:
                walk(child)
        elif node == "mark_event_log":
            opened = True

    walk([spec.effects, spec.modes])
    return not reads or (opened and not dangling_x)


def _amass_x_ok(spec: AbilitySpec) -> bool:
    """PAR-243: an "amass Orcs X" count is only sound once a `bind` has measured the X (``"$n"``).

    A literal ``"x"`` surviving in a spell, an activation or an unbound trigger has no announced {X} to read,
    and `AmassEffect` has no such reading, so that card stays unclaimed rather than crash at bind time."""
    if spec.ability_kind == "spell_effect":
        # PAR-342 (Assault on Osgiliath), RULE 107.3c / 601.2b: a spell announces its {X} as it is cast, and
        # `RulesEngine._substitute_x` rewrites the "x" count of every effect on resolution.
        return True
    return not any(
        kind == "amass" and params.get("count") == "x" for kind, params in _effect_nodes([spec.effects, spec.modes])
    )


def _counters_removed_amounts_ok(spec: AbilitySpec) -> bool:
    """RULE 602.2b: a ``counters_removed_as_cost`` amount ("the number of counters removed this way") reads the total the
    activation's own cost stamped on its source, so it is only sound in an activated ability whose cost text removes
    counters of that kind (any kind when the amount names none). A trigger, spell or effect-side removal fails closed."""
    cost = str((spec.cost or {}).get("text", ""))

    def walk(node: Any) -> bool:
        if isinstance(node, EffectSpec):
            return walk(node.params)
        if isinstance(node, dict):
            if node.get("selector") == COUNTERS_REMOVED_BOUND_SELECTOR:
                # MEC-172 / RULE 601.2b-c: a target bound reading the removed count needs an *announced* removal (X, "any
                # number" or "1 or more"), so the amount exists while targets are chosen.
                if spec.ability_kind != "activated" or not re.search(
                    r"\bremove (?:\d+ or more|any number of|x) (?:\S+ )?counters? from ~(?:,|$)", cost,
                ):
                    return False
            if node.get("kind") == "counters_removed_as_cost":
                counter = re.escape(str(node["counter"])) + " " if node.get("counter") else r"(?:\S+ )?"
                if spec.ability_kind != "activated" or not re.search(
                    rf"\bremove (?:all|\d+|x) {counter}counters? from ~(?:,|$)", cost,
                ):
                    return False
            return all(walk(child) for child in node.values())
        if isinstance(node, (list, tuple)):
            return all(walk(child) for child in node)
        return True

    return walk([spec.effects, spec.modes])


#: MEC-145: the evidence a cost of each referent verb leaves -- on an activated ability's cost text, and on a spell's
#: `additional_cost` dict key -- without which a "the <verb>ed card's <stat>" amount has no referent to read.
_COST_REFERENT_COST_TEXT: dict[str, str] = {
    "discarded": r"\bdiscard\b(?! (?:your hand|~))",
    "exiled": r"\bexile (?!~)[^,:]*(?:from your graveyard|of your library)|\bexile an? creature you control",
    "tapped": r"\btap (?!~)", "revealed": r"\breveal\b",
    "sacrificed": r"\bsacrifice\b",
    "amassed": r"\bamass\b",  # MEC-172: not a cost -- the Army an `amass` instruction of the same ability fed
    "excess": r"\bexcess\b",  # MEC-172: ... nor is the excess damage a spell dealt before its reflexive trigger
}
_COST_REFERENT_ADDITIONAL_KEYS: dict[str, frozenset[str]] = {
    "discarded": frozenset({"discard"}), "exiled": frozenset({"exile_from_graveyard", "exile_creature"}),
    "tapped": frozenset({"tap_others"}), "revealed": frozenset({"reveal_from_hand"}),
    "sacrificed": frozenset({"sacrifice", "sacrifice_count"}),
    "amassed": frozenset(), "excess": frozenset(),
}
_COST_REFERENT_SELECTOR_RE = re.compile(
    r"^cost_referent_(?P<kind>[a-z]+?)_(?:creature_)?(?:mana_value|power|toughness|card_types|count|subtype_[a-z-]+_count)$")


def _cost_referents_ok(spec: AbilitySpec, effect_specs: list[AbilitySpec]) -> bool:
    """RULE 608.2h: a ``cost_referent_<kind>_<stat>`` amount reads what the ability's own cost (or a spell's additional
    cost) moved, so it is sound only in an activated ability whose cost text, or a spell whose `additional_cost`, has that
    verb. A trigger, or a cost of another verb, fails closed rather than measuring an empty record as 0."""
    cost = str((spec.cost or {}).get("text", ""))
    # MEC-171 / RULE 603.12: a "you may <discard / exile / sacrifice ...>. When you do, ..." is a `pay_cost_then` whose own
    # cost moves the object; it records that object on the source for the reflexive payoff exactly as an ability cost does.
    # MEC-172: a plain `choose_objects{record_referent}` ("tap up to one untapped creature you control. When you do, ...")
    # records its pick the same way, and an `amass` records the Army it fed.
    paid_in_body = " ".join(
        str(params.get("cost", "")) if kind == "pay_cost_then"
        else f"{params.get('action', '')} " if kind == "choose_objects" and params.get("record_referent")
        else "amass" if kind == "amass" else "excess" if kind == "reflexive_trigger" and params.get("record_excess") else ""
        for kind, params in _effect_nodes([spec.effects, spec.modes])
    )

    def paid(kind: str) -> bool:
        if paid_in_body and re.search(_COST_REFERENT_COST_TEXT[kind], paid_in_body) is not None:
            return True
        if spec.ability_kind == "activated":
            return re.search(_COST_REFERENT_COST_TEXT[kind], cost) is not None
        if spec.ability_kind == "spell_effect":
            return any(
                other.additional_cost and set(other.additional_cost) & _COST_REFERENT_ADDITIONAL_KEYS[kind]
                for other in effect_specs
            )
        return False

    def walk(node: Any) -> bool:
        if isinstance(node, EffectSpec):
            return walk(node.params)
        if isinstance(node, dict):
            kind_read = node.get("shares_creature_type_with_referent")  # MEC-171: a filter reading a recorded object
            if kind_read is not None and not paid(str(kind_read)):
                return False
            # Any string value may name the selector (``selector``, an anthem's ``power_count``, ...).
            for value in node.values():
                found = _COST_REFERENT_SELECTOR_RE.match(value) if isinstance(value, str) else None
                if found is not None and not paid(found.group("kind")):
                    return False
            return all(walk(child) for child in node.values())
        if isinstance(node, (list, tuple)):
            return all(walk(child) for child in node)
        return True

    return walk([spec.effects, spec.modes])


def _respell_cost_sacrificed_pools(effect_specs: list[AbilitySpec]) -> None:
    """MEC-169 / RULE 608.2h: "for each creature sacrificed this way" / "the total power of the creatures sacrificed this
    way" after a *cost* that sacrificed (Emrakul's Evangel, Vicious Betrayal, Sword of the Ages) measures the objects the
    cost moved, not an instruction of the effect: the amount is respelled onto the cost's ``sacrificed`` referents
    (`game/cost_referents.py`, snapshotted as each object left). An ability whose own body also sacrifices keeps the
    "this way" window reading, and a filter outside "creature" (a subtype, colour, "non-") is left for the window check
    to refuse rather than measured wrongly."""
    count_stat, sum_stats = "count", {"power", "toughness", "mana_value"}

    def selector(node: dict) -> Optional[str]:
        filt = {key: value for key, value in node.items() if key in ("card_type", "negate", "subtype", "color")}
        if set(filt) == {"subtype"} and node.get("kind") == "this_way_count":
            # MEC-173: "for each Spirit sacrificed this way" counts the records that were of that subtype.
            return f"cost_referent_sacrificed_subtype_{str(filt['subtype']).lower()}_count"
        if filt and filt != {"card_type": "creature"}:
            return None
        prefix = "creature_" if filt else ""
        if node.get("kind") == "this_way_count":
            return f"cost_referent_sacrificed_{prefix}{count_stat}"
        stat = str(node.get("characteristic", ""))
        return f"cost_referent_sacrificed_{prefix}{stat}" if stat in sum_stats else None

    def rewrite(node: Any) -> Any:
        if isinstance(node, EffectSpec):
            node.params = rewrite(node.params)
            return node
        if isinstance(node, dict):
            if node.get("kind") in ("this_way_count", "this_way_sum") and node.get("pool") == "sacrificed":
                chosen = selector(node)
                if chosen is not None:
                    kept = {key: value for key, value in node.items()
                            if key not in ("kind", "pool", "card_type", "negate", "subtype", "color", "characteristic")}
                    return {"kind": "count_selector", "selector": chosen, **kept}
            return {key: rewrite(value) for key, value in node.items()}
        if isinstance(node, list):
            return [rewrite(child) for child in node]
        return node

    for spec in effect_specs:
        if not _cost_paid(spec, "sacrificed", effect_specs):
            continue
        if any("sacrifice" in kind for kind, _ in _effect_nodes([spec.effects, spec.modes])):
            continue
        spec.effects = rewrite(spec.effects)
        if spec.modes:
            spec.modes = rewrite(spec.modes)


#: Effects that leave the REVEALED referent (RULE 701.20): "the revealed card's <stat>" after one of them names that card.
_REVEAL_PRODUCER_TYPES = ("reveal_top", "put_revealed_card", "reveal_random_hand_card")
_REVEALED_STATS = {"mana_value", "power", "toughness"}


def _respell_effect_revealed_referents(effect_specs: list[AbilitySpec]) -> None:
    """RULE 608.2h / 701.20: a "the revealed card's <stat>" that no reveal *cost* paid names the card an earlier
    instruction of the same effect revealed (Planeswalker's Scorn), so the cost-referent reading is respelled onto the
    `revealed` characteristic. An ability with a reveal cost keeps the cost reading."""
    for spec in effect_specs:
        if _cost_paid(spec, "revealed", effect_specs):
            continue
        if not any(_has_effect_type(node, _REVEAL_PRODUCER_TYPES) for node in [spec.effects, spec.modes]):
            continue

        def rewrite(node: Any) -> None:
            if isinstance(node, EffectSpec):
                rewrite(node.params)
            elif isinstance(node, dict):
                for key, value in list(node.items()):
                    found = _COST_REFERENT_SELECTOR_RE.match(value) if isinstance(value, str) else None
                    stat = value[len("cost_referent_revealed_"):] if found and found.group("kind") == "revealed" else None
                    if stat in _REVEALED_STATS:
                        # the sibling `selector` key belongs to the count_selector dict this value sits in
                        node.clear()
                        node.update({"kind": "characteristic", "characteristic": stat, "of": "revealed", "minimum": 0})
                        return
                    rewrite(value)
            elif isinstance(node, (list, tuple)):
                for child in node:
                    rewrite(child)

        rewrite([spec.effects, spec.modes])


def _has_effect_type(node: Any, types: tuple[str, ...]) -> bool:
    if isinstance(node, EffectSpec):
        return node.type in types or _has_effect_type(node.params, types)
    if isinstance(node, dict):
        return any(_has_effect_type(v, types) for v in node.values())
    if isinstance(node, (list, tuple)):
        return any(_has_effect_type(v, types) for v in node)
    return False


def _link_exile_referents(effect_specs: list[AbilitySpec]) -> None:
    """RULE 607.2a / 608.2h: a "the exiled card's <stat>" that no cost of its own ability paid names the card another
    ability of the *same object* exiled (Bishop of Binding's attack trigger reading its enter trigger's exile, Drach'Nyen's
    Equipment reading its own exile). The amount is respelled onto the linked-exile handle (`linked_exile_<stat>`) and the
    exiling effects are told to record the link. A card with no exile effect, or whose ability paid its own exile cost,
    keeps the cost reading (and `_cost_referents_ok` then refuses what no cost paid)."""
    exilers = [params for spec in effect_specs for kind, params in _effect_nodes([spec.effects, spec.modes])
               if kind == "exile" and params.get("target_kind")]
    # An additional cost that exiles (Redemptor Dreadnought's optional one) links the exiled card to the spell, which is the
    # same object once it enters; the engine records that link, so no effect needs flagging.
    cost_exile = any(spec.additional_cost and "exile_from_graveyard" in spec.additional_cost for spec in effect_specs)
    if not exilers and not cost_exile:
        return

    def rewrite(spec: AbilitySpec, node: Any) -> bool:
        changed = False
        if isinstance(node, EffectSpec):
            return rewrite(spec, node.params)
        if isinstance(node, dict):
            for key, value in list(node.items()):
                found = _COST_REFERENT_SELECTOR_RE.match(value) if isinstance(value, str) else None
                if (found is not None and found.group("kind") == "exiled"
                        and not _cost_paid(spec, "exiled", effect_specs)
                        and not value.endswith("card_types")):
                    node[key] = "linked_exile_" + value[len("cost_referent_exiled_"):]
                    changed = True
                else:
                    changed = rewrite(spec, value) or changed
        elif isinstance(node, (list, tuple)):
            for child in node:
                changed = rewrite(spec, child) or changed
        return changed

    if any([rewrite(spec, [spec.effects, spec.modes]) for spec in effect_specs]):
        for params in exilers:
            params["track_exiled_with"] = True


def _cost_paid(spec: AbilitySpec, kind: str, effect_specs: list[AbilitySpec]) -> bool:
    """Whether ``spec``'s own cost (or a spell's `additional_cost`) has the ``kind`` verb."""
    if spec.ability_kind == "activated":
        return re.search(_COST_REFERENT_COST_TEXT[kind], str((spec.cost or {}).get("text", ""))) is not None
    if spec.ability_kind == "spell_effect":
        return any(other.additional_cost and set(other.additional_cost) & _COST_REFERENT_ADDITIONAL_KEYS[kind]
                   for other in effect_specs)
    return False


def _amassed_army_ok(spec: AbilitySpec) -> bool:
    """RULE 701.47a: "the amassed Army's power" (`of: "amassed_army"`) names the Army an `amass` of the *same* ability
    just fed, so an ability reading it must also hold an `amass` effect; otherwise the amount would measure nothing."""

    def reads(node: Any) -> bool:
        if isinstance(node, EffectSpec):
            return reads(node.params)
        if isinstance(node, dict):
            return node.get("of") == "amassed_army" or any(reads(v) for v in node.values())
        if isinstance(node, (list, tuple)):
            return any(reads(v) for v in node)
        return False

    return not reads([spec.effects, spec.modes]) or any(
        kind == "amass" for kind, _ in _effect_nodes([spec.effects, spec.modes]))


def _cast_payment_bounds_ok(spec: AbilitySpec) -> bool:
    """MEC-172 / RULE 601.2c-h: a target ceiling measured from the mana that paid for a spell ("mana value less than or equal
    to the number of colors of mana spent to cast ~") is knowable only for a *triggered* ability of the resulting
    permanent; a spell's or an activation's own targets are chosen before that payment exists, so they stay unclaimed."""
    if spec.ability_kind == "triggered":
        return True

    def reads(node: Any) -> bool:
        if isinstance(node, EffectSpec):
            return reads(node.params)
        if isinstance(node, dict):
            for key in ("max_mana_value", "exact_mana_value"):
                bound = node.get(key)
                selector = bound.get("count_selector") if isinstance(bound, dict) else None
                if isinstance(selector, str) and selector in CAST_PAYMENT_SELECTORS:
                    return True
            return any(reads(v) for v in node.values())
        if isinstance(node, (list, tuple)):
            return any(reads(v) for v in node)
        return False

    return not reads([spec.effects, spec.modes])


def _referent_bounds_announceable_ok(spec: AbilitySpec) -> bool:
    """MEC-172 / RULE 601.2c vs 601.2h + 603.3d: a *target bound* that reads a recorded referent ("mana value less than or equal
    to the discarded card's mana value", "power less than or equal to the tapped creature's power") is knowable only for the
    target of a reflexive trigger, announced after the antecedent moved the object. In the ability's own body (or an
    activation / spell whose cost moves the object) the target is chosen before that cost is paid, so it stays unclaimed."""

    def violates(node: Any, reflexive: bool) -> bool:
        if isinstance(node, EffectSpec):
            return violates(node.params, reflexive)
        if isinstance(node, dict):
            if not reflexive:
                bound_selectors = [
                    (node.get(key) or {}).get("count_selector") for key in ("max_mana_value", "exact_mana_value")
                    if isinstance(node.get(key), dict)
                ]
                bound_selectors.append((node.get("stat_count_bound") or {}).get("selector"))
                if any(isinstance(sel, str) and sel.startswith("cost_referent_") for sel in bound_selectors):
                    return True
            return any(violates(v, reflexive or key == "then_trigger") for key, v in node.items())
        if isinstance(node, (list, tuple)):
            return any(violates(v, reflexive) for v in node)
        return False

    return not violates([spec.effects, spec.modes], False)


def spec_subtype_violations(spec: AbilitySpec) -> list:
    """BUG-92 / ENG-70: the categorical values of ``spec`` outside their closed vocabularies (subtypes first, then
    card types, colors, keywords, zones, sentinels; see `AbilitySpec.vocabulary_violations`); empty when sound."""
    return spec.vocabulary_violations()


def _sacrificed_mv_filter_ok(spec: AbilitySpec) -> bool:
    """RULE 608.2h: the `exact_mana_value: "sacrificed_cost"` filter reads the creature the ability's own cost sacrificed,
    so it is claimed only on an activated ability whose cost text sacrifices; anywhere else it would measure nothing."""

    def reads(node: Any) -> bool:
        if isinstance(node, EffectSpec):
            return reads(node.params)
        if isinstance(node, dict):
            return node.get("exact_mana_value") == "sacrificed_cost" or any(reads(v) for v in node.values())
        if isinstance(node, (list, tuple)):
            return any(reads(v) for v in node)
        return False

    return not reads([spec.effects, spec.modes]) or _cost_paid(spec, "sacrificed", [spec])


def _dig_x_ok(spec: AbilitySpec) -> bool:
    """A dig's ``x`` count ("look at the top X cards") is the announced {X} of a spell or an activated
    ability. Under a trigger nothing announced an X (the word then means a measured or "where X is"
    amount), so it fails closed instead of reading 0."""
    if not _counters_removed_amounts_ok(spec):
        return False
    if any(
        params.get("count") == "x" or params.get("max_mana_value") == "x"
        for params in _dig_params(spec.effects, ("look_top_cast_free",))
    ):
        return False  # PAR-292 M19: the free-cast dig has no announced-X reading (only a bound `$n` count)
    if spec.ability_kind != "triggered":
        # PAR-292 M12: "shares a creature type with it / that creature" names the trigger's own source or creature; with
        # no trigger the placeholder resolves to nothing, so the pick would silently offer no card.
        return not any(
            effect.type == "inspect_top_choose"
            and isinstance((effect.params.get("criteria") or {}).get("shares_creature_type_with"), str)
            for effect in spec.effects
        )
    # PAR-292 M19: the same holds for the "mana value X or less" bound (`dig.MV_X_MARKER`) of a dig's criteria.
    # A dig inside a `bind` (a "where X is ..." clause) had its X rewritten to ``$n`` there, so what still reads "x" is unbound.
    return not any(
        params.get("count") == "x" or reads_dig_x(params.get("criteria"))
        for params in _dig_params(spec.effects)
    )


def _dig_params(effects: Any, kinds: tuple[str, ...] = ("inspect_top_choose", "look_top_select")):
    """The params of every dig effect (``kinds``) in an effect tree, nested ``effects`` lists included."""
    for effect in effects or []:
        kind = effect.type if isinstance(effect, EffectSpec) else effect.get("type")
        params = (effect.params if isinstance(effect, EffectSpec) else effect.get("params")) or {}
        if kind in kinds:
            yield params
        nested = params.get("effects")
        if isinstance(nested, list):
            yield from _dig_params(nested, kinds)


def _that_player_antecedent_ok(spec: AbilitySpec) -> bool:
    """PAR-130: a ``…_that_player_controls`` target is only sound under a
    trigger head that names that player (RULE 603.2's firing event is what
    `targeting.trigger_player_antecedent` reads), or under a "for each
    opponent/player" or after an earlier player/opponent-controlled target.
    Everything else fails closed rather than resolving against the wrong
    player or none."""
    text = spec.raw_text or ""
    context = (
        (_SPELL_CONTEXT[0], _SPELL_CONTEXT[1], text)
        if spec.ability_kind in ("spell_effect", "activated") else None
    )
    if spec.ability_kind == "triggered" and spec.trigger:
        unquoted = re.sub(r'"[^"]*"', '""', text)
        context = (str(spec.trigger.get("event") or ""), spec.trigger.get("filter"), unquoted)
    return _that_player_tree_ok([spec.effects, spec.modes, spec.target], context, text)


#: Numeric payloads a printed "that much" may safely read from a firing
#: event. Keep this parser-side (no ``game/`` import across the boundary).
#: The first increment deliberately admits only event families whose emitted
#: payload is already the exact referenced quantity; sequence-local values
#: such as "counters removed this way" need their own context operand.
_THAT_MUCH_TRIGGER_FIELDS: dict[str, str] = {
    "DAMAGE": "amount",
    "DISCARD": "count",
    "LIFE_GAINED": "amount",
    "LIFE_LOST": "amount",
    "COUNTER": "amount",
    # PAR-321 / RULE 122.6: `COUNTERS_REMOVED` carries the number removed in one batch (Chandra, Fire Artisan).
    "COUNTERS_REMOVED": "amount",
}


def _resolve_that_much_tree(node: Any, field: Optional[str], amount: Optional[dict] = None) -> bool:
    """Resolve the private handler sentinel, or reject an unsafe antecedent."""
    if isinstance(node, EffectSpec):
        return _resolve_that_much_tree(node.params, field, amount)
    if isinstance(node, (list, tuple)):
        return all(_resolve_that_much_tree(item, field, amount) for item in node)
    if not isinstance(node, dict):
        return True
    nested = _nested_trigger_context(node, None, "")
    if nested is not None:
        field, amount = _THAT_MUCH_TRIGGER_FIELDS.get(nested[0]), None
    if node.get("kind") == "trigger_event" and node.get("field") == THAT_MANY_FIELD:
        # PAR-292 M18: a dig's "that many cards" count operand (`catalogue/dig.py`).
        if amount is not None:
            node.clear()
            node.update(amount)
        elif field is None:
            return False
        else:
            node["field"] = field
    if node.get("amount_from_trigger_event") == "that_much":
        if amount is not None:
            node.pop("amount_from_trigger_event")
            node["amount"] = dict(amount)
        elif field is None:
            return False
        else:
            node["amount_from_trigger_event"] = field
    return all(_resolve_that_much_tree(value, field, amount) for value in node.values())


def _that_much_antecedent_ok(spec: AbilitySpec) -> bool:
    event = str((spec.trigger or {}).get("event") or "") if spec.ability_kind == "triggered" else ""
    amount = None
    if spec.ability_kind == "activated":
        cost = spec.cost or {}
        scan = scan_cost_text(str(cost.get("text", "")))
        if cost.get("remove_counters") or any(key in scan.hits for key in ("remove_counters", "remove_any_counters")):
            # RULE 602.2b/601.2h: the activation keeps its own payment snapshot.
            amount = {"kind": "trigger_event", "field": "counters_removed_as_cost"}
    elif spec.ability_kind == "triggered":
        condition = (spec.trigger or {}).get("active_if") or {}
        if condition.get("kind") == "event_this_turn" and condition.get("trigger", {}).get("event") == "SACRIFICE":
            # RULE 608.2h: the referenced count is re-measured when the ability resolves.
            amount = {"kind": "event_count", "trigger": condition["trigger"]}
            if condition.get("scope"):
                amount["scope"] = condition["scope"]
    return _resolve_that_much_tree(
        [spec.effects, spec.modes, spec.target], _THAT_MUCH_TRIGGER_FIELDS.get(event), amount,
    )


def _resolve_event_player_tree(node: Any, event: str, context: tuple[str, Any, str]) -> bool:
    """PAR-132: strip the private ``event_player_events`` marker, or reject its antecedent.

    A handler that reads the firing event's player under a phrase only some heads can satisfy
    ("that spell or ability's controller" under a becomes-the-target head) lists the events whose
    ``player_id`` is that exact player; anywhere else the clause stays unclaimed.
    """
    if isinstance(node, EffectSpec):
        return _resolve_event_player_tree(node.params, event, context)
    if isinstance(node, (list, tuple)):
        return all(_resolve_event_player_tree(item, event, context) for item in node)
    if not isinstance(node, dict):
        return True
    context = _nested_trigger_context(node, context, context[2])
    event = context[0]
    allowed = node.pop(EVENT_PLAYER_EVENTS_KEY, None)
    if allowed is not None and event not in allowed:
        return False
    if (allowed is not None and isinstance(node.get("amount"), dict) and node["amount"].get("of") == "damaged_player"
            and not _that_player_head_ok(*context, allow_prior_target=False)):
        # PAR-284 milestone 23: a count about "they" under a damage head must be the damaged *player* (not a creature).
        return False
    if (allowed is not None and event in {"SPELL_CAST", "DAMAGE", "LAND_PLAYED", "LIFE_LOST", "STEP_BEGIN"}
            and (node.get("player") == {"of": "trigger_player", "as": "self"}
                 or node.get("referent") == "trigger_player"
                 or node.get("controller_ref") == "trigger_player"
                 or node.get("digger") == "event_player")  # PAR-292 M20: "that player exiles cards ..."
            and not _that_player_head_ok(*context, allow_prior_target=False)):
        return False
    return all(_resolve_event_player_tree(value, event, context) for value in node.values())


#: Ability kinds that run off no firing event: a spell's own text and an activated ability.
_EVENTLESS_ABILITY_KINDS = ("spell_effect", "activated")


def _trigger_event_spell_ok(spec: AbilitySpec) -> bool:
    """PAR-298 (RULE 707.10): a top-level "copy that spell" names the spell a *trigger's* event carries. In a spell's own text
    or an activated ability ("counter target spell ... otherwise copy that spell", Odds // Ends) "that spell" is the earlier
    clause's target, which `spell_from_trigger_event` cannot read, so the clause stays unclaimed rather than copying nothing.
    A copy inside a created delayed/turn trigger is nested deeper and keeps its own event."""
    if spec.ability_kind not in _EVENTLESS_ABILITY_KINDS:
        return True
    return not any(
        isinstance(effect, EffectSpec) and effect.type == "copy_spell" and effect.params.get("spell_from_trigger_event")
        for effect in spec.effects or ()
    )


def _event_player_antecedent_ok(spec: AbilitySpec) -> bool:
    event = str((spec.trigger or {}).get("event") or "") if spec.ability_kind == "triggered" else ""
    return _resolve_event_player_tree(
        [spec.effects, spec.modes, spec.target], event,
        (event, (spec.trigger or {}).get("filter"), spec.raw_text or ""),
    )


def _parse_oracle_uncached(card: Any) -> ParseResult:
    """Parse a card's oracle text into `AbilitySpec`s with a coverage verdict.

    Keyword specs come from the keyword catalogue (anchored on Scryfall's
    ``keywords`` array); the remaining lines are normalised, segmented, and run
    through the effect-handler table. A card with no oracle text (a vanilla
    creature) is trivially `MODELED` with no specs.

    A Leveler (RULE 711.4c) or a Class (RULE 717.3) prints a multi-line
    **block** structure ordinary per-line segmentation can't see across —
    each block's body lines only apply while the object's own level/class-
    level counter is in that block's range. `_process_line` is the ordinary
    per-line dispatch this function always used; `_process_leveler_body`/
    `_process_class_body` wrap it to also tag the resulting specs with that
    gating (consumed by `continuous.group_selector_objects` for static specs,
    `effect_binder._trigger_condition` for triggered ones — both via
    `min_level`/`max_level`/`level_counter`).
    """
    provenance = ParserProvenance(version=PARSER_VERSION, source="rule:oracle")
    keyword_specs = parse_keywords(card)

    raw = getattr(card, "oracle_text", "") or ""
    # RULE 123.2: sheets may contain only ticket symbols/stats or no text.
    type_line = (getattr(card, "type_line", "") or "").strip().casefold()
    if _mentions_stickers(raw) or type_line == "stickers":
        # Fail-closed the same way as an ordinary UNMODELED card (the
        # binder never sees these specs' effects — there are none), but
        # tagged distinctly and with no `unclaimed` seeds so this card
        # never shows up in the processing-list backlog (see
        # `NEVER_SUPPORTED`'s docstring above).
        return ParseResult(specs=list(keyword_specs), coverage=NEVER_SUPPORTED)
    raw = _expand_ability_word_reminders(raw)
    if _is_spell(card):
        # RULE 608.2c: on an instant or sorcery an ability-word ("Infusion —", "Addendum —", "Delirium —", "Fateful hour —", "Spell mastery —")
        # paragraph is the same spell ability's next instruction, so "that
        # creature"/"… instead" must see the paragraph before it.
        raw = _SPELL_RIDER_PARAGRAPH_RE.sub(r" \g<rider>", raw)
    normalized = normalize(raw, getattr(card, "name", None), getattr(card, "keywords", None))
    normalized = reordered_fight_text(normalized)
    if _is_spell(card):
        # RULE 614.6: an ability-word paragraph ending in "instead"
        # replaces the preceding spell instruction rather than adding one.
        paragraphs = []
        for line in normalized.splitlines():
            if (paragraphs and "instead" in line and "would" not in line
                    and _RAID_OVERRIDE_RE.fullmatch(line) is None
                    and (line.startswith("if ") or " instead if " in line)):
                previous = segment_line(paragraphs[-1], allow_spell_effect=True, provenance=provenance)
                if previous.spec is not None and previous.spec.ability_kind == "spell_effect":
                    combined = paragraphs[-1] + " " + line
                    candidate = segment_line(combined, allow_spell_effect=True, provenance=provenance)
                    if candidate.claimed:
                        paragraphs[-1] = combined
                        continue
            paragraphs.append(line)
        normalized = "\n".join(paragraphs)
    if not normalized:
        return ParseResult(specs=list(keyword_specs), coverage=MODELED)

    allow_spell_effect = _is_spell(card)
    is_saga = bool(getattr(card, "is_saga", False))
    is_leveler = bool(getattr(card, "is_leveler", False))
    is_class = bool(getattr(card, "is_class", False))
    is_station = bool(getattr(card, "is_station", False))
    effect_specs: list[AbilitySpec] = []
    unclaimed: list[str] = []
    all_claimed = True

    def _process_line(line: str) -> None:
        nonlocal all_claimed
        # PAR-95 / Adamant — Sundering Stroke's rider changes the preceding
        # divided instruction into one full hit per already selected target.
        # It is deliberately one exact form: a general "instead" rewrite
        # would be unsound for target choice and distribution semantics.
        sundering = re.fullmatch(
            r"~ deals (?P<n>\d+) damage divided as you choose among 1, 2, or 3 targets\. "
            r"if at least (?P<threshold>\d+) red mana was spent to cast this spell, instead ~ deals "
            r"(?P<replacement>\d+) damage to each of those permanents and/or players\.?",
            line, re.I,
        )
        if sundering is not None and sundering.group("n") == sundering.group("replacement"):
            effect_specs.append(AbilitySpec("spell_effect", [EffectSpec("damage", {
                "amount": int(sundering.group("n")), "target_kind": "any", "count": 3,
                "count_max": 3, "optional": True, "divided": True,
                "each_target_if_mana_color_spent": {
                    "color": "R", "threshold": int(sundering.group("threshold")),
                },
            })], raw_text=line, parser=provenance))
            return
        # PAR-59 / RULE 702.55: Haunt cards print either the combined ETB +
        # linked-creature-death trigger or the latter alone.  The ordinary
        # ETB half stays a normal battlefield trigger; the death half is a
        # DIES trigger whose wrapper makes `triggers_mixin` scan the exiled
        # haunter linked to that exact dying creature.
        haunt = re.fullmatch(
            r"when ~ enters or the creature it haunts dies,\s*(?P<body>.+)", line, re.I
        )
        haunt_only = re.fullmatch(
            r"when the creature this card haunts dies,\s*(?P<body>.+)", line, re.I
        )
        if haunt is not None or haunt_only is not None:
            body = (haunt or haunt_only).group("body")
            effects = parse_effect_body(body)
            if effects is None:
                all_claimed = False
                unclaimed.append(line)
                return
            if haunt is not None:
                enter = segment_line(
                    "when ~ enters, " + body, allow_spell_effect=allow_spell_effect,
                    provenance=provenance, is_saga=is_saga,
                )
                if not enter.claimed or enter.spec is None:
                    all_claimed = False
                    unclaimed.append(line)
                    return
                effect_specs.append(enter.spec)
            effect_specs.append(AbilitySpec(
                "triggered",
                [EffectSpec("haunt_linked_death", {
                    "effects": [effect.to_dict() for effect in effects],
                })],
                trigger={"event": "DIES"}, raw_text=line, parser=provenance,
            ))
            return
        # PAR-45: an opponent choice and its entry-counter consequence are
        # two independent pre-entry replacements printed on one line.  Split
        # only this fully-known composition; a generic sentence split would
        # incorrectly claim arbitrary unresolved tails.  PAR-336: a creature-type choice composes the same way
        # (Banner of Kinship).
        opponent_entry = re.fullmatch(
            r"(?P<choice>as ~ enters, choose (?:an opponent|a creature type))\.\s*(?P<tail>.+)", line, re.I
        )
        # "Flashback {8}{G}{G}. This spell costs {X} less to cast this way, where X is …" (the Visions cycle): the
        # keyword half is `parse_keywords`'s; the sentence about its own cost is a graveyard-gated cost reduction.
        flashback_discount = FLASHBACK_DISCOUNT_LINE_RE.fullmatch(line)
        if flashback_discount is not None:
            line = flashback_discount.group("discount")
        if opponent_entry is not None:
            choice_seg = segment_line(
                opponent_entry.group("choice"), allow_spell_effect=allow_spell_effect,
                provenance=provenance, is_saga=is_saga,
            )
            if not choice_seg.claimed or choice_seg.spec is None:
                all_claimed = False
                unclaimed.append(line)
                return
            effect_specs.append(choice_seg.spec)
            line = opponent_entry.group("tail")
        # PAR-64 / Raid: these are amount replacements for the immediately
        # preceding damage instruction, not independent damage effects. Both
        # printed orders exist (Firecannon Blast / Arrow Storm). Keep the
        # prior target and attach the override to that same effect.
        raid_override = _RAID_OVERRIDE_RE.fullmatch(line)
        if raid_override is not None and effect_specs:
            previous = effect_specs[-1]
            damages = [effect for effect in previous.effects if effect.type == "damage"]
            if previous.ability_kind == "spell_effect" and len(previous.effects) == len(damages) == 1:
                damages[0].params["amount_if_raid"] = int(raid_override.group("n"))
                if raid_override.group("unpreventable"):
                    damages[0].params["unpreventable"] = True
                return
        unpreventable_rider = _UNPREVENTABLE_RIDER_RE.fullmatch(line)
        if unpreventable_rider is not None and effect_specs:
            previous = effect_specs[-1]
            damages = [effect for effect in previous.effects if effect.type == "damage"]
            condition = _unpreventable_rider_condition(unpreventable_rider.group("cond"))
            if (previous.ability_kind == "spell_effect" and len(damages) == 1 and condition is not None
                    and "unpreventable_if" not in damages[0].params and not damages[0].params.get("unpreventable")):
                damages[0].params["unpreventable_if"] = condition
                if unpreventable_rider.group("uncounterable"):
                    previous.effects.append(EffectSpec("cant_be_countered", {}, condition=condition))
                return
        # PAR-95 / Adamant's two-line forms.  These riders refer to the
        # immediately preceding spell instruction, so append/modify that
        # same AbilitySpec and retain its target-resolution context instead
        # of creating an independent, incorrectly targeted spell effect.
        adamant = re.fullmatch(
            r"if at least (?P<threshold>\d+) (?P<color>white|blue|black|red|green|colorless) mana was spent "
            r"to cast this spell, (?P<body>.+)\.?,?", line, re.I,
        )
        if adamant is not None and effect_specs:
            previous = effect_specs[-1]
            adamant_body = adamant.group("body").strip().rstrip(".").strip()
            condition = {
                "kind": "mana_color_spent_to_cast_at_least",
                "color": {"white": "W", "blue": "U", "black": "B", "red": "R", "green": "G", "colorless": "C"}[
                    adamant.group("color").lower()
                ],
                "amount": int(adamant.group("threshold")),
            }
            # Searing Barrage: a second damage instruction to the controller
            # of the preceding creature target.
            if re.fullmatch(r"~ deals \d+ damage to that creature'?s controller", adamant_body, re.I):
                n = int(re.search(r"\d+", adamant_body).group())
                if previous.ability_kind == "spell_effect":
                    previous.effects.append(EffectSpec("damage", {
                        "amount": n, "recipient_subject": "previous_subject_controller",
                    }, condition=condition))
                    return
            # Slaying Fire: a magnitude replacement, never a second hit.
            override = re.fullmatch(r"it deals (?P<n>\d+) damage instead", adamant_body, re.I)
            if override is not None:
                damages = [effect for effect in previous.effects if effect.type == "damage"]
                if previous.ability_kind == "spell_effect" and len(previous.effects) == len(damages) == 1:
                    damages[0].params["amount_if_mana_color_spent"] = {
                        "color": condition["color"], "threshold": condition["amount"],
                        "amount": int(override.group("n")),
                    }
                    return
            # Outmuscle: its first target remains the referent after the
            # intervening fight has consumed a second target requirement.
            if re.fullmatch(r"the creature you control gains indestructible until end of turn", adamant_body, re.I):
                if previous.ability_kind == "spell_effect" and len(previous.effects) == 2 and previous.effects[-1].type == "fight":
                    previous.effects.append(EffectSpec("pump", {
                        "keywords": ["indestructible"], "target_group_index": 0,
                    }, condition=condition))
                    return
        # MEC-86 / RULE 723.3a: "~ enters prepared." states the permanent
        # gains the prepared designation as it enters — unlike the
        # tapped-entry/counters checks just below, this *is* an effect
        # (`make_prepared`/`BecomePreparedEffect`, already engine-side and
        # effect-spec-driven, not a raw-text battlefield-entry scan), so it
        # synthesizes the equivalent "when ~ enters, it becomes prepared"
        # trigger — the same idiom the Haunt ETB half above uses — rather
        # than teaching `become_prepared` a second, untriggered entry path.
        # `become_prepared`'s own handler already recognizes the synthesized
        # body verbatim ("it becomes prepared").
        enters_prepared = re.fullmatch(
            r"(?:~|this creature|this permanent) enters prepared\.?", line, re.I
        )
        if enters_prepared is not None:
            enter = segment_line(
                "when ~ enters, it becomes prepared", allow_spell_effect=allow_spell_effect,
                provenance=provenance, is_saga=is_saga,
            )
            if not enter.claimed or enter.spec is None:
                all_claimed = False
                unclaimed.append(line)
                return
            effect_specs.append(enter.spec)
            return
        # RULE 614.1 "enters tapped" clauses are covered by the engine's own
        # tapped-entry machinery (`game/card_registry.land_tap_condition`,
        # resolved by `RulesEngine.enter_land_tapped`), not through an effect
        # spec — claim the line without emitting one, the same way a mana
        # ability's "add {g}" is covered-without-spec in the segmenter.
        if tap_clause_condition(line) is not None:
            # A compound tap-land can additionally make a RULE 601.2b
            # characteristic choice as it enters (the Thriving cycle).  The
            # tapped-entry engine consumes the first sentence; continue with
            # the narrowly extracted second one so its enter replacement is
            # bound too.
            choice_tail = tapped_entry_choice_tail(line) or tapped_entry_untap_tail(line)
            if choice_tail is None:
                return
            line = choice_tail
        # RULE 614.1-style "enters with N counters" clauses: same split as
        # tapped-entry above — covered by `game/card_registry.
        # entry_counters` (`RulesEngine`'s battlefield-entry resolution),
        # not an effect spec.
        if entry_counters_condition(line) is not None:
            return
        # RULE 702.33b Kicker's own "{X}" payment restriction ("Spend only
        # colored mana on X. No more than one mana of each color may be
        # spent this way.", PAR-7): same split as the two clauses above —
        # covered by `game/card_registry.kicker_x_mana_restriction`
        # (`GameEngine.can_cast`/`cast_spell`), not an effect spec.
        if kicker_x_mana_restriction_condition(line) is not None:
            return
        # RULE 903.3 "~ can be your commander." — a deck-legality permission
        # with no in-game behavioral effect (see `commander_eligibility_line`'s
        # docstring): claim the line, contribute nothing, same split as the
        # two tapped-entry/counter checks above.
        if commander_eligibility_line(line):
            return
        if deck_any_number_line(line):
            return
        # RULE 103.6a "If this card is in your opening hand, you may begin
        # the game with it on the battlefield." (the Leyline cycle) — a
        # pregame setup permission, not an in-game behavioral effect: same
        # split as the three clauses above, covered by `game/
        # card_registry.opening_hand_battlefield_permission`
        # (`services/game_session.py`'s opening-hand handling), not an
        # effect spec.
        if opening_hand_battlefield_permission_line(line):
            return
        # Gemstone Caverns' conditional/costed/counter-bearing sibling of
        # the clause above, and Buried Ogre's graveyard-destination one —
        # same split, covered by `game/card_registry.
        # pregame_setup_permission` instead.
        if opening_hand_battlefield_conditional_permission_line(line):
            return
        if opening_hand_graveyard_permission_line(line):
            return
        if opening_hand_reveal_permission_line(line) is not None:
            return
        seg: Segment = segment_line(
            line, allow_spell_effect=allow_spell_effect, provenance=provenance, is_saga=is_saga
        )
        if not seg.claimed:
            all_claimed = False
            unclaimed.append(seg.raw)
        elif seg.spec is not None:
            effect_specs.append(seg.spec)
            # One printed line can yield 2+ abilities — see
            # `Segment.extra_specs` (RULE 700.2's compact inline modal).
            effect_specs.extend(seg.extra_specs)

    def _tag_level_gate(
        spec: AbilitySpec, gate: dict[str, Any], default_affects: Optional[str]
    ) -> None:
        if spec.ability_kind == "static":
            for effect in spec.effects:
                if default_affects is not None:
                    effect.params.setdefault("affects", default_affects)
                effect.params.update(gate)
            effect_specs.append(spec)
        elif spec.ability_kind == "triggered":
            spec.trigger = {**(spec.trigger or {}), **gate}
            effect_specs.append(spec)
        else:
            effect_specs.append(spec)

    def _grant_keyword_line_spec(line: str, affects: str, gate: dict[str, Any]) -> AbilitySpec:
        keywords = [k.strip() for k in line.split(",") if k.strip()]
        return AbilitySpec(
            "static",
            effects=[EffectSpec("grant_keyword", {"keywords": keywords, "affects": affects, **gate})],
            raw_text=line,
            parser=provenance,
        )

    def _process_leveler_body(line: str, lo: int, hi: Optional[int]) -> None:
        nonlocal all_claimed
        gate = {"min_level": lo, "max_level": hi}
        pt = PT_LINE_RE.match(line.strip())
        if pt is not None:
            power, toughness = pt.group("power"), pt.group("toughness")
            if power == "*" or toughness == "*":
                # A "*/*" Leveler tier would need a `pt_cda` static (the
                # engine primitive already exists — `game/continuous.py`'s
                # layer-7a pass, shared with e.g. Tarmogoyf) instead of
                # `pt_set`, gated the same `min_level`/`max_level` way. Left
                # unimplemented on purpose, not merely deferred: unlike
                # every other item this module fails closed on, there is no
                # real printed Leveler tier to derive the CDA's actual count
                # selector from (checked against the full ~34k-card Oracle
                # cache — zero matches), so wiring this now would mean
                # *guessing* the selector docs/09's fail-closed discipline
                # exists to prevent. Revisit only if a real card is printed.
                all_claimed = False
                unclaimed.append(line)
                return
            effect_specs.append(AbilitySpec(
                "static",
                effects=[EffectSpec("pt_set", {
                    "power": int(power), "toughness": int(toughness), "affects": "self", **gate,
                })],
                raw_text=line, parser=provenance,
            ))
            return
        seg = segment_line(line, allow_spell_effect=False, provenance=provenance, is_saga=False)
        if not seg.claimed:
            all_claimed = False
            unclaimed.append(seg.raw)
            return
        if seg.keyword_line:
            # A tier-scoped keyword line ("Flying, haste" under LEVEL 7+)
            # becomes a level-gated grant, not an unconditional intrinsic
            # keyword — `parse_keywords`'s Leveler cross-check already
            # excludes these from the always-on set for exactly this reason.
            effect_specs.append(_grant_keyword_line_spec(line, "self", gate))
            return
        if seg.spec is not None:
            _tag_level_gate(seg.spec, gate, default_affects="self")

    def _process_modal_block(
        header: str, or_both: bool, or_more: bool, repeatable: bool, override: Optional[dict[str, Any]], choose: int, mode_bodies: list[str]
    ) -> None:
        nonlocal all_claimed
        # RULE 700.2: a modal spell's own bare header. A permanent's modal
        # *triggered* ability ("When ~ enters, choose one —") is a different
        # shape (the header trails a trigger wrapper) — see
        # `_process_triggered_modal_block` below.
        parsed = _parse_mode_options(mode_bodies)
        if parsed is None:
            all_claimed = False
            unclaimed.append(header)
            unclaimed.extend(f"• {b}" for b in mode_bodies)
            return
        options, descriptions = parsed
        effect_specs.append(AbilitySpec(
            "spell_effect",
            effects=[],
            modes={
                "or_both": or_both,
                "at_least": or_more,
                "repeatable": repeatable,
                "override": override,
                "choose": choose,
                "options": options,
                "descriptions": descriptions,
            },
            raw_text=header,
            parser=provenance,
        ))

    def _process_named_choice_block(
        labels: list[str], bodies: dict[str, str], header: str
    ) -> None:
        # "As ~ enters, choose A or B. • A — <ability> • B — <ability>" (Siege cycle): the choice is
        # an as-enters replacement stamping `GameObject.chosen_mode`; each option's ability stays an
        # ordinary bound ability, live only while its own label is the stored choice.
        nonlocal all_claimed
        gated: list[AbilitySpec] = []
        unclaimed_before = len(unclaimed)
        for label in labels:
            seg = segment_line(
                bodies[label], allow_spell_effect=False, provenance=provenance, is_saga=False
            )
            option_specs = (
                [_named_mode_gated(spec, label) for spec in [seg.spec, *seg.extra_specs]]
                if seg.claimed and not seg.keyword_line and seg.spec is not None else [None]
            )
            if any(spec is None for spec in option_specs):
                all_claimed = False
                unclaimed.append(f"• {label} — {bodies[label]}")
                continue
            gated.extend(option_specs)
        if len(unclaimed) > unclaimed_before:
            unclaimed.insert(unclaimed_before, header)
            return
        effect_specs.append(AbilitySpec(
            "enter_replacement",
            [EffectSpec("choose_named_mode", {"options": [label.title() for label in labels]})],
            raw_text=header, parser=provenance,
        ))
        effect_specs.extend(gated)

    def _process_spree_block(header: str, mode_costs: list[str], mode_bodies: list[str]) -> None:
        nonlocal all_claimed
        # RULE 702.172a: Spree's own block shape — always "choose one or
        # more" (`at_least=True, choose=1`, the same combinatorial offer
        # Farewell's "choose N or more" already drives via `_modal_cast_
        # actions`), but priced per mode rather than once for the whole
        # spell (`mode_costs`, threaded through `AbilitySpec._validate_
        # modes`/`effect_binder._build_mode_entries` into each mode's own
        # `spell_modes[i]["cost"]`, read by `GameEngine._modal_extra_cost`).
        parsed = _parse_mode_options(mode_bodies)
        if parsed is None:
            all_claimed = False
            unclaimed.append(header)
            unclaimed.extend(f"+ {c} — {b}" for c, b in zip(mode_costs, mode_bodies))
            return
        options, descriptions = parsed
        effect_specs.append(AbilitySpec(
            "spell_effect",
            effects=[],
            modes={
                "at_least": True,
                "choose": 1,
                "options": options,
                "descriptions": descriptions,
                "mode_costs": mode_costs,
            },
            raw_text=header,
            parser=provenance,
        ))

    def _process_tiered_block(header: str, mode_costs: list[str], mode_bodies: list[str]) -> None:
        nonlocal all_claimed
        # RULE 702.183: Tiered is the Spree-shaped block with exactly one mode chosen; each mode carries its own
        # additional cost (`modes["tiered"]`, priced by `GameEngine._modal_extra_cost`).
        parsed = _parse_mode_options(mode_bodies)
        if parsed is None:
            all_claimed = False
            unclaimed.append(header)
            unclaimed.extend(f"• {c} — {b}" for c, b in zip(mode_costs, mode_bodies))
            return
        options, descriptions = parsed
        effect_specs.append(AbilitySpec(
            "spell_effect",
            effects=[],
            modes={
                "choose": 1,
                "tiered": True,
                "options": options,
                "descriptions": descriptions,
                "mode_costs": mode_costs,
            },
            raw_text=header,
            parser=provenance,
        ))

    def _process_triggered_modal_block(
        header: str,
        trigger: dict[str, Any],
        or_both: bool,
        or_more: bool,
        repeatable: bool,
        exhausted: Any,
        optional: bool,
        override: Optional[dict[str, Any]],
        choose: int,
        mode_bodies: list[str],
    ) -> None:
        nonlocal all_claimed
        # RULE 700.2 wrapped in a RULE 603.1 trigger — e.g. "When ~ enters
        # the battlefield, choose one — • Mode A. • Mode B.": the chosen
        # mode is picked interactively as the ability is put on the stack
        # (`game/rules_engine.py`'s `trigger_mode` choice), not at cast time
        # like a modal spell. `trigger` is the full dict `segment_line`
        # produced for the wrapper (event may be a list, plus any
        # filter/phase_relation/spell_* keys) — the binder's triggered path
        # already spreads it (`effect_binder` ~L1583).
        # RULE 303.4 / 301.5: a bare "it" in a mode of "whenever equipped creature attacks, choose one" is the host;
        # of "whenever ~ attacks, ..." the source -- the same reading a one-body trigger of that head gets.
        subject = (trigger.get("condition") or {}).get("subject")
        mode_reading = (
            ClauseReading(attached_subject=True) if subject == "attached_permanent"
            else ClauseReading(self_subject=True) if subject == "self" else None
        )
        parsed = _parse_mode_options(mode_bodies, mode_reading)
        if parsed is None:
            all_claimed = False
            unclaimed.append(header)
            unclaimed.extend(f"• {b}" for b in mode_bodies)
            return
        options, descriptions = parsed
        own_effects: list[EffectSpec] = []
        if trigger.get(HAUNT_LINK_TRIGGER_KEY):
            # RULE 702.55: the modal body itself is chosen as the trigger goes on the stack, so the marker carries
            # no effects of its own; it only lets the exiled haunter's linked-death scan find this ability.
            own_effects = [EffectSpec("haunt_linked_death", {"effects": []})]
            trigger = {k: v for k, v in trigger.items() if k != HAUNT_LINK_TRIGGER_KEY}
        effect_specs.append(AbilitySpec(
            "triggered",
            effects=own_effects,
            trigger=trigger,
            modes={
                "or_both": or_both,
                "at_least": or_more,
                "repeatable": repeatable,
                "exhaust_per_turn": exhausted is True,
                **({"exhaust_permanent": True} if exhausted == TRIGGER_MODE_EXHAUST_PERMANENT else {}),
                **({"optional": True} if optional else {}),
                "override": override,
                "choose": choose,
                "options": options,
                "descriptions": descriptions,
            },
            raw_text=header,
            parser=provenance,
        ))

    def _process_activated_modal_block(
        header: str, cost: dict[str, Any], exhaust: Optional[str], mode_bodies: list[str]
    ) -> None:
        nonlocal all_claimed
        # RULE 700.2 + RULE 602.2b: the mode is chosen as the ability is activated, then only the chosen mode's
        # targets are announced (RULE 601.2c). The binder wires this onto `ActivatedAbility.modes` (MEC-43).
        parsed = _parse_mode_options(mode_bodies)
        if parsed is None:
            all_claimed = False
            unclaimed.append(header)
            unclaimed.extend(f"• {b}" for b in mode_bodies)
            return
        options, descriptions = parsed
        effect_specs.append(AbilitySpec(
            "activated",
            effects=[],
            cost=dict(cost),
            modes={
                "choose": 1, "options": options, "descriptions": descriptions,
                **({"exhaust": exhaust} if exhaust else {}),
            },
            raw_text=header,
            parser=provenance,
        ))

    def _process_dice_table_block(
        header: str,
        rows: list[tuple[Optional[int], Optional[int], str]],
    ) -> None:
        """Parse ``header`` as an ordinary ability line, then attach the RULE 706.3a ``outcomes`` table to its
        final ``roll_die`` instruction. Every row body must parse (fail-closed: one unclaimed row leaves the whole
        card UNMODELED), and a row may not announce a target of its own — the roll happens after targets were
        chosen (RULE 601.2c), so only a referent an earlier instruction of the header established is usable."""
        nonlocal all_claimed

        def _fail() -> None:
            nonlocal all_claimed
            all_claimed = False
            unclaimed.append(header)
            unclaimed.extend(f"{lo if lo is not None else ''} | {b}" for lo, _, b in rows)

        seg = segment_line(
            header, allow_spell_effect=allow_spell_effect, provenance=provenance, is_saga=is_saga,
        )
        spec = seg.spec if seg.claimed else None
        if spec is None or not spec.effects or spec.effects[-1].type != "roll_die" or spec.effects[-1].params.get(
                "outcomes"):
            _fail()
            return
        if any(e.type == "add_mana" for row in rows for e in (parse_effect_body(row[2]) or [])):
            # RULE 605.1a/605.3b: a roll that can add mana is a mana ability, which resolves at once without the
            # stack (Jack-in-the-Mox). The table path puts it on the stack, so the card stays unmodeled.
            _fail()
            return
        referent = any(
            any(effect.params.get(key) is not None for key in ("target_kind", "kinds", "target_kinds"))
            or effect.type in ("choose_targets", "exile", "search", "reveal_top")
            for effect in spec.effects[:-1]
        )
        self_referent = spec.ability_kind != "triggered" or (spec.trigger or {}).get("condition") == {"subject": "self"}
        outcomes: list[dict[str, Any]] = []
        roll_again_rows: set[int] = set()
        stripped_rows: list[tuple[Optional[int], Optional[int], str]] = []
        for lo, hi, body in rows:
            again = _DICE_ROLL_AGAIN_TAIL_RE.search(body)
            if again is not None:
                roll_again_rows.add(len(stripped_rows))
                body = body[: again.start()].strip()
            stripped_rows.append((lo, hi, body))
        for index, (lo, hi, body) in enumerate(_expand_of_those_tokens(stripped_rows)):
            # "it" in a row is whatever the header established: a chosen target, else the ability's own source.
            body_specs = parse_effect_body(body) or (
                parse_effect_body(body, reading=ClauseReading(previous_subject=True)) if referent
                else parse_effect_body(body, reading=ClauseReading(self_subject=True)) if self_referent else None
            )
            if body_specs is None or any(_announces_target(s) for s in body_specs):
                _fail()
                return
            row_out: dict[str, Any] = {"effects": [s.to_dict() for s in body_specs]}
            if index in roll_again_rows:
                row_out["roll_again"] = "may"
            if lo is not None:
                row_out["min"] = lo
            if hi is not None:
                row_out["max"] = hi
            outcomes.append(row_out)
        spec.effects[-1].params["outcomes"] = outcomes
        effect_specs.append(spec)

    def _process_reflexive_modal_block(
        header: str, trigger: Optional[dict[str, Any]], cost: str, or_both: bool, or_more: bool,
        repeatable: bool, choose: int, mode_bodies: list[str],
    ) -> None:
        nonlocal all_claimed
        parsed = _parse_mode_options(mode_bodies)
        if parsed is None:
            all_claimed = False
            unclaimed.append(header)
            unclaimed.extend(f"• {body}" for body in mode_bodies)
            return
        options, descriptions = parsed
        modes = {
            "or_both": or_both, "at_least": or_more, "repeatable": repeatable, "choose": choose,
            "options": [[spec.to_dict() for spec in option] for option in options],
            "descriptions": descriptions,
        }
        if cost == _REFLEXIVE_SACRIFICE_IT:
            # The ordinary segmenter already reads "you may sacrifice it. When you do, <effect>" under a group
            # trigger (the `sacrifice_self` of the trigger subject, optional); keep its antecedent and swap the
            # placeholder payoff for the modal reflexive trigger.
            probe = segment_line(
                header[: header.index("when you do")] + "when you do, draw a card.",
                allow_spell_effect=False, provenance=provenance,
            )
            antecedent = probe.spec.effects[:-1] if probe.claimed and probe.spec is not None else []
            if len(antecedent) != 1 or antecedent[0].type != "sacrifice_self" or not probe.spec.optional:
                all_claimed = False
                unclaimed.append(header)
                unclaimed.extend(f"• {body}" for body in mode_bodies)
                return
            effect_specs.append(AbilitySpec(
                "triggered", [*antecedent, EffectSpec("reflexive_trigger", {"then_trigger_modes": modes})],
                trigger=trigger, optional=True, raw_text=header, parser=provenance,
            ))
            return
        payment = EffectSpec("pay_cost_then", {
                "cost": cost,
                "then_trigger_modes": {
                    "or_both": or_both, "at_least": or_more,
                    "repeatable": repeatable, "choose": choose,
                    "options": [[spec.to_dict() for spec in option] for option in options],
                    "descriptions": descriptions,
                },
            })
        effect_specs.append(AbilitySpec(
            "triggered" if trigger is not None else "spell_effect",
            [payment],
            trigger=trigger,
            raw_text=header,
            parser=provenance,
        ))

    def _process_class_body(line: str, level: int) -> None:
        nonlocal all_claimed
        gate = {"min_level": level, "level_counter": "class_level"}
        # RULE 717.4c-adjacent one-shot: "When this Class becomes level N,
        # <effect>." isn't the ordinary "stays active once unlocked" shape
        # every other body line is — checked first since it has its own
        # trigger wrapper the generic per-line dispatch doesn't recognize
        # (`CLASS_BECOMES_LEVEL_RE`'s docstring).
        becomes = CLASS_BECOMES_LEVEL_RE.match(line.strip())
        if becomes is not None:
            n = int(becomes.group("n"))
            if n != level:
                # Printed under a different level's own block than the
                # number it names — not a shape any real card uses; fail
                # closed rather than guess which block "wins".
                all_claimed = False
                unclaimed.append(line)
                return
            body, optional = peel_optional(becomes.group("body"))
            effects = parse_effect_body(body)
            if effects is None:
                all_claimed = False
                unclaimed.append(line)
                return
            spec = AbilitySpec(
                "triggered",
                effects=effects,
                trigger={"event": "CLASS_LEVEL", "chapter": [n]},
                optional=optional,
                raw_text=line,
                parser=provenance,
            )
            _tag_level_gate(spec, gate, default_affects=None)
            return
        seg = segment_line(line, allow_spell_effect=False, provenance=provenance, is_saga=False)
        if not seg.claimed:
            all_claimed = False
            unclaimed.append(seg.raw)
            return
        if seg.spec is not None:
            _tag_level_gate(seg.spec, gate, default_affects=None)

    def _process_station_body(line: str, n: int) -> None:
        nonlocal all_claimed
        # RULE 722.2a: cumulative (>= comparison, not a mutually-exclusive
        # tier range the way Leveler's own `min_level`/`max_level` pair is
        # used) — a Station bracket only ever supplies `min_level`, never
        # `max_level`, so reaching a higher threshold doesn't remove a lower
        # one's grant. Reuses the exact same `min_level`/`level_counter`
        # gate mechanism Leveler/Class already established (`continuous.
        # group_selector_objects`/`effect_binder._trigger_condition`, both
        # already generic over which counter kind `level_counter` names —
        # confirmed by reading both consumers rather than assumed), just
        # pointed at ``"charge"`` counters instead of ``"level"``/
        # ``"class_level"``.
        gate = {"min_level": n, "level_counter": "charge"}
        seg = segment_line(line, allow_spell_effect=False, provenance=provenance, is_saga=False)
        if not seg.claimed:
            all_claimed = False
            unclaimed.append(seg.raw)
            return
        if seg.keyword_line:
            # A bracket-scoped keyword line ("Flying, deathtouch" under
            # "8+ |") becomes a charge-counter-gated grant, the same
            # `_process_leveler_body` shape.
            effect_specs.append(_grant_keyword_line_spec(line, "self", gate))
            return
        if seg.spec is not None:
            _tag_level_gate(seg.spec, gate, default_affects="self")

    if is_leveler:
        preamble, blocks = split_leveler_blocks(normalized)
        for line in preamble:
            level_up = LEVEL_UP_LINE_RE.match(line.strip())
            if level_up is not None:
                # RULE 711.4a: the actual "put a level counter on this,
                # sorcery speed only" mechanic — see `LEVEL_UP_LINE_RE`'s
                # docstring for why this can't just fall through to the
                # generic per-line dispatch.
                effect_specs.append(AbilitySpec(
                    "activated",
                    effects=[EffectSpec("add_counters", {"amount": 1, "kind": "level"})],
                    cost={"text": level_up.group("cost"), "sorcery_speed_only": True},
                    raw_text=line, parser=provenance,
                ))
                continue
            _process_line(line)
        for lo, hi, body_lines in blocks:
            for line in body_lines:
                _process_leveler_body(line, lo, hi)
    elif is_class:
        preamble, blocks = split_class_blocks(normalized)
        for line in preamble:
            _process_line(line)
        for level, cost_text, body_lines in blocks:
            # RULE 717.3/717.4c: "<cost>: Level N" is itself a sorcery-speed
            # activated ability, legal only from the level just below it
            # (`GameEngine._can_activate_class_level`) — the header carries
            # no effect body of its own to segment (the effect is "become
            # this level", `ClassLevelEffect`), unlike an ordinary "<cost>:
            # <effect>" line.
            effect_specs.append(AbilitySpec(
                "activated",
                effects=[EffectSpec("class_level", {"level": level})],
                cost={"text": cost_text, "sorcery_speed_only": True, "class_level": level},
                raw_text=f"{cost_text}: level {level}",
                parser=provenance,
            ))
            for line in body_lines:
                _process_class_body(line, level)
    elif is_station:
        # RULE 702.184a/722: the reminder line's own real activated ability
        # is bound directly off Scryfall's `keywords: ["Station"]` entry by
        # `effect_binder._station_activated_ability` (mirroring Crew/Saddle,
        # PAR-9/MEC-40's own "recognized but inert" fix) — not emitted here.
        # This branch only needs to split the "N+ |" bracket structure
        # (`split_station_blocks`); the bare "station" word `normalize()`
        # leaves behind, and every other bracket-less line (RULE 722.4
        # allows one both before *and* after the brackets — see `catalogue.
        # station`'s module docstring), flow through the ordinary per-line
        # dispatch below unchanged.
        ordinary, blocks = split_station_blocks(normalized)
        for line in ordinary:
            _process_line(line)
        for n, body in blocks:
            _process_station_body(body, n)
        # RULE 722.2b: "and is a creature with base power/toughness [P/T]"
        # — confirmed against all 30 cached Station cards that this never
        # appears as a per-bracket P/T box in `oracle_text` at all (Scryfall
        # drops it entirely); the only surviving trace is the reminder
        # line's own "It's an artifact creature at N+." sentence, read from
        # **raw** text since `normalize` has already erased it by now (see
        # `catalogue.station.station_creature_threshold`'s docstring). The
        # P/T itself comes from `Card.vehicle_power`/`vehicle_toughness`
        # (RULE 208.1's general "noncreature permanent's own printed P/T"
        # slot, already populated for Station the same way MEC-29 populated
        # it for Vehicle/Crew — `services/scryfall_client.py`), the same
        # `type_change` static shape `effect_binder._crew_activated_ability`
        # uses for "becomes an artifact creature", just standing (charge-
        # counter-gated) instead of "until end of turn".
        creature_n = station_creature_threshold(raw)
        if creature_n is not None:
            type_change_params: dict[str, Any] = {
                "add_types": ["creature"], "affects": "self",
                "min_level": creature_n, "level_counter": "charge",
            }
            vehicle_power = getattr(card, "vehicle_power", None)
            vehicle_toughness = getattr(card, "vehicle_toughness", None)
            if vehicle_power is not None:
                type_change_params["power"] = vehicle_power
            if vehicle_toughness is not None:
                type_change_params["toughness"] = vehicle_toughness
            effect_specs.append(AbilitySpec(
                "static",
                effects=[EffectSpec("type_change", type_change_params)],
                raw_text=f"it's an artifact creature at {creature_n}+",
                parser=provenance,
            ))
    else:
        lines = [line for line in normalized.split("\n") if line.strip()]
        i = 0
        while i < len(lines):
            reflexive_modal = _split_reflexive_modal_block(lines, i)
            if reflexive_modal is not None:
                trigger, cost, or_both, or_more, repeatable, choose, mode_bodies, next_i = reflexive_modal
                _process_reflexive_modal_block(
                    lines[i], trigger, cost, or_both, or_more, repeatable, choose, mode_bodies,
                )
                i = next_i
                continue
            spree_block = split_spree_block(lines, i) if allow_spell_effect else None
            if spree_block is not None:
                mode_costs, mode_bodies, next_i = spree_block
                _process_spree_block(lines[i], mode_costs, mode_bodies)
                i = next_i
                continue
            tiered_block = split_tiered_block(lines, i) if allow_spell_effect else None
            if tiered_block is not None:
                mode_costs, mode_bodies, next_i = tiered_block
                _process_tiered_block(lines[i], mode_costs, mode_bodies)
                i = next_i
                continue
            block = split_modal_block(lines, i) if allow_spell_effect else None
            if block is not None:
                or_both, or_more, repeatable, override, choose, mode_bodies, next_i = block
                _process_modal_block(lines[i], or_both, or_more, repeatable, override, choose, mode_bodies)
                i = next_i
                continue
            named_choice = split_named_choice_block(lines, i)
            if named_choice is not None:
                nc_labels, nc_bodies, next_i = named_choice
                _process_named_choice_block(nc_labels, nc_bodies, lines[i])
                i = next_i
                continue
            trig_block = _split_triggered_modal_block(lines, i, provenance)
            if trig_block is not None:
                triggers, or_both, or_more, repeatable, exhausted, optional, override, choose, mode_bodies, next_i = trig_block
                for trigger in triggers:
                    _process_triggered_modal_block(
                        lines[i], trigger, or_both, or_more, repeatable, exhausted, optional, override, choose, mode_bodies
                    )
                i = next_i
                continue
            act_block = _split_activated_modal_block(lines, i, provenance)
            if act_block is not None:
                act_cost, act_exhaust, mode_bodies, next_i = act_block
                _process_activated_modal_block(lines[i], act_cost, act_exhaust, mode_bodies)
                i = next_i
                continue
            dice_table = _split_dice_table_block(lines, i)
            if dice_table is not None:
                dt_header, dt_rows, next_i = dice_table
                _process_dice_table_block(dt_header, dt_rows)
                i = next_i
                continue
            _process_line(lines[i])
            i += 1

    # PAR-30 "Threaten … tails residue" — old two-sentence O-Ring linkage.
    # Modern templating ("exile X until ~ leaves the battlefield.") sets
    # ``remember`` on the exile at parse time; the old cycle prints the
    # return as its own separate "When ~ leaves the battlefield, return the
    # exiled card…" line (`_return_exiled_card` → `return_linked_exile`).
    # That effect reads `GameObject.linked_exile_id`, which only an
    # ``ExileEffect(remember=True)`` populates — so, seeing both halves on
    # one card, stamp ``remember`` onto the companion ETB exile here.
    nodes = list(_effect_nodes(effect_specs))
    def reads_linked_name(value):
        if isinstance(value, AbilitySpec):
            return reads_linked_name(value.effects) or reads_linked_name(value.modes)
        if isinstance(value, EffectSpec):
            return reads_linked_name(value.params) or reads_linked_name(value.condition)
        if isinstance(value, dict):
            return value.get('linked_exile') is True or value.get('name_reference', {}).get('kind') == 'linked_exile' or any(
                reads_linked_name(child) for child in value.values())
        if isinstance(value, list):
            return any(reads_linked_name(child) for child in value)
        return False
    if reads_linked_name(effect_specs) or any(kind in {'linked_exile_permission', 'linked_exile_move'} or
           (kind == 'cast_window_exiled_pool' and params.get('linked')) or
           (kind == 'copy_for_duration' and params.get('template') == 'linked') or
           # RULE 601.2f / 607.2a: a cost modifier counting the card types shared with the cards exiled with ~ reads the link.
           (kind == 'cost_reduction' and params.get('per') == 'card_types_shared_with_linked_exile')
           for kind, params in nodes):
        # A mana line is otherwise handled by the mana subsystem. Its unsupported
        # spend-to-exile rider cannot silently create a linked pool (Forger's Foundry).
        for line in normalized.splitlines():
            if re.search(r"when you spend this mana[^.]+exile", line):
                all_claimed = False
                if line not in unclaimed:
                    unclaimed.append(line)
        # RULE 607.2a: the name reader and its exile-producing ability share
        # exact source/card visits, including composite and library exiles.
        for kind, params in nodes:
            if kind in {'exile', 'exile_top_of_library'} or (kind == 'search' and params.get('destination') == 'exile'):
                params['track_exiled_with'] = True
    if any(kind == "return_all_exiled_with" for kind, _ in nodes):
        for kind, params in nodes:
            if kind in {"exile", "exile_top_of_library", "search"}:
                params["track_exiled_with"] = True
    if any(kind == "return_linked_exile" for kind, _ in nodes):
        for kind, params in nodes:
            if kind == "exile" and not params.get("selector"):
                params["remember"] = True
        # RULE 607.2a / 400.7: hand selections use exact source/card exile
        # visits, since the source may leave before the ETB choice resolves.
        if any(kind == "reveal_hand_choose_discard" and params.get("destination") == "exile"
               for kind, params in nodes):
            for kind, params in nodes:
                if kind == "reveal_hand_choose_discard" and params.get("destination") == "exile":
                    params["track_exiled_with"] = True
                elif kind == "return_linked_exile":
                    params["tracked"] = True

    # Linkage also survives a conditional/composite wrapper around either
    # half (Promise of Tomorrow), rather than depending on a flat body.
    if _EXILED_CARDS_COLORS_MANA_RE.search(normalized):
        for kind, params in nodes:
            if kind == "exile" and str(params.get("target_kind", "")).startswith("any_graveyard"):
                params["remember"] = True

    _link_exile_referents(effect_specs)
    _respell_effect_revealed_referents(effect_specs)
    _respell_cost_sacrificed_pools(effect_specs)
    for spec in effect_specs:
        # RULE 701.23a: "a card named Avarax" is a literal named quality,
        # even though normalization folded the printing's name to "~".
        # Resolve it while that printing is known, before copied abilities
        # or name-changing effects can alter their live source.
        for kind, params in _effect_nodes([spec.effects, spec.modes]):
            if kind == "search" and isinstance(params.get("criteria"), dict) and params["criteria"].get("name") == "~":
                params["criteria"] = {**params["criteria"], "name": str(card.name).split("//")[0].strip()}
        if not _that_player_antecedent_ok(spec):
            all_claimed = False
            unclaimed.append(spec.raw_text)
        if not _that_much_antecedent_ok(spec):
            all_claimed = False
            unclaimed.append(spec.raw_text)
        if not _event_player_antecedent_ok(spec):
            all_claimed = False
            unclaimed.append(spec.raw_text)
        if not _opponents_batch_ok(spec):
            all_claimed = False
            unclaimed.append(spec.raw_text)
        if not _trigger_event_spell_ok(spec):
            all_claimed = False
            unclaimed.append(spec.raw_text)
        if not _action_limit_ok(spec):
            all_claimed = False
            unclaimed.append(spec.raw_text)
        # BUG-92: a subtype-valued param naming no subtype ("Both", "You", "Allie") binds and matches nothing, so the
        # clause is not claimed (§9 rule 3: categorical values come from the vocabulary, never from a captured word).
        if spec_subtype_violations(spec):
            all_claimed = False
            unclaimed.append(spec.raw_text)
        if not _becomes_x_antecedent_ok(spec, card):
            all_claimed = False
            unclaimed.append(spec.raw_text)
        if not _dig_x_ok(spec) or not _amass_x_ok(spec) or not _tap_x_cost_ok(spec) or not _cast_window_ok(spec) \
                or not _spell_mv_antecedent_ok(spec) or not _event_amount_antecedent_ok(spec) or not _spell_name_antecedent_ok(spec) or not _any_counter_referent_ok(spec) or not _trigger_subject_counters_ok(spec) or not _group_reference_ok(spec) or not _iteration_reference_ok(spec) or not _this_way_window_ok(spec) or not _reveal_mana_ability_ok(spec) or not _cost_referents_ok(spec, effect_specs) or not _amassed_army_ok(spec) or not _cast_payment_bounds_ok(spec) or not _referent_bounds_announceable_ok(spec) or not _sacrificed_mv_filter_ok(spec):
            all_claimed = False
            unclaimed.append(spec.raw_text)

    # BUG-1: an attach keyword whose cost the parser could not carry binds no ability (`_keyword_activated_ability` refuses a cost-less
    # equip), so the card would be MODELED with its equip silently missing. Keep the claim and the binder in agreement.
    def _unclaim_keyword_line(kw_spec: AbilitySpec) -> None:
        """BUG-93: a refused keyword leaves its own printed line unclaimed, in the normalized form every other line uses
        (the raw line would list the same clause twice, once per case)."""
        line = normalize(kw_spec.raw_text, getattr(card, "name", None), getattr(card, "keywords", None))
        if line not in unclaimed:
            unclaimed.append(line)

    for kw_spec in keyword_specs:
        kw = kw_spec.keyword or {}
        if spec_subtype_violations(kw_spec):  # BUG-92: "protection from <quality>" nothing can judge claims no protection
            all_claimed = False
            _unclaim_keyword_line(kw_spec)
        # Scryfall lists a DFC's keywords across both faces; only a keyword printed on this face's own text must bind.
        if kw.get("name") in _ATTACH_KEYWORDS and not kw.get("cost") and re.search(
            rf"\b{kw['name']}\b", raw, re.IGNORECASE
        ):
            all_claimed = False
            _unclaim_keyword_line(kw_spec)
        # RULE 702.185a: Warp cannot work without the complete alternative
        # cost. Do not claim an unsupported native cost as a bare keyword.
        if kw.get("name") == "warp" and not kw.get("cost") and re.search(
            r"^warp\b", raw, re.IGNORECASE | re.MULTILINE
        ):
            all_claimed = False
            _unclaim_keyword_line(kw_spec)

    _restore_printed_token_names(effect_specs, raw)
    # ENG-72 M3b: the parser composes with kind names; the finished spec carries each requirement as a frame.
    frame_node([[s.effects, s.modes, s.trigger, s.cost, s.target, s.additional_cost, s.keyword]
                for s in (*keyword_specs, *effect_specs)])
    return ParseResult(
        specs=list(keyword_specs) + effect_specs,
        coverage=MODELED if all_claimed else UNMODELED,
        unclaimed=unclaimed,
    )


def unclaimed_spans(card: Any, result: ParseResult) -> list[UnclaimedSpan]:
    """PAR-175 M5: the minimal blocking part of each unclaimed line of ``result`` (report only).

    Lazy on purpose: it re-segments each failed line minus one part, which costs about 40% on top of a
    full-cache parse, so only reports (`processing_list`, `parser_probe rank`) ask for it. It never changes
    ``result``: the line stays unclaimed and the card `UNMODELED`. Lines are probed with the card's
    spell/saga context, so a Leveler/Class/Station body line may fall back to the whole line.
    """
    provenance = ParserProvenance(version=PARSER_VERSION, source="rule:oracle")
    spell = _is_spell(card)
    saga = bool(getattr(card, "is_saga", False))

    def claims(text: str) -> bool:
        return segment_line(text, allow_spell_effect=spell, provenance=provenance, is_saga=saga).claimed

    return [UnclaimedSpan(line, minimal_unclaimed_span(line, claims)) for line in result.unclaimed]
