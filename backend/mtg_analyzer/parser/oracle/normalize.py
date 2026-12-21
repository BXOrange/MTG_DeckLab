"""Step 1 of the front-end pipeline: normalize oracle text (docs/09).

Reference: docs/concepts/09_ORACLE_EFFECT_PARSER.md ("THE FRONT-END PIPELINE",
step 1 NORMALIZE). Turns a card's printed rules text into a canonical form
the segmenter and handler regexes can match against without each pattern
having to re-handle reminder text, capitalisation, spelled-out numbers, or
the card referring to itself by name.

Pure text→text; **no `game/` imports** (the front-end is the security
boundary — docs/09). Deliberately conservative: it only folds forms that are
unambiguous, so a handler that fails to match falls through to the coverage
gate rather than matching a mis-normalized string.
"""

from __future__ import annotations

import re
from typing import Optional

from .catalogue.keywords import KEYWORDS

#: Reminder text is always fully parenthesised (RULE 207.2) and never nests, so
#: repeatedly peeling the innermost parens removes it without a real grammar.
_REMINDER = re.compile(r"\s*\([^()]*\)")

#: Spelled-out small numbers → digits. Includes twenty (Ersta's Wizard
#: threshold); "a"/"an" stay words (a handler that
#: wants "a card" == "1 card" folds that itself, so we don't corrupt the many
#: non-numeric "a"/"an" occurrences here).
_NUMBER_WORDS: dict[str, str] = {
    "zero": "0", "one": "1", "two": "2", "three": "3", "four": "4",
    "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9",
    "ten": "10", "eleven": "11", "twelve": "12",
    "thirteen": "13", "fourteen": "14", "fifteen": "15", "sixteen": "16",
    "seventeen": "17", "eighteen": "18", "nineteen": "19", "twenty": "20",
}
_NUMBER_WORD_RE = re.compile(
    r"\b(" + "|".join(_NUMBER_WORDS) + r")\b", re.IGNORECASE
)

#: The self-reference placeholder a card's own name folds to, so one handler
#: matches every card ("~ deals 3 damage" regardless of the printed name).
SELF = "~"

#: Type-worded self-references — modern templating writes an ability's own
#: source as "this creature"/"this permanent"/… rather than repeating the
#: printed name (RULE 602/604). Folding them to ``~`` too lets the same
#: handlers that already accept ``~`` cover the "this <type>" phrasing without
#: each regex re-listing every noun (many already list a subset as literal
#: alternatives — this makes the canonicalisation uniform). Deliberately
#: **excludes** references that are *not* the resolving source-permanent:
#: "this spell" (the object on the stack), "this card" (often a zone-scoped
#: reference), "this ability", and the structured card types with their own
#: dedicated parsing ("this Saga"/"this Class"). Runs after lowercasing.
#:
#: "this battle"/"this Siege" (RULE 310) *are* included: unlike a Saga's
#: chapters, a battle's own text has no positional structure a dedicated
#: parse would need, so its clauses are ordinary triggers/effects about the
#: resolving permanent — which is exactly what ``~`` means. Every real
#: battle writes its ETB as "when this Siege enters, …", so without this
#: fold the whole card type is UNMODELED on its first line.
#:
#: "this Spacecraft"/"this Planet" (RULE 702.184/722 Station) are the same
#: shape as battle/Siege above, for the same reason: a Station permanent's
#: bracket-less lines (RULE 722.4 — "When this Spacecraft enters, …",
#: "Whenever this Spacecraft attacks, …", "{cost}: This Spacecraft gets
#: …") are ordinary ETB/attack/pump abilities about the resolving
#: permanent, and the vast majority of cached Station Spacecraft print at
#: least one of them this way — without this fold, almost no Station
#: Spacecraft could ever reach `MODELED` regardless of `catalogue.station`'s
#: own bracket-splitting grammar. "Planet" (the Station land subtype) is
#: included too even though no cached card's *body* text needs it yet (only
#: its own Station reminder clause, already stripped by `normalize`'s
#: generic parenthetical removal before this ever runs) — same reasoning,
#: cheap to cover pre-emptively.
#: "this Case" (RULE 720, PAR-28) is the same shape as battle/Siege above:
#: a Case's clauses ("When this Case enters, …", "To solve — …", "Solved —
#: Sacrifice this Case: …") are ordinary triggers/effects/costs about the
#: resolving permanent, with no positional structure a dedicated parse
#: would need — so ``~`` is exactly right, and every real Case writes its
#: ETB as "When this Case enters, …".
_SELF_REFERENCE_RE = re.compile(
    r"\bthis (?:creature|permanent|artifact|enchantment|land|planeswalker"
    r"|vehicle|equipment|aura|token|battle|siege|spacecraft|planet|case|room)\b"
)


#: PAR-262 (RULE 109.1 / 120.1): "this spell deals N damage to ..." (Set Phasers to . . .) names the spell as the damage
#: source, which is the card itself exactly as "~ deals" does. Only the damage verb folds; "this spell was kicked",
#: "cast this spell" and the other stack-object references keep their wording for their own handlers.
_SPELL_DAMAGE_SOURCE_RE = re.compile(r"\bthis spell (?=deals? \d+ damage\b)")


def _fold_self_reference(text: str) -> str:
    """Fold type-worded self-references ("this creature", …) to ``~``.

    PAR-207: a card whose short name is its type word ("Case of the Filched Falcon" -> "Case") has that word folded
    to ``~`` by `_fold_self_name` first, leaving "this ~"; "this" + the card's own name can only mean the card
    itself, so it folds the same way."""
    return _SPELL_DAMAGE_SOURCE_RE.sub(f"{SELF} ", _SELF_REFERENCE_RE.sub(SELF, text)).replace(f"this {SELF}", SELF)


#: RULE 207.2c "ability words" — italicized labels with no rules meaning of
#: their own, printed as "<Word> — <ability text>" purely for flavor/cross-
#: referencing (unlike a keyword ability, whose label *does* carry meaning).
#: Stripping the label here lets the ordinary trigger/static grammar that
#: follows it recognize the body the same as an unlabeled card would — no
#: bespoke whole-line handler needed per label, the way `segmenter._MAGECRAFT_RE`
#: needs one (its body has a two-verb "cast or copy" shape no ordinary
#: trigger expresses, so stripping alone wouldn't be enough there). A small,
#: deliberately conservative list — only ability words confirmed to precede
#: an otherwise-already-modeled body; safe to extend as more are checked
#: (RULE 207.2c guarantees the label itself never changes what follows).
#: Runs after lowercasing, per-line (``^`` anchored with MULTILINE) since the
#: label only ever opens a line, never appears mid-sentence.
_ABILITY_WORD_RE = re.compile(
    r"^(?:landfall|constellation|battalion|enrage|delirium|veil of time|avoidance"
    # "Threshold — As long as seven or more cards are in your graveyard, …"
    # (Odyssey block) — the label carries no rules meaning of its own
    # (RULE 207.2c); the "as long as …" body it precedes is an ordinary
    # RULE 613.6 conditional static once the label is gone.
    r"|threshold"
    # RULE 702.194c: "Teamwork — `<ability>`." (Sol, Advocate Eternal) —
    # same reasoning as every other row: the label is decorative (RULE
    # 207.2c), the body behind it is an ordinary trigger/static once it's
    # gone. Confirmed safe for this one row too (PAR-68): every cached
    # "Teamwork —" line's body is a plain trigger the ability-word strip
    # alone doesn't need to interpret.
    r"|teamwork|corrupted|chroma|alliance"
    # "Pack tactics — Whenever ~ attacks, if you attacked with creatures with total power 6 or greater this combat, …"
    # (Adventures in the Forgotten Realms): a CR 207.2c ability word, so the label is decorative and the intervening-if
    # trigger behind it is the ordinary "total power N or greater" one.
    r"|pack tactics|choh'a'"
    # "Split — When ~ dies, …" (Ochre Jelly): decorative too; the dash keeps
    # it apart from the keyword "split second".
    r"|split"
    # "Eerie — Whenever an enchantment you control enters and whenever you fully unlock a Room, …" (Duskmourn):
    # decorative (RULE 207.2c); the compound trigger behind it is parsed on its own.
    r"|eerie"
    # RULE 207.2c, the dice-rolling ability words (PAR-147): "Wild Magic Surge — Whenever ~ attacks, roll a d20." and
    # its Baldur's Gate / Commander Legends siblings. Pure labels; the trigger (and results table) behind them is
    # an ordinary one once the label is gone.
    # "Descend 4 — As long as there are four or more permanent cards in your graveyard, …" / "Descend 8 — …"
    # (Lost Caverns of Ixalan): RULE 207.2c label; the numbered form is not a keyword slug Scryfall's list strips.
    r"|descend (?:4|8)"
    r"|dominate monster|psionic spells|wild magic surge|sneak attack|siege monster|cone of cold|focus beam|perfect illumination"
    # "Beacon of Hope — When ~ enters, creatures you control get +1/+1 and gain vigilance until end of turn." (Devoted
    # Paladin): a one-off flavor label (RULE 207.2c) over an ordinary trigger.
    r"|beacon of hope"
    r"|dark (?:one|1)'s own luck)\s*—\s*",
    re.MULTILINE,
)


def _strip_ability_words(text: str) -> str:
    return _ABILITY_WORD_RE.sub("", text)


#: The RULE 207.2c ability-word template ("Word — <effect>") isn't limited
#: to the fixed, evergreen vocabulary `_ABILITY_WORD_RE` enumerates — every
#: new Universes Beyond-flavored set (Final Fantasy, Marvel, Warhammer
#: 40,000, Doctor Who, Fallout, …) mints one-off, card-specific *flavor*
#: labels using the exact same "Name — <effect>" shape ("10,000 Needles —
#: Whenever this creature attacks, it gets +9999/+0 until end of turn.",
#: Jumbo Cactuar) — Scryfall's own keyword-extraction heuristic dutifully
#: lists these in the card's ``keywords`` array right alongside real
#: keywords, even though they carry no rules meaning of their own and will
#: never recur on a second card. A hand-maintained whitelist the way
#: `_ABILITY_WORD_RE` works can't scale to an open-ended, one-off
#: vocabulary — but Scryfall's own per-card ``keywords`` array is exactly
#: the signal needed to strip these safely and generically: if a string in
#: it does **not** match any real, registered RULE 701/702 keyword (checked
#: against `catalogue.keywords.KEYWORDS`, so a genuine flag/parametric
#: keyword's own line is never touched) and it appears verbatim as a
#: line-leading "``<label>`` <dash>" prefix, the label is discarded and the
#: (already fully self-contained) sentence after it is left for ordinary
#: parsing — the same reasoning `_ABILITY_WORD_RE`'s own docstring gives
#: for the evergreen list: RULE 207.2c guarantees a label never changes
#: what follows, so stripping it can only ever help, not hide a real
#: rules distinction. (A registered *keyword ability* that happens to
#: print its own full behaviour inline this way too, e.g. Heroic — "Heroic
#: — Whenever you cast a spell that targets this creature, …" — is safe to
#: strip the same way: the trailing sentence is already the complete
#: templated rule, and `keywords.py`'s own separate keyword-line binding
#: path is what actually recognizes Heroic as a keyword, unaffected since
#: it reads `card.keywords` directly rather than this stripped text.)
def _strip_unregistered_keyword_labels(text: str, keywords: Optional[list[str]]) -> str:
    if not keywords:
        return text

    for kw in keywords:
        kw = (kw or "").strip()
        if not kw:
            continue
        slug = kw.lower().replace(" ", "_").replace("-", "_")
        if slug in KEYWORDS:
            continue
        # A plain hyphen is only an ability-word separator when separated
        # from its label by whitespace.  Scryfall also reports the spurious
        # prefix ``Jump`` alongside the real ``Jump-start`` keyword; allowing
        # ``Jump-`` here used to strip that prefix and leave a phantom
        # unclaimed ``start`` line behind.
        pattern = re.compile(
            r"^" + re.escape(kw.lower()) + r"(?:\s+[—–-]|[—–])\s*", re.MULTILINE
        )
        text = pattern.sub("", text)
    return text


#: RULE 207.2d: chapter flavor words have no rules meaning. Scryfall's
#: plain Oracle text omits italics and often omits these labels from keywords.
#: Recognize only a title-cased label directly after a Saga chapter marker;
#: quoted grants, modal instructions and ordinary effect text stay intact.
_SAGA_FLAVOR_LABEL_RE = re.compile(
    r"^(?P<chapter>[IVX]+(?:, [IVX]+)*\s*[—–]\s*)"
    r"(?P<label>[A-Z][A-Za-z'’!-]*(?: (?:[A-Z][A-Za-z'’-]*|of|the|and|a|an|to|in))*)"
    r"\s+[—–]\s*", re.MULTILINE,
)
_SAGA_INSTRUCTION_HEADS = frozenset({
    'add', 'attach', 'choose', 'copy', 'create', 'destroy', 'discard', 'draw',
    'each', 'exile', 'gain', 'look', 'mill', 'pay', 'put', 'return', 'reveal',
    'sacrifice', 'search', 'shuffle', 'tap', 'target', 'this', 'untap', 'you',
})


def _strip_saga_flavor_labels(text: str) -> str:

    def strip(match: re.Match[str]) -> str:
        label = match['label'].lower()
        slug = label.replace(' ', '_').replace('-', '_')
        if slug in KEYWORDS or label.split()[0] in _SAGA_INSTRUCTION_HEADS:
            return match[0]
        return match['chapter']

    return _SAGA_FLAVOR_LABEL_RE.sub(strip, text)


#: MEC-79 / RULE 701.64b — the Marvel Infinity Stones print their ultimate
#: ability behind an "``∞ —``" marker line, with reminder text "(Once
#: harnessed, its ∞ ability is active.)". The marker *is* the rules device:
#: an ``∞`` ability functions only while the permanent is harnessed. Every
#: printed one is a phase-triggered ability, so rewrite the marker line into
#: an ordinary phase trigger carrying a RULE 603.4 intervening-if — the
#: segmenter's generic phase-trigger `active_if` path (backed by
#: `static_conditions`' ``source_harnessed``) then covers it with no bespoke
#: whole-line handler. Runs after lowercasing; the ``∞`` glyph and em/en/‐
#: dash both survive `_fold_self_reference` untouched.
_INFINITY_ABILITY_RE = re.compile(
    r"^∞\s*[—–-]\s*(?P<lead>at the beginning of [^,\n]+,)\s*(?P<rest>.+)$",
    re.MULTILINE,
)


def _rewrite_infinity_ability(text: str) -> str:
    return _INFINITY_ABILITY_RE.sub(
        lambda m: f"{m.group('lead')} if ~ is harnessed, {m.group('rest')}", text
    )


#: RULE 700.4 — "the term *dies* means 'is put into a graveyard from the
#: battlefield'". An exact definitional synonym, so folding the long
#: (pre-2011) phrasing to the modern one-word verb lets every existing
#: "dies" grammar — `segmenter._SELF_SUBJECT_RE`/`_GROUP_SUBJECT_RE`/
#: `_ATTACHED_SUBJECT_RE`, the tribal subject shapes, the quoted-grant
#: recursion — cover it with no new recognition at all (Rancor/Launch/
#: Aspect of Mongoose's "When this Aura is put into a graveyard from the
#: battlefield, return it to its owner's hand.", Ashiok's Reaper's
#: "Whenever an enchantment you control is put into a graveyard from the
#: battlefield, …").
#:
#: Deliberately **not** folded: "is put into **your** graveyard from the
#: battlefield" (Angelic Renewal). That names a specific player's
#: graveyard rather than "a graveyard", which "dies" doesn't express — a
#: genuinely narrower condition, so it stays unclaimed (fail-closed)
#: instead of being widened by a rewrite. Same for the plural "are put
#: into a graveyard" (a mass/batched shape with no "die" grammar behind
#: it). Runs after lowercasing.
#:
#: PAR-235: "a player's graveyard" and "any graveyard" are the same unscoped destination ("a graveyard", RULE 400.3:
#: a card goes to its *owner's* graveyard), and "from play" is the pre-2011 spelling of "from the battlefield"
#: (Magic 2011 rules update) -- so "is put into any graveyard from play" is "dies" as well. The owner-scoped
#: "your" / "an opponent's" spellings stay in the trigger-head grammar (`object_trigger_head`).
_DIES_LONG_FORM_RE = re.compile(
    r"\bis put into (?:a|any|a player's|its owner's) graveyard from (?:the battlefield|play)\b"
)


def _fold_dies_long_form(text: str) -> str:
    """RULE 700.4: fold "is put into a graveyard from the battlefield" → "dies"."""
    return _DIES_LONG_FORM_RE.sub("dies", text)


#: PAR-148: a card with several printed names is one object whose self-reference takes the plural verb
#: ("Whenever Raph & Mikey **attack**", "Whenever Aang and Katara **enter or attack**"). The rules text is the
#: same ability as its singular form, so a trigger head's bare verbs are folded to the third person the
#: grammar reads. Only a trigger head ("whenever/when ~ <verb>") is touched — a bare "~ attack" never occurs
#: in any other position, and an unlisted verb stays unclaimed rather than guessed.
_PLURAL_SELF_VERBS = {
    "attack": "attacks", "block": "blocks", "enter": "enters", "die": "dies", "deal": "deals",
    "become": "becomes", "leave": "leaves",
}
_PLURAL_SELF_HEAD_RE = re.compile(
    r"\b(?P<lead>whenever|when) ~ (?P<verbs>(?:attack|block|enter|die|deal|become|leave)"
    r"(?: or (?:attack|block|enter|die|deal|become|leave))*)\b"
)


#: PAR-311: the same plural-name verb in a static/replacement clause ("The Belligerent and Useless Island enter the
#: battlefield tapped"). A single ``~`` is never followed by a bare plural "enter the battlefield", so it only occurs
#: for a multi-part name.
_PLURAL_SELF_ENTER_RE = re.compile(r"(?<![\w~])~ enter (?=the battlefield\b)")


def _fold_plural_self_verbs(text: str) -> str:
    text = _PLURAL_SELF_ENTER_RE.sub("~ enters ", text)
    return _PLURAL_SELF_HEAD_RE.sub(
        lambda m: f"{m.group('lead')} ~ " + re.sub(
            r"[a-z]+", lambda w: _PLURAL_SELF_VERBS.get(w.group(0), w.group(0)), m.group("verbs"),
        ),
        text,
    )


#: A sentence-*leading* "Until end of turn, <body>." (Triumph of the Hordes:
#: "Until end of turn, creatures you control get +1/+1 and gain trample and
#: infect.") means exactly the same thing as the far more common trailing
#: "<body> until end of turn." every handler's grammar already expects —
#: folding the former into the latter lets one grammar cover both spellings
#: instead of duplicating every trailing-duration handler for a leading
#: variant. Deliberately restricted to a *single-sentence* line (``body`` may
#: contain no further period) rather than "everything up to the first
#: period": a line like Bail Out's "Until end of turn, target creature you
#: control gains "when ~ dies, ... its owner's control. It deals 1 damage to
#: each opponent."" has its first period *inside* a quoted granted ability,
#: so a naive "up to the first period" cut would relocate the duration to
#: the middle of that quote instead of the sentence's real end. Runs after
#: lowercasing, per-line since the duration only ever opens a line (never
#: appears mid-sentence).
#: A leading "Until end of turn, whenever …" is not a duration on an effect but the
#: lifetime of a triggered ability the spell creates (RULE 603.7a, PAR-124) — folding it
#: to the tail would turn it into an ordinary trigger, so it is left leading for
#: `segmenter._TURN_TRIGGER_RE`.
#: PAR-342 (Arlinn Kord): a loyalty-cost prefix ("+1: Until end of turn, ...") does not stop the fold; the cost stays in front.
#: PAR-342 (Manor Gargoyle): so does a mana / tap cost prefix ("{1}: Until end of turn, ~ loses defender and gains flying.").
#: PAR-342: the same fold applies to a later sentence of a multi-sentence line when that sentence is a plain pump or grant of
#: "creatures you control" (Heroic Reinforcements: "Create two ... tokens. Until end of turn, creatures you control get +1/+1
#: and gain haste."), recognised by the preceding sentence end. Any other later "Until end of turn, ..." sentence (a mana
#: or play permission, a replacement) keeps its own reading.
_LEADING_UNTIL_EOT_RE = re.compile(
    r"^(?P<loyalty>[+\-\u2212]?\d+: |(?:\{[^}\n]+\}(?:, )?)+: )?until end of turn, (?!(?:whenever|when) )(?P<body>[^.\n]+)\.$"
    r'|(?<=\. )until end of turn, (?P<later>creatures you control (?:get|gain) [^.\n"]+)\.$',
    re.MULTILINE,
)


#: A mana / tap cost prefix whose body counts something ("{2}: Until end of turn, equipped creature gets +X/+0, where X is ...",
#: "..., for each ...", "... as though ...", "... becomes a 4/4 ...") keeps its leading duration: the "where X", "for each" and permission rows read it there.
_COUNTED_BODY_RE = re.compile(r", where |\bfor each\b|\bas though\b|\bbecomes?\b")


def _fold_leading_until_end_of_turn(text: str) -> str:
    def fold(m: "re.Match[str]") -> str:
        prefix = m.group("loyalty") or ""
        if prefix.startswith("{") and m.group("body") and _COUNTED_BODY_RE.search(m.group("body")):
            return m.group(0)
        return f"{prefix}{m.group('body') or m.group('later')} until end of turn."

    return _LEADING_UNTIL_EOT_RE.sub(fold, text)


def strip_reminder_text(text: str) -> str:
    """Remove all parenthesised reminder text (RULE 207.2), innermost-first."""
    prev = None
    while prev != text:
        prev = text
        text = _REMINDER.sub("", text)
    return text


#: RULE 201.5 / 201.2: inside a quoted ability, "named <the printing card's name>" (Rekindling Phoenix's token, Sound
#: the Call's Wolf) names the *creating card* as a fixed string, while a bare ``~`` in the same quotes (``sacrifice ~``)
#: is the object that owns the ability. Folding both to ``~`` would make the name read as the token's own, so the name
#: is kept as a literal marker the handlers read as data (`NAMED_LITERAL_MARKER`); only the marker's body is the
#: lowercased name. A name outside the safe character set simply fails to parse (no handler reads it).
NAMED_LITERAL_OPEN = "<<"
NAMED_LITERAL_CLOSE = ">>"
_QUOTED_SEGMENT_RE = re.compile(r'"[^"\n]*"')
_NAMED_LITERAL_DISPLAY_RE = re.compile(re.escape(NAMED_LITERAL_OPEN) + r"([^<>]*)" + re.escape(NAMED_LITERAL_CLOSE))


def display_named_literals(value):
    """Return ``value`` with every ``<<name>>`` literal shown as plain ``name`` (the player-facing form).

    The marker is internal: token rules text keeps it so the ability re-parses, but no player-visible string may
    carry it. Applied at the session boundary (wire view and legal actions) to every string, recursively; strings
    without a marker, and non-strings, come back unchanged, and the engine's own state is never modified."""
    if isinstance(value, str):
        return _NAMED_LITERAL_DISPLAY_RE.sub(r"\1", value) if NAMED_LITERAL_OPEN in value else value
    if isinstance(value, dict):
        return {key: display_named_literals(item) for key, item in value.items()}
    if isinstance(value, list):
        return [display_named_literals(item) for item in value]
    if isinstance(value, tuple):
        return tuple(display_named_literals(item) for item in value)
    return value




def _keep_quoted_named_literal(text: str, name: Optional[str]) -> str:
    """Rewrite ``named <this card's name>`` inside quotes to ``named <<lowercased name>>`` (see above)."""
    if not name or '"' not in text:
        return text
    faces = {name.strip()} | {part.strip() for part in name.split("//")}
    faces.discard("")
    pattern = re.compile(
        r"\bnamed (" + "|".join(re.escape(f) for f in sorted(faces, key=len, reverse=True)) + r")(?![\w'-])",
        re.IGNORECASE,
    )

    def _quoted(match: "re.Match[str]") -> str:
        return pattern.sub(
            lambda m: f"named {NAMED_LITERAL_OPEN}{m.group(1).lower()}{NAMED_LITERAL_CLOSE}", match.group(0))

    return _QUOTED_SEGMENT_RE.sub(_quoted, text)


#: Military/academic rank words a legendary prints before its given name and
#: then drops the given name for ("Captain Kirk" for "Captain James T. Kirk",
#: "Dr. McCoy" for `Dr. Leonard "Bones" McCoy`). Only used to build the
#: anchored "<rank> <surname>" form from the card's own name; a bare rank word
#: is never folded, so a creature type or another character never matches.
SELF_NAME_RANK_WORDS = frozenset({
    "Captain", "Commander", "Lieutenant", "Ensign", "Dr.", "Admiral", "Commodore", "Major", "Colonel", "General",
    "Sergeant", "Professor"})

#: A rank + given name(s) + surname needs at least this many words, otherwise
#: "General Tazri"-style two-word names would fold their surname redundantly.
RANK_SURNAME_MIN_WORDS = 3


def _rank_surname_form(name: str) -> Optional[str]:
    """RULE 201.5: the "<rank> <surname>" short form of a ranked legendary's own name, or None.

    Taken from the text before the first comma ("Ensign Harry Kim, Operations" -> "Ensign Kim"); a quoted nickname
    stays inside the skipped middle words. Anchored to this card's own rank and last word."""
    words = name.split(",")[0].split("//")[0].split()
    if len(words) < RANK_SURNAME_MIN_WORDS or words[0] not in SELF_NAME_RANK_WORDS:
        return None
    return f"{words[0]} {words[-1]}"


#: PAR-311: a printed name that ends in punctuation ("Kill! Maim! Burn!", "M.O.D.O.K.", "Fear, Fire, Foes!") has no ``\b``
#: after its last character, so the plain word-boundary fold missed every self-reference to it. The boundary is
#: therefore built from the name's own edge characters: ``\b`` only where the edge is a word character, otherwise a
#: lookaround that refuses to continue into another word character.
def _name_form_re(form: str) -> "re.Pattern[str]":
    lead = r"\b" if re.match(r"\w", form[0]) else r"(?<!\w)"
    tail = r"\b" if re.match(r"\w", form[-1]) else r"(?!\w)"
    return re.compile(lead + re.escape(form) + tail)


#: PAR-311 / RULE 201.4: a name that is also a rules verb ("Regenerate", "Destroy the Evidence" -> "Destroy") is only the
#: card where it denotes the object. "<verb> target ..." is the instruction itself, and a name occupying a whole line
#: ("Storm" in "Storm of Memories" once the reminder is stripped) is the keyword, never a self-reference: a line of
#: just ``~`` is not rules text, and "~ target" is not a clause any card prints.
_NAME_IS_VERB_AFTER = re.compile(r"\s+target\b")


def _alone_on_line(text: str, match: "re.Match[str]") -> bool:
    before = text[: match.start()].rpartition("\n")[2]
    after = text[match.end():].partition("\n")[0]
    return not before.strip() and not after.strip()


def _fold_name_match(text: str, match: "re.Match[str]") -> str:
    if _NAME_IS_VERB_AFTER.match(text[match.end():]):
        return match.group(0)
    return SELF


def _fold_self_name(text: str, name: Optional[str]) -> str:
    """Replace the card's own name (and its short/front-face form) with `SELF`.

    A card refers to itself by full name in oracle text; folding it to ``~``
    (the same token real cards use) lets one handler match any card. The
    front face before a comma or ``//`` is also folded, since cards self-refer
    by first name ("Nissa" for "Nissa, Who Shakes the World").

    An MTG Arena "Alchemy" rebalance is named with Scryfall's own ``"A-"``
    prefix (``"A-Thran Portal"``), but its oracle text keeps self-referring
    by the un-prefixed base name (PAR-4 — "As A-Thran Portal enters, choose
    a basic land type. **Thran Portal** is the chosen type…") — every form
    above gets an ``"A-"``-stripped sibling too, so the un-prefixed spelling
    folds to ``~`` right alongside the printed one.
    """
    if not name:
        return text
    forms = {name}
    forms.add(name.split("//")[0].strip())
    forms.add(name.split(",")[0].strip())
    rank_form = _rank_surname_form(name)  # PAR-260
    if rank_form:
        forms.add(rank_form)
    for form in list(forms):
        if form.startswith("A-") and len(form) > 2 and form[2].isalpha():
            forms.add(form[2:])
    for form in sorted(forms, key=len, reverse=True):  # longest first
        if form:
            text = _name_form_re(form).sub(lambda m: _fold_name_match(text, m), text)
    text = _fold_given_name_prefix(text, name)
    text = _fold_first_name_trigger_subject(text, name)
    return text


#: PAR-286, RULE 201.4: a comma-less two-word legendary ("Elanor Gardner", "Hurska Sweet-Tooth") names itself by its first
#: name where it is the subject of a trigger head. Only that position folds: the printed word is a given name, but a first
#: name can equal a creature type or a common word elsewhere in the text, and a trigger head is where the card can only
#: mean itself. Matched case-sensitively against the printed text ("When Elanor enters").
_FIRST_NAME_TRIGGER_VERBS = (
    "enters", "attacks", "dies", "blocks", "becomes", "deals", "is dealt", "leaves", "is turned face up", "transforms",
    "mutates", "is put", "enters or attacks",
)
_FIRST_NAME_TRIGGER_TAIL = r"(?=\s+(?:" + "|".join(re.escape(v) for v in _FIRST_NAME_TRIGGER_VERBS) + r")\b)"


def _fold_first_name_trigger_subject(text: str, name: str) -> str:
    first = name.split(",")[0].split("//")[0].strip()
    words = first.split()
    if "," in name or len(words) < 2 or not words[0].isalpha() or not words[0][0].isupper():
        return text
    pattern = re.compile(r"\b((?:When|Whenever|when|whenever) )" + re.escape(words[0]) + _FIRST_NAME_TRIGGER_TAIL)
    text = pattern.sub(lambda m: m.group(1) + SELF, text)
    # PAR-300: "put a +1/+1 counter on Legolas." -- a clause-final counter recipient can only be the card too.
    recipient = re.compile(r"\b([Cc]ounters? on )" + re.escape(words[0]) + r"(?=[.,;]|$)", re.MULTILINE)
    text = recipient.sub(lambda m: m.group(1) + SELF, text)
    # "Legolas can't be blocked …" / "During your turn, Zurgo has indestructible": the singular verb after a
    # line-opening name marks the card; read as a subtype ("Legola") it would silently restrict other creatures.
    subject = re.compile(
        r"^((?:[Dd]uring your turn, )?)" + re.escape(words[0]) + r"(?= (?:can't|has|attacks|gets|can|doesn't) )",
        re.MULTILINE,
    )
    return subject.sub(lambda m: m.group(1) + SELF, text)


#: A given-name-prefix occurrence *not* to fold: preceded by a tribal/scope
#: word ("another Cleric you control", "each Knight", "enchanted Angel") or
#: followed by a type tell (" creature token", " you control") — there it
#: reads as a creature-type filter that happens to share the card's given
#: name, not a self-reference. (RULE 201.4 — the card names itself, not its
#: type.) Kept deliberately small; the unconditional forms above already
#: cover every unambiguous self-reference.
_PREFIX_TYPE_BEFORE = re.compile(
    r"(?:another|other|each|target|enchanted|equipped|a|an|all|gains?|has|have|"
    r"with|grants?|lose|loses)\s+$",
    re.IGNORECASE,
)
_PREFIX_TYPE_AFTER = re.compile(
    r"^\s+(?:creature|you control|token|cards?\b|spells?\b|until end of turn|"
    # A *different* comma-less "<word> the/of <rest>" title continuing right
    # after the match (Tuktuk the Explorer creating "Tuktuk the **Returned**",
    # a differently-named token) — by the time this runs, the card's own
    # complete name was already folded to ``~`` by `_fold_self_name`'s main
    # pass, so any surviving "<prefix> the/of …" here is always someone
    # *else's* title, never a second mention of this card's own.
    r"the \S|of \S)",
    re.IGNORECASE,
)


def _fold_given_name_prefix(text: str, name: str) -> str:
    """Fold a comma-less legendary's **given name** — the single word before
    " of " in "Kaalia of the Vast", or before " the " in "Fíli the
    Pathfinder"/"Óin the Brave" (PAR-51's Hobbit-Dwarves cluster, self-
    referring by first name same as any other comma-less title) — to ``~``
    where it's a genuine self-reference. Context-gated
    (`_PREFIX_TYPE_BEFORE`/`_PREFIX_TYPE_AFTER`) so a name that doubles as a
    creature type ("Cleric of Life's Bond" → "another **Cleric** you
    control", "Knight of the New Coalition" → "a … **Knight** creature
    token") keeps its type reading, and matched **case-sensitively** against
    the not-yet-lowercased text (unlike every other fold in this module) so
    a common word that happens to share a name's spelling — "turn" inside
    "until end of turn" for "Turn the Tide", "start" inside "Jump-start" for
    "Start the TARDIS" — is left alone: a genuine self-reference is always
    printed capitalized, a mid-sentence common word never is. " of " is
    tried first (unchanged behaviour when a name has both, though no real
    card does)."""
    first = name.split(",")[0].strip()
    if " of " in first:
        prefix = first.split(" of ")[0].strip()
    elif " the " in first:
        prefix = first.split(" the ")[0].strip()
    elif " Ibn-" in first:
        # PAR-153: a comma-less patronymic ("Altaïr Ibn-La'Ahad") self-refers by the given name too.
        prefix = first.split(" Ibn-")[0].strip()
    else:
        return text
    if not prefix:
        return text
    # RULE 201.4: a multi-word given name ("General Kudro" for "General Kudro of Drannith") self-refers the same way; the
    # match stays case-sensitive and context-gated below, so only a printed capitalised self-reference folds.
    pat = re.compile(r"\b" + re.escape(prefix) + r"\b")

    def _sub(m: "re.Match[str]") -> str:
        if _PREFIX_TYPE_BEFORE.search(text[: m.start()]):
            return m.group(0)
        if _PREFIX_TYPE_AFTER.match(text[m.end():]):
            return m.group(0)
        if _NAME_IS_VERB_AFTER.match(text[m.end():]) or _alone_on_line(text, m):
            return m.group(0)  # PAR-311: "Destroy target land", a bare "Storm" keyword line
        return SELF

    # Runs inside `_fold_self_name`, before `normalize` lowercases — `pat`
    # relies on that printed case to stay case-sensitive (see the
    # docstring's "turn"/"start" collision note).
    return pat.sub(_sub, text)


#: PAR-318 / PAR-311 / RULE 201.4, 608.2c: a Universes Beyond character card refers to itself by a gendered pronoun
#: ("Whenever ~ attacks, he gets +1/+0", "put a +1/+1 counter on him", "~ enters with a counter on her", "return him to his
#: owner's hand"). Every handler reads the neuter "it/its/itself", so the pronoun is folded to that -- but only on a line
#: that already names the card itself (`SELF`) and never where the pronoun can name a player: the pre-2011 "he or she" /
#: "his or her" spelling (RULE 102 players, not the card) keeps the whole line untouched (modern oracle writes
#: "they" for a player, so a bare "he/she" is always a character).
_GENDERED_AMBIGUOUS_LINE_RE = re.compile(
    r"\b(?:he or she|his or her|him or her|himself or herself|she or he|her or his|her or him)\b"
)
_GENDERED_SUBJECT_RE = re.compile(r"\b(?:he|she)(?:'s)?\b")
_GENDERED_REFLEXIVE_RE = re.compile(r"\b(?:himself|herself)\b")
#: "her" is ambiguous between the object ("put a counter on her") and the possessive ("her additional cost"); it is the
#: object only before the end of the clause or a word that cannot start a noun phrase, otherwise it is possessive.
_GENDERED_HER_OBJECT_END = (
    r"(?=\s*(?:$|[.,;:)\"—]|(?:to|from|on|onto|into|in|with|and|then|until|for|at|this|if|unless|or|as|by|that|before|"
    r"after|instead|where|deals?|gains?|gets?|loses?|has|have)\b))"
)
_GENDERED_OBJECT_RE = re.compile(r"\b(?:him|her" + _GENDERED_HER_OBJECT_END + r")\b")
_GENDERED_POSSESSIVE_RE = re.compile(r"\b(?:his|her)\b")


def _fold_gendered_self_pronouns(text: str) -> str:
    def fold_line(line: str) -> str:
        if SELF not in line or _GENDERED_AMBIGUOUS_LINE_RE.search(line):
            return line
        line = _GENDERED_SUBJECT_RE.sub(lambda m: "it's" if m.group(0).endswith("'s") else "it", line)
        line = _GENDERED_REFLEXIVE_RE.sub("itself", line)
        line = _GENDERED_OBJECT_RE.sub("it", line)
        return _GENDERED_POSSESSIVE_RE.sub("its", line)

    return "\n".join(fold_line(line) for line in text.split("\n"))


#: PAR-291 M4 (RULE 101.4, 608.2c): "Whenever ~ deals combat damage to a player, you and that player each draw that many
#: cards" (Diviner Spirit, Xyris) is the two single-player draws it abbreviates; "that player" is the damaged player, so only
#: a damage head names it (Yume's "that player" is the assisting player, which no row reads). The draws do not depend on
#: each other, so the order is immaterial.
_SHARED_DAMAGE_DRAW_RE = re.compile(
    r"(?P<head>(?:whenever|when) [^,.\n]*\bdeals (?:combat )?damage to [^,.\n]*, )"
    r"you and that player each draw (?P<amount>a card|\d+ cards|that many cards)(?=[.\n]|$)"
)


def _fold_shared_damage_draw(text: str) -> str:
    return _SHARED_DAMAGE_DRAW_RE.sub(
        lambda m: f"{m.group('head')}you draw {m.group('amount')}. that player draws {m.group('amount')}", text,
    )


#: PAR-291 M5: "each opponent exiles cards ... until that player has exiled cards with total mana value N or greater"
#: (Tasha's Hideous Laughter) -- "that player" is the opponent the dig is currently running for, the same person "they"
#: names in the sibling printing (Dream Harvest), so it reads as "they" instead of waiting for a firing event.
_EACH_OPPONENT_DIG_THAT_PLAYER_RE = re.compile(
    r"(?P<head>each opponent exiles cards from the top of their library until )that player has exiled"
)


def _fold_each_opponent_dig_that_player(text: str) -> str:
    return _EACH_OPPONENT_DIG_THAT_PLAYER_RE.sub(lambda m: f"{m.group('head')}they have exiled", text)


#: PAR-300 / RULE 105.2: "a spell that's white, blue, black, or red" (Quirion Dryad) is "a white, blue, black, or red
#: spell". Folded before the trigger head is split off, because the relative clause's commas would end the head early.
_SPELL_COLOR_LIST_RE = re.compile(
    r"\ba spell that's (?P<colors>(?:white|blue|black|red|green), (?:(?:white|blue|black|red|green), )*or "
    r"(?:white|blue|black|red|green))\b"
)


def _fold_spell_color_list(text: str) -> str:
    return _SPELL_COLOR_LIST_RE.sub(lambda m: f"a {m.group('colors')} spell", text)


#: PAR-342 / RULE 611.2a: "it and Zombies you control gain deathtouch until end of turn" (Wand of Orcus) is two grants that
#: share one duration -- the triggering object, then the named group. Split so each half reads through its own row.
_IT_AND_GROUP_GAIN_RE = re.compile(
    r"\bit and (?P<group>[a-z]+ you control) gain (?P<keywords>[a-z]+(?:(?:, | and |, and )[a-z]+)*) until end of turn"
)


def _fold_it_and_group_gain(text: str) -> str:
    return _IT_AND_GROUP_GAIN_RE.sub(
        lambda m: f"it gains {m.group('keywords')} until end of turn. "
                  f"{m.group('group')} gain {m.group('keywords')} until end of turn", text,
    )


#: PAR-342 / RULE 303.4 / 301.5: "Equipped creature gets +1/+1. As long as it's legendary, it gets an additional +2/+2."
#: (Tenza) -- the later sentence's "it" is the equipment's host, so it reads as the host's own condition.
_ATTACHED_HOST_RE = re.compile(r"(?:^|\. |\n)(?P<host>equipped|enchanted) (?:creature|permanent|land)\b")
_ATTACHED_IT_CONDITION_RE = re.compile(r"(?<![a-z])as long as it(?:'s| is) (?P<what>[a-z]+), it ")


def _fold_attached_it_condition(text: str) -> str:
    host = _ATTACHED_HOST_RE.search(text)
    if host is None:
        return text
    folded = _ATTACHED_IT_CONDITION_RE.sub(
        lambda m: f"as long as {host.group('host')} creature is {m.group('what')}, it " if m.start() > host.end() else m.group(0),
        text,
    )
    # Each conditional sentence is its own static ability (RULE 604.1), so it gets its own line.
    return re.sub(r"\. (?=as long as (?:equipped|enchanted) creature is [a-z]+, it )", ".\n", folded)


#: PAR-342 / RULE 614.1c: "~ enters tapped and with 3 coin counters on it." (Noble's Purse) is two replacement
#: effects of the same entry, written as the two sentences the rows already read.
_ENTERS_TAPPED_AND_WITH_RE = re.compile(
    r"(?<![\w~])(?P<subject>~|this [a-z]+) enters(?: the battlefield)? tapped and with (?P<tail>[^.\n]+)"
)


def _fold_enters_tapped_and_with(text: str) -> str:
    return _ENTERS_TAPPED_AND_WITH_RE.sub(
        lambda m: f"{m.group('subject')} enters tapped\n{m.group('subject')} enters with {m.group('tail')}", text,
    )


def normalize(text: str, name: Optional[str] = None, keywords: Optional[list[str]] = None) -> str:
    """Canonicalise ``text`` for the segmenter and handler table (docs/09).

    Strips reminder text, folds the card's own ``name`` to ``~``, lowercases,
    folds spelled-out numbers to digits, folds RULE 700.4's long "is put into
    a graveyard from the battlefield" phrasing to "dies", and collapses runs
    of spaces/tabs — while **preserving newlines**, which separate a card's
    distinct abilities and drive segmentation.

    ``keywords`` — the card's own raw Scryfall ``keywords`` array, optional
    and unused unless passed — feeds `_strip_unregistered_keyword_labels`,
    stripping any one-off "Name — <effect>" flavor label alongside the
    fixed evergreen ability-word list.
    """
    text = strip_reminder_text(text or "")
    text = _strip_saga_flavor_labels(text)
    text = _keep_quoted_named_literal(text, name)
    text = _fold_self_name(text, name)
    text = text.lower()
    text = _fold_self_reference(text)
    text = _fold_plural_self_verbs(text)
    text = _fold_gendered_self_pronouns(text)
    text = _strip_ability_words(text)
    text = _strip_unregistered_keyword_labels(text, keywords)
    text = _rewrite_infinity_ability(text)
    text = _fold_dies_long_form(text)
    text = _fold_leading_until_end_of_turn(text)
    text = _NUMBER_WORD_RE.sub(lambda m: _NUMBER_WORDS[m.group(1).lower()], text)
    text = _fold_shared_damage_draw(text)
    text = _fold_each_opponent_dig_that_player(text)
    text = _fold_spell_color_list(text)
    text = _fold_it_and_group_gain(text)
    text = _fold_attached_it_condition(text)
    text = _fold_enters_tapped_and_with(text)
    # Collapse horizontal whitespace only; keep '\n' as the ability separator.
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    return text.strip()
