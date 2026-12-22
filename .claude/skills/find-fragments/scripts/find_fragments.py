#!/usr/bin/env python3
"""Per-clause fragment mining of the still-open **Commander-legal** card pool.

`commander_tail_report.py` buckets each uncovered *card*. This script goes one
level down: it records every clause the parser leaves unclaimed (one JSONL row
per card/clause), groups the clauses by shared template and by trigger-head /
body axis, and ranks the groups by how many cards they would **unlock**.

A card only counts as unlocked once *all* of its real open clauses are covered,
so the ranking is by unlockable cards, not by clause count:

  solo      cards whose every open clause shares this one template
  marginal  cards unlocked when this template is added to the templates
            already picked above it (greedy set cover, highest first)

Wrapper headers and modal bodies that already claim on their own are not
fragments (same filter as commander_tail_report.analyse_card); cards left with
only those are listed as "re-measure" and carry no fragment rows.

With `--axes` the report also ranks the packages by EDHREC-weighted whole-card
unlock per effort and prints rank buckets (PAR-335; weights in
`backend/scripts/popularity.py`, ranks read offline from the raw store).

READ-ONLY: reads the card cache and raw store, never writes coverage.db.

Usage (from backend/, venv active):
  python ../.claude/skills/find-fragments/scripts/find_fragments.py [--out-dir DIR] [--top 80]
      [--samples 4] [--card-db PATH] [--limit N]
"""

from __future__ import annotations

import argparse
import itertools
import json
import os
import re
import sys
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path



def _find_backend() -> Path:
    """This skill script lives outside the package tree: locate the checkout's
    backend/ (or honour MTG_BACKEND_DIR), as singleton_sweeper.py does."""
    import os

    configured = os.environ.get("MTG_BACKEND_DIR")
    if configured:
        backend = Path(configured).resolve()
        if (backend / "mtg_analyzer").is_dir():
            return backend
        sys.exit(f"MTG_BACKEND_DIR does not contain mtg_analyzer: {backend}")
    cwd = Path.cwd().resolve()
    for parent in [cwd, *cwd.parents, *Path(__file__).resolve().parents]:
        for cand in (parent, parent / "backend"):
            if (cand / "mtg_analyzer").is_dir():
                return cand
    sys.exit("backend/ not found; run from the checkout or set MTG_BACKEND_DIR")


BACKEND = _find_backend()
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(BACKEND / "scripts"))  # commander_tail_report helpers
sys.path.insert(0, str(Path(__file__).resolve().parent))  # fragment_axes, also when loaded by path

from commander_tail_report import (  # noqa: E402
    _PROV,
    _is_wrapper_template,
    _claims_alone,
    _strip_mode_prefix,
)
from mtg_analyzer.game.card_registry import card_coverage, is_registered  # noqa: E402
from mtg_analyzer.parser.composition_diagnostics import CompositionProbe  # noqa: E402
from mtg_analyzer.parser.oracle.normalize import normalize  # noqa: E402
from mtg_analyzer.parser.oracle.segmenter import segment_line  # noqa: E402
from mtg_analyzer.parser.oracle import (  # noqa: E402
    NEVER_SUPPORTED,
    PARSER_VERSION,
    abstract_clause,
    parse_oracle,
)
from mtg_analyzer.services.card_database import CardDatabase, DEFAULT_DB_PATH  # noqa: E402
from mtg_analyzer.services.coverage_db import commander_legal_names  # noqa: E402
from mtg_analyzer.services.raw_card_store import RawCardStore  # noqa: E402

import fragment_axes  # noqa: E402  (sibling module of this script)
from scripts import popularity  # noqa: E402  (backend/scripts; PAR-335 EDHREC weights)
from scripts.parallel_pool import JOBS_ENV, ordered_map  # noqa: E402  (PAR-355)

#: A template must occur on at least this many cards to enter the greedy walk.
MIN_SHARED_CARDS = 2

#: Sentence boundary inside one ability paragraph: terminal punctuation, then a
#: lowercase letter, digit, brace, sign, bullet or `~` (the normalised card
#: name). Oracle text is lowercased and name-normalised before this point, so
#: a capital never starts a sentence here; splitting only on these starts keeps
#: costs like "{t}: add {g}." and "1—9 | ..." table rows intact.
SENTENCE_BOUNDARY_RE = re.compile(r"(?<=[.!?])\s+(?=[a-z0-9{+−•~\-])")

_CLAIM_CACHE: dict[str, bool] = {}

#: Appended to every output name of a whole-cache run (`--all-cards`), so it
#: never overwrites the Commander-legal scan of the same day and version.
ALL_CARDS_SUFFIX = "-vollpool"
_scope_suffix = ""


def output_stem(day: str) -> str:
    return f"offene-fragmente-{day}-v{PARSER_VERSION}{_scope_suffix}"


def split_sentences(clause: str) -> list[str]:
    return [part.strip() for part in SENTENCE_BOUNDARY_RE.split(clause.strip()) if part.strip()]


def claims_alone(text: str) -> bool:
    """True if the segmenter claims `text` as a stand-alone line."""
    text = text.strip()
    if text not in _CLAIM_CACHE:
        try:
            line = text if text.endswith((".", "!", "?")) else text + "."
            _CLAIM_CACHE[text] = bool(text) and segment_line(
                line, allow_spell_effect=True, provenance=_PROV).claimed
        except Exception:  # a probe must not abort the whole scan
            _CLAIM_CACHE[text] = False
    return _CLAIM_CACHE[text]


def sentence_fragments(clause: str) -> list[dict]:
    """The sentences of `clause` the segmenter cannot claim on their own.

    Each carries the previous sentence and whether the pair claims together:
    a gap that closes with its predecessor is a cross-sentence reference
    ("it", "the rest", "the copy"), not a missing phrase. A clause whose
    sentences all claim alone fails only as a whole and stays one fragment.
    """
    sentences = split_sentences(clause)
    if len(sentences) < 2:
        return [{"sentence": clause, "sentence_index": 0, "sentences": 1,
                 "previous_sentence": None, "claims_with_previous": None}]
    bad = []
    for index, sentence in enumerate(sentences):
        if claims_alone(sentence):
            continue
        previous = sentences[index - 1] if index else None
        bad.append({"sentence": sentence, "sentence_index": index, "sentences": len(sentences),
                    "previous_sentence": previous,
                    "claims_with_previous": (claims_alone(previous) and claims_alone(f"{previous} {sentence}"))
                    if previous else None})
    return bad or [{"sentence": clause, "sentence_index": 0, "sentences": len(sentences),
                    "previous_sentence": None, "claims_with_previous": None}]


#: n-gram window over abstracted sentence templates; shorter is noise
#: ("of the"), longer rarely repeats across cards.
NGRAM_MIN, NGRAM_MAX = 3, 7
#: A phrase needs this many open cards to be reported at all.
NGRAM_MIN_OPEN_CARDS = 8
#: Share of the cards containing a phrase that are still open. Below this the
#: phrase is common in text the parser already handles, so it is not the blocker.
NGRAM_MIN_OPEN_SHARE = 0.6
#: A longer phrase hides a shorter one it contains when it keeps this share of
#: the shorter phrase's open cards (otherwise every sub-phrase is listed too).
NGRAM_SUBSUME_SHARE = 0.9

_NGRAM_TOKEN_RE = re.compile(r"<\w+>|[\w'{}/+−-]+|[,:;—]")


def ngrams(template: str) -> set[str]:
    words = _NGRAM_TOKEN_RE.findall(template.lower())
    found: set[str] = set()
    for n in range(NGRAM_MIN, NGRAM_MAX + 1):
        for i in range(len(words) - n + 1):
            gram = words[i:i + n]
            if gram[0] in ",:;—" or gram[-1] in ",:;—":
                continue
            found.add(" ".join(gram))
    return found


def rank_ngrams(rows: list[dict], pool_cards) -> list[dict]:
    """Phrases that stay mostly *open* across the whole Commander pool.

    `open_share` = open cards with the phrase / all pool cards with it. The
    pool side is normalised exactly like the parser input (`normalize`), else
    "this creature" vs `~` makes every phrase look 100% open. `only_cards` is
    an upper bound on unlocks: cards whose every open sentence has the phrase.
    """
    open_cards: dict[str, set[str]] = defaultdict(set)
    sentences: dict[str, list[str]] = defaultdict(list)
    for row in rows:
        sentences[row["card"]].append(row["template"].lower())
        for gram in ngrams(row["template"]):
            open_cards[gram].add(row["card"])
    candidates = {g for g, cards in open_cards.items() if len(cards) >= NGRAM_MIN_OPEN_CARDS}
    pool: dict[str, set[str]] = defaultdict(set)
    for card in pool_cards:
        text = normalize(card.oracle_text or "", card.name, getattr(card, "keywords", None) or [])
        for line in text.lower().split("\n"):
            for sentence in SENTENCE_BOUNDARY_RE.split(line):
                for gram in ngrams(abstract_clause(sentence)) & candidates:
                    pool[gram].add(card.name)
    ranked = []
    for gram in candidates:
        n_open = len(open_cards[gram])
        share = n_open / max(len(pool[gram]), n_open)
        if share < NGRAM_MIN_OPEN_SHARE:
            continue
        only = sum(1 for c in open_cards[gram] if all(gram in t for t in sentences[c]))
        ranked.append({"phrase": gram, "open_cards": n_open, "open_share": round(share, 2),
                       "only_cards": only})
    ranked.sort(key=lambda r: (-r["open_cards"] * r["open_share"], -len(r["phrase"])))
    kept: list[dict] = []
    for r in ranked:
        if any(r["phrase"] in k["phrase"] and k["open_cards"] >= r["open_cards"] * NGRAM_SUBSUME_SHARE
               for k in kept):
            continue
        kept.append(r)
    return kept


#: Sentences tried per phrase in the ablation; a sample is enough to tell a
#: removable modifier (most remainders claim) from a core construct (none do).
ABLATION_SAMPLE = 40

_ABLATION_TOKENS = {
    "<n>": r"[\dxX+−-]+",
    "<name>": r"\S+",
    "<cost>": r"(?:\{[^}]+\})+",
}


def phrase_regex(phrase: str) -> re.Pattern[str]:
    """Raw-sentence regex for an abstracted n-gram (placeholders widened)."""
    parts = []
    for token in phrase.split(" "):
        parts.append(_ABLATION_TOKENS.get(token) or (rf"\b{re.escape(token)}\b" if token[0].isalnum() else re.escape(token)))
    return re.compile(r"\s*".join(parts), re.I)


def ablate(rows: list[dict], phrases: list[dict]) -> None:
    """Delete each phrase from the open sentences containing it and re-check.

    Adds `ablated` (sentences tried) and `remainder_claims` to each phrase.
    A high share means the phrase is a removable modifier that blocks the
    sentence; zero means it is a core construct that needs grammar, and
    deletion simply breaks the sentence (the probe is silent about the cause).
    """
    for entry in phrases:
        rx = phrase_regex(entry["phrase"])
        tried = claimed = 0
        for row in rows:
            if tried >= ABLATION_SAMPLE:
                break
            sentence = row["clause"]
            match = rx.search(sentence)
            if not match:
                continue
            rest = (sentence[:match.start()] + " " + sentence[match.end():]).strip(" ,;:")
            tried += 1
            claimed += int(bool(rest) and claims_alone(rest))
        entry["ablated"], entry["remainder_claims"] = tried, claimed


# --- slot decomposition ------------------------------------------------------

#: Atom separators inside one sentence: ", then", ";", ", and", a bare "and"
#: only when a new verb/subject follows (otherwise it joins nouns: "flying and
#: haste"), and ", if you do / otherwise" outcome tails. Sentences are split
#: earlier, so no ". " here.
ATOM_SEPARATOR_RE = re.compile(
    r",\s+then\s+|;\s+|,\s+and\s+"
    r"|\s+and\s+(?=(?:you|that player|each|target|draw|gain|lose|create|put|return|exile|sacrifice|"
    r"destroy|tap|untap|mill|discard|scry|it|they)\b)"
    r"|,\s+(?=(?:if you (?:do|don't|can't)|otherwise|then)\b)")

#: A fragment without its own subject ("draws 2 cards") is retried with these
#: prefixes before it counts as unclaimable.
SUBJECT_PREFIXES = ("you ", "~ ")

#: Stand-in antecedents for a back-reference, tried in order. If a stand-in
#: makes the atom claim, the atom is not a missing block (the gap is the
#: cross-clause binding, measured separately as `pronoun_rescued`).
PRONOUN_STANDINS = (
    (re.compile(r"\b(?:it|them)\b"),
     ("target creature", "~", "target permanent", "target creature you control", "target card", "target player")),
    (re.compile(r"\bthat creature\b"), ("target creature",)),
    (re.compile(r"\bthose creatures\b"), ("target creatures",)),
    (re.compile(r"\bthat player\b"), ("target player", "target opponent")),
    (re.compile(r"\bthat permanent\b"), ("target permanent",)),
    (re.compile(r"\bthat (?:card|spell)\b"), ("target card", "target spell", "target card in your graveyard")),
    (re.compile(r"\bthat land\b"), ("target land",)),
    (re.compile(r"\bthat token\b"), ("target token",)),
    (re.compile(r"\bthose cards\b"), ("target cards",)),
)

#: Slot vocabulary. Each value is a regex over the lowercased atom; an atom
#: carries every value that matches. Presence alone is meaningless (these words
#: occur in modelled text too), so slots are only ranked by open share against
#: a modelled baseline.
SLOT_FEATURES = {
    "dur:eot": r"until end of turn|this turn", "dur:next": r"until your next|next turn",
    "dur:aslong": r"for as long as|as long as",
    "qty:X": r"\bx\b", "qty:equal": r"equal to", "qty:foreach": r"for each", "qty:number": r"number of",
    "qty:thatmany": r"that many|that much", "qty:upto": r"up to", "qty:anynum": r"any number",
    "cond:if": r"^if |, if |\bif (?!able)", "cond:unless": r"\bunless\b", "cond:otherwise": r"^otherwise",
    "ref:thisway": r"this way", "ref:samename": r"same name", "ref:exiledwith": r"exiled with",
    "ref:choice": r"of your choice|chosen|their choice",
    "ref:pronoun": r"\bthat (?:creature|permanent|card|player|spell|land|token)\b|\b(?:it|them|those)\b",
    "who:opp": r"opponent", "who:each": r"each player|each other player", "who:that": r"that player",
    "who:defending": r"defending player", "who:ench": r"enchanted player|chosen player",
    "z:graveyard": r"graveyard", "z:hand": r"\bhand\b", "z:library": r"library", "z:exile": r"\bexile",
    "z:bf": r"battlefield", "z:spell": r"\bspell\b|\bstack\b",
    "obj:target": r"\btarget\b", "obj:eachall": r"\b(?:each|all)\b", "obj:creature": r"creature",
    "obj:land": r"\bland", "obj:artifact": r"artifact", "obj:token": r"token", "obj:counter": r"counter",
    "obj:player": r"\bplayer", "obj:mana": r"\{[a-z0-9]\}|mana",
    "pt": r"base power|power and toughness|[+-]\d+/[+-]\d+|\+x|-x", "combat": r"attack|block|combat",
    "damage": r"damage", "life": r"\blife\b", "turn": r"extra turn|skip|untap step|upkeep|end step",
    "kw": r"flying|haste|trample|deathtouch|lifelink|vigilance|hexproof|indestructible|menace|first strike|protection",
}
_SLOT_RES = {name: re.compile(rx) for name, rx in SLOT_FEATURES.items()}

#: Leading action verbs recognised as the `act:` slot.
ACTION_VERBS = (
    "destroy|exile|return|sacrifice|draw|discard|mill|scry|surveil|gain|lose|deal|create|put|tap|untap|"
    "search|shuffle|reveal|look|counter|copy|cast|play|attach|regenerate|prevent|skip|choose|add|pay|take|"
    "get|become|can't|doesn't|enter|transform|exchange|fight|goad|proliferate|investigate|connive|explore|"
    "populate|amass|manifest|bolster|adapt|remove|move|double|roll|flip|vote|win|have|may")
_ACTION_RE = re.compile(
    r"^(?:you may |you |that player |that creature |each (?:opponent|player) |"
    r"target (?:player|opponent|creature) |defending player |(?:~|it|they) )?(?:may )?(" + ACTION_VERBS + r")s?\b")

#: Atoms shorter than this are fragments of nothing ("it", "then").
MIN_ATOM_CHARS = 8
#: Modelled cards sampled as the open-share baseline, and the seed that keeps
#: the sample (and therefore the shares) reproducible between scans.
SLOT_BASELINE_CARDS = 6000
SLOT_BASELINE_SEED = 1
#: Slot combinations seen on fewer open atoms than this are noise.
SLOT_MIN_OPEN_ATOMS = 30
SLOT_COMBO_SIZES = (1, 2, 3)


def atom_claims(atom: str) -> bool:
    atom = atom.strip(" ,.")
    return not atom or claims_alone(atom) or any(claims_alone(prefix + atom) for prefix in SUBJECT_PREFIXES)


def pronoun_rescued(atom: str) -> bool:
    lowered = atom.lower()
    for rx, standins in PRONOUN_STANDINS:
        if rx.search(lowered) and any(atom_claims(rx.sub(standin, lowered, count=1)) for standin in standins):
            return True
    return False


def atom_slots(atom: str) -> set[str]:
    lowered = atom.lower()
    found = {name for name, rx in _SLOT_RES.items() if rx.search(lowered)}
    action = _ACTION_RE.match(lowered)
    if action:
        found.add("act:" + action.group(1))
    return found


def open_atoms(rows: list[dict]) -> tuple[list[tuple[str, str]], dict[str, int]]:
    """(card, atom) pairs no rule claims, plus counts of what was set aside.

    Unrecognised trigger/activation heads are reported as `head:<template>`
    atoms. Atoms with a back-reference that claim once a stand-in antecedent
    is substituted are dropped as `pronoun_rescued` (a binding gap, not a
    missing block).
    """
    atoms: list[tuple[str, str]] = []
    stats = {"atoms": 0, "with_backreference": 0, "pronoun_rescued": 0}
    for row in rows:
        text = row["clause"].rstrip(".")
        head = row.get("head")
        body = text[len(head):].lstrip(", :") if head and text.startswith(head) else text
        if head and not row.get("head_ok"):
            atoms.append((row["card"], "head:" + abstract_clause(head)))
        for atom in ATOM_SEPARATOR_RE.split(body):
            atom = (atom or "").strip(" ,.")
            if len(atom) < MIN_ATOM_CHARS or atom_claims(atom):
                continue
            stats["atoms"] += 1
            if any(rx.search(atom.lower()) for rx, _ in PRONOUN_STANDINS):
                stats["with_backreference"] += 1
                if pronoun_rescued(atom):
                    stats["pronoun_rescued"] += 1
                    continue
            atoms.append((row["card"], atom))
    return atoms, stats


def _slot_combos(slots: set[str]):
    ordered = sorted(slots)
    for size in SLOT_COMBO_SIZES:
        yield from itertools.combinations(ordered, size)


def rank_slot_combos(atoms: list[tuple[str, str]], pool_cards, open_names: set[str]) -> list[dict]:
    """Slot combinations that stay open: open atoms vs a modelled baseline.

    `open_share` = open / (open + baseline scaled to the open-atom volume), so
    shares are comparable across scans of the same sample. A combination with
    many open atoms and a high share is a construct the parser lacks.
    """
    import random
    open_counts: Counter[tuple[str, ...]] = Counter()
    examples: dict[tuple[str, ...], list[str]] = defaultdict(list)
    plain = [(card, atom) for card, atom in atoms if not atom.startswith("head:")]
    for _card, atom in plain:
        for combo in _slot_combos(atom_slots(atom)):
            open_counts[combo] += 1
            if len(examples[combo]) < 3:
                examples[combo].append(atom)
    candidates = [c for c in pool_cards if c.name not in open_names]
    random.Random(SLOT_BASELINE_SEED).shuffle(candidates)
    base_counts: Counter[tuple[str, ...]] = Counter()
    base_atoms = 0
    for card in candidates[:SLOT_BASELINE_CARDS]:
        text = normalize(card.oracle_text or "", card.name, getattr(card, "keywords", None) or []).lower()
        for line in text.split("\n"):
            for sentence in split_sentences(line):
                for atom in ATOM_SEPARATOR_RE.split(sentence):
                    atom = (atom or "").strip(" ,.")
                    if len(atom) < MIN_ATOM_CHARS:
                        continue
                    base_atoms += 1
                    if atom_claims(atom):
                        for combo in _slot_combos(atom_slots(atom)):
                            base_counts[combo] += 1
    scale = len(plain) / max(base_atoms, 1)
    ranked = []
    for combo, n_open in open_counts.items():
        if n_open < SLOT_MIN_OPEN_ATOMS or len(combo) < 2:
            continue
        share = n_open / (n_open + base_counts.get(combo, 0) * scale)
        ranked.append({"slots": list(combo), "open_atoms": n_open,
                       "baseline_atoms": base_counts.get(combo, 0),
                       "open_share": round(share, 2), "examples": examples[combo]})
    ranked.sort(key=lambda r: -r["open_atoms"] * r["open_share"])
    return ranked


def write_slots(ranked: list[dict], stats: dict[str, int], n_cards: int, out_dir: Path,
                top: int, day: str) -> Path:
    path = out_dir / f"{output_stem(day)}-slots.md"
    lines = [f"# Slot-Kombinationen — Parser {PARSER_VERSION} ({day})", "",
             f"{stats['atoms']} offene Atome aus {n_cards} Karten; {stats['with_backreference']} mit "
             f"Rückbezug, davon {stats['pronoun_rescued']} mit Stand-in-Antezedens claimbar "
             "(Bindungslücke, kein fehlender Baustein; nicht in den Zählungen unten).", "",
             "`Offen-Anteil` = offene Atome / (offene + skalierte modellierte Atome der Stichprobe). "
             "Hoher Anteil bei vielen Atomen = Konstrukt, das der Parser nicht kann.", "",
             "| Kombination | offen | modelliert (Stichprobe) | Offen-Anteil | Beispiel |",
             "| --- | ---: | ---: | ---: | --- |"]
    lines += [f"| {' + '.join(r['slots'])} | {r['open_atoms']} | {r['baseline_atoms']} | {r['open_share']} | "
              f"{(r['examples'][0] if r['examples'] else '')[:80]} |" for r in ranked[:top]]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def write_ngrams(kept: list[dict], out_dir: Path, top: int, day: str) -> Path:
    path = out_dir / f"{output_stem(day)}-phrasen.md"
    lines = [f"# Blocker-Phrasen — Parser {PARSER_VERSION} ({day})", "",
             "Phrase kommt überwiegend in offenen Karten vor (`share` = Anteil offener Karten "
             "an allen Karten mit der Phrase). `nur` = Karten, deren sämtliche offenen Sätze die "
             "Phrase enthalten (Obergrenze der Freischaltung, kein Kausalbeweis). "
             "`Rest claimt` (nur mit `--ablate`) = Sätze, die nach Entfernen der Phrase allein "
             "claimbar sind, von den geprüften: hoch = entfernbarer Modifikator-Blocker, "
             "0 = Kernkonstrukt, das eine Grammatik braucht.", "",
             "| Phrase | offen | share | nur | Rest claimt |", "| --- | ---: | ---: | ---: | ---: |"]
    lines += [f"| `{r['phrase']}` | {r['open_cards']} | {r['open_share']} | {r['only_cards']} | "
              + (f"{r['remainder_claims']}/{r['ablated']}" if "ablated" in r else "–") + " |"
              for r in kept[:top]]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


DEFAULT_OUT_DIR = BACKEND / "data" / "exports"


_WORKER_PROBE: CompositionProbe | None = None


def _card_fragments(card) -> tuple[str, list[dict], bool]:
    """One card's scan result: (status, its fragment rows, re-measure flag).

    status is "never_supported", "covered" or "open"; module-level so the pool workers can run it."""
    global _WORKER_PROBE
    if _WORKER_PROBE is None:
        _WORKER_PROBE = CompositionProbe(_PROV)
    probe = _WORKER_PROBE
    name = getattr(card, "name", "") or ""
    type_line = getattr(card, "type_line", "") or ""
    result = card_coverage(card)  # BUG-86: every half the engine binds
    # RULE 123.2: Sticker inserts are never playable cards.
    sticker = type_line.strip().casefold() == "stickers"
    if sticker or result.coverage == NEVER_SUPPORTED:
        return "never_supported", [], False
    if result.modeled or is_registered(name):
        return "covered", [], False
    rows: list[dict] = []
    found = False
    for clause in (c.strip() for c in result.unclaimed if c.strip()):
        body = _strip_mode_prefix(clause)
        template = abstract_clause(body)
        if _is_wrapper_template(template):
            continue
        if body != clause and _claims_alone(body, card):
            continue
        found = True
        for frag in sentence_fragments(body):
            text = frag["sentence"]
            row = {"card": name, "type_line": type_line, "clause": text,
                   "parent_clause": body, "template": abstract_clause(text),
                   "kind": None, "head": None, "head_template": None, "body_template": None,
                   **{k: v for k, v in frag.items() if k != "sentence"}}
            diagnosis = probe.split(text.lower())
            if diagnosis is not None:
                kind, head, rest, head_ok, body_ok = diagnosis
                row.update(kind=kind, head=head, head_ok=head_ok, body_ok=body_ok,
                           head_template=abstract_clause(head) if head else None,
                           body_template=abstract_clause(rest) if rest else None)
            rows.append(row)
    return "open", rows, not found


def collect_fragments(cards, jobs: int | None = None) -> tuple[list[dict], list[str], dict[str, int]]:
    """Return (fragment rows, re-measure card names, totals) for open cards.

    PAR-355: the cards are parsed by `jobs` forked workers (default every CPU, 1 = serial) and merged in card
    order, so the rows are identical to a serial scan."""
    rows: list[dict] = []
    remeasure: list[str] = []
    totals = {"pool": 0, "covered": 0, "never_supported": 0, "open": 0}
    for card, (status, card_rows, no_fragment) in zip(cards, ordered_map(_card_fragments, cards, jobs)):
        totals["pool"] += 1
        totals[status] += 1
        rows.extend(card_rows)
        if no_fragment:
            remeasure.append(getattr(card, "name", "") or "")
    return rows, remeasure, totals


def rank_templates(rows: list[dict], key: str = "template") -> list[dict]:
    """Rank templates by solo unlocks, then greedy marginal unlocks."""
    card_keys: dict[str, set[str]] = defaultdict(set)
    key_cards: dict[str, set[str]] = defaultdict(set)
    examples: dict[str, list[str]] = defaultdict(list)
    for row in rows:
        k = row.get(key)
        if not k:
            continue
        card_keys[row["card"]].add(k)
        key_cards[k].add(row["card"])
        if len(examples[k]) < 3 and row["clause"] not in examples[k]:
            examples[k].append(row["clause"])
    # Cards with a clause that lacks this axis can never be unlocked by it.
    all_cards: dict[str, int] = Counter(r["card"] for r in rows)
    keyed_counts: dict[str, int] = Counter()
    for r in rows:
        if r.get(key):
            keyed_counts[r["card"]] += 1
    solo = {k: sorted(c for c in cards if card_keys[c] == {k} and keyed_counts[c] == all_cards[c])
            for k, cards in key_cards.items()}

    picked: list[dict] = []
    unlocked: set[str] = set()
    chosen: set[str] = set()
    # Greedy walk only over templates shared by >= 2 cards: a one-card template
    # unlocks exactly that card and goes to the tail. Walking all ~10k
    # templates is quadratic and took >15 min on the full pool.
    remaining = {k for k, v in key_cards.items() if len(v) >= MIN_SHARED_CARDS}
    while remaining:
        def gain(k: str) -> int:
            return sum(1 for c in key_cards[k] - unlocked
                       if keyed_counts[c] == all_cards[c] and card_keys[c] <= chosen | {k})
        best = max(remaining, key=lambda k: (gain(k), len(key_cards[k]), k))
        g = gain(best)
        if g == 0:
            break
        chosen.add(best)
        remaining.discard(best)
        newly = sorted(c for c in key_cards[best] - unlocked
                       if keyed_counts[c] == all_cards[c] and card_keys[c] <= chosen)
        unlocked.update(newly)
        picked.append({"template": best, "marginal": len(newly), "solo": len(solo[best]),
                       "cards_touched": len(key_cards[best]),
                       "unlock_examples": newly[:5], "clause_examples": examples[best]})
    # Templates that unlock nothing alone or in the greedy walk: rank by reach.
    tail = [{"template": k, "marginal": 0, "solo": len(solo[k]), "cards_touched": len(v),
             "unlock_examples": [], "clause_examples": examples[k]}
            for k, v in sorted(key_cards.items(), key=lambda kv: (-len(kv[1]), kv[0]))
            if k not in {p["template"] for p in picked}]
    return picked + tail


def write_outputs(rows, remeasure, totals, out_dir: Path, top: int, samples: int, day: str):
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = output_stem(day)
    jsonl = out_dir / f"{stem}.jsonl"
    with jsonl.open("w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")

    by_template = rank_templates(rows, "template")
    by_body = rank_templates(rows, "body_template")
    by_head = Counter(r["head_template"] for r in rows if r.get("head_template"))
    cards_open = len({r["card"] for r in rows})
    lines = [
        f"# Offene Fragmente — Parser {PARSER_VERSION} ({day})",
        "",
        f"Pool {totals['pool']} | abgedeckt {totals['covered']} | permanent ausgeschlossen "
        f"{totals['never_supported']} | offen {totals['open']} "
        f"(davon {cards_open} mit echtem Fragment, {len(remeasure)} nur Wrapper/Re-measure).",
        f"Fragmente: {len(rows)} Sätze, {len({r['template'] for r in rows})} distinkte Templates.",
        "",
        "`marginal` = zusätzlich freigeschaltete Karten bei Greedy-Reihenfolge; "
        "`solo` = Karten, deren sämtliche offenen Klauseln nur dieses Template sind.",
        "",
        f"Sätze mit Vorgänger: {sum(1 for r in rows if r.get('claims_with_previous') is not None)}, "
        f"davon claimbar zusammen mit dem Vorgängersatz (Bezug über Satzgrenze): "
        f"{sum(1 for r in rows if r.get('claims_with_previous'))}.",
        "",
        "## Stufe 1: Templates nach Freischaltungen",
        "",
    ]
    for r in by_template[:top]:
        lines.append(f"- **{r['marginal']}** marginal / {r['solo']} solo / {r['cards_touched']} berührt — `{r['template']}`")
        for ex in r["clause_examples"][:samples]:
            lines.append(f"  - {ex}")
        if r["unlock_examples"]:
            lines.append(f"  - schaltet frei: {', '.join(r['unlock_examples'])}")
    lines += ["", "## Stufe 2a: Body-Templates (Trigger-/Kosten-Kopf abgetrennt)", ""]
    for r in by_body[:top]:
        lines.append(f"- **{r['marginal']}** marginal / {r['cards_touched']} berührt — `{r['template']}`")
        for ex in r["clause_examples"][:samples]:
            lines.append(f"  - {ex}")
    lines += ["", "## Stufe 2b: Köpfe (Trigger/Kosten), nach Häufigkeit", ""]
    for head, n in by_head.most_common(top):
        lines.append(f"- {n} — `{head}`")
    lines += ["", "## Nur Wrapper / Re-measure", "", ", ".join(sorted(remeasure)) or "(keine)"]
    md = out_dir / f"{stem}-gruppen.md"
    md.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return jsonl, md


def commander_legal_names_cached() -> set[str]:
    with RawCardStore() as raw_store:
        return set(commander_legal_names(raw_store))


def load_pool(card_db: Path, all_cards: bool) -> list:
    """The scanned pool: Commander-legal cards, or the whole cache with `--all-cards`."""
    cards = CardDatabase(card_db).list_cards()
    if not cards:
        # A `Card`/schema change wipes the disposable cache on open (BACKLOG "DB" gotcha).
        sys.exit(f"card cache is empty: {card_db}\n"
                 "reseed offline with: python scripts/import_bulk.py --reseed-only")
    if all_cards:
        return cards
    legal = commander_legal_names_cached()
    return [c for c in cards if c.name in legal]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    ap.add_argument("--top", type=int, default=80)
    ap.add_argument("--samples", type=int, default=4)
    ap.add_argument("--card-db", type=Path, default=DEFAULT_DB_PATH)
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--ngrams", action="store_true",
                    help="also rank blocker phrases (needs the card cache for the pool baseline)")
    ap.add_argument("--slots", action="store_true",
                    help="decompose open sentences into atoms and rank slot combinations by open share")
    ap.add_argument("--ablate", action="store_true",
                    help="with --ngrams: delete each top phrase from its sentences and re-check the remainder")
    ap.add_argument("--jobs", type=int, default=None,
                    help="parse workers (default: every CPU; 1 = serial; PAR-355)")
    ap.add_argument("--from-jsonl", type=Path, default=None,
                    help="skip the scan; regroup an existing fragments JSONL")
    ap.add_argument("--all-cards", action="store_true",
                    help=f"scan the whole card cache, not only Commander-legal cards (outputs get '{ALL_CARDS_SUFFIX}')")
    ap.add_argument("--axes", action="store_true",
                    help="classify every open sentence by blocking axis, assign it to a work package and "
                         "fail if any open card is left unassigned (several extra minutes)")
    args = ap.parse_args()
    if args.jobs is not None:
        os.environ[JOBS_ENV] = str(args.jobs)
    global _scope_suffix
    _scope_suffix = ALL_CARDS_SUFFIX if args.all_cards else ""
    if args.from_jsonl:
        rows = [json.loads(line) for line in args.from_jsonl.read_text(encoding="utf-8").splitlines()]
        remeasure, totals = [], {"pool": 0, "covered": 0, "never_supported": 0, "open": len({r["card"] for r in rows})}
    else:
        cards = load_pool(args.card_db, args.all_cards)
        if args.limit is not None:
            cards = cards[:args.limit]
        rows, remeasure, totals = collect_fragments(cards)
    day = date.today().isoformat()
    if args.ngrams or args.ablate:
        pool = load_pool(args.card_db, args.all_cards)
        phrases = rank_ngrams(rows, pool)
        if args.ablate:
            ablate(rows, phrases[:args.top])
        print(f"phrases -> {write_ngrams(phrases, args.out_dir, args.top, day)}")
    if args.slots:
        pool = load_pool(args.card_db, args.all_cards)
        atoms, stats = open_atoms(rows)
        ranked = rank_slot_combos(atoms, pool, {r["card"] for r in rows})
        print(f"slots -> {write_slots(ranked, stats, len({c for c, _ in atoms}), args.out_dir, args.top, day)}")
    jsonl, md = write_outputs(rows, remeasure, totals, args.out_dir, args.top, args.samples, day)
    print(f"PARSER_VERSION {PARSER_VERSION}: {totals}")
    print(f"{len(rows)} fragments -> {jsonl}\nsummary -> {md}")
    if args.axes:
        legal_names = commander_legal_names_cached() if args.all_cards else None
        parked = None
        if args.all_cards:
            with RawCardStore() as raw_store:
                parked = {raw["name"]: package for raw in raw_store.iter_raw()
                          if (package := fragment_axes.parked_package(raw))}
        assignments = fragment_axes.assign(rows, CompositionProbe(_PROV), legal_names, parked)
        scope = "gesamter Cache" if args.all_cards else "Commander-legal"
        ranks = popularity.load_ranks()  # PAR-335: offline EDHREC ranks from the raw store
        table, report = fragment_axes.write_axes(assignments, remeasure, totals, args.out_dir, output_stem(day), scope,
                                                 ranks, fragment_axes.load_candidates())
        names = {a["card"] for a in assignments} | set(remeasure)
        print(f"Rang-Buckets (offene Karten): {popularity.format_histogram(names, ranks)}")
        print(f"assignment -> {table}\naxes -> {report}")
        # A regrouped JSONL carries no wrapper-only cards, so only a real scan can check the card total.
        open_cards = None if args.from_jsonl or args.limit is not None else totals["open"]
        problems = fragment_axes.check_complete(assignments, remeasure, open_cards)
        if problems:
            sys.exit("Zuordnung unvollständig:\n" + "\n".join(problems[:20]))
        print(f"Zuordnung vollständig: {len({a['card'] for a in assignments} | set(remeasure))} Karten")


if __name__ == "__main__":
    main()
