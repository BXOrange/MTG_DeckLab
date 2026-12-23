#!/usr/bin/env python3
"""Slot inventory, composition candidates and work queues of the open Commander-legal pool (PAR-355).

Read-only: it writes only under `backend/data/exports/slot-inventory/`. Port of the v1218 prototype
(`backend/data/exports/slot-inventory-prototype-v1218/`).

    slot_inventory.py build [--carrier] [--jobs N]   scan, inventory, candidates, queues (about a minute)
    slot_inventory.py queue PAR-353 [--head 30]      print the head of one owner's rank-ordered queue
    slot_inventory.py queue                          every owner's size and top-ranked head
    slot_inventory.py queue PAR-353 --phases [--batch N --size 20] [--json]
                                                     cluster-first phases A/B/C and ready, disjoint batches

`build` makes two corpora of sentences: the **open** ones (what `find_fragments.collect_fragments` leaves
unclaimed) and the **parser-modeled** ones (every sentence of a covered card, plus the claimed sentences of open
cards; hand-authored cards are dropped, they prove nothing about the parser). From each sentence it extracts the
slot fillers: noun phrases, conditions, amount phrases and verb frames, abstracted to categories (`<type>`,
`<sub>`, `<n>` ...). A filler is *known* when the modeled corpus has the same abstracted filler. A card whose every
filler in every open sentence is known is recorded as a diagnostic overlap candidate (PAR-354 retired 2026-12-23;
`fragment_axes.owner_of` routes every non-MEC open card to PAR-353);
for every other card the output lists its *novel* fillers per slot kind. A known filler is evidence of vocabulary,
not proof that it is readable in that slot: treat the candidate count as a ceiling.

`--carrier` adds the context-aware carrier test (slow: about three minutes in parallel): every part of every open
sentence (head, condition, unless, for-each, equal-to, where-X, duration, restriction, action) is put into known-good
carrier sentences and judged by the real segmenter.

Outputs (`--out-dir`, default `backend/data/exports/slot-inventory/`):
  composition_candidates.txt   the candidate list `fragment_axes.load_candidates` / `owner_of` read
  novel_fillers.jsonl          per open card: rank, novel fillers by slot kind (empty = candidate)
  inventory.json               parser version, totals, per-card rank for the `queue` command
  report_slots.md              the inventory numbers (the v1218 report D)
  report_carrier.md            with --carrier
"""

from __future__ import annotations

import argparse
import collections
import json
import os
import re
import sys
from pathlib import Path

import find_fragments as ff  # sets up the backend paths  # noqa: I001
import fragment_axes
from mtg_analyzer.game.card_registry import is_registered
from mtg_analyzer.parser.oracle import PARSER_VERSION
from mtg_analyzer.parser.oracle.catalogue import keywords as KW
from mtg_analyzer.parser.oracle.normalize import normalize
from mtg_analyzer.parser.oracle.subtype_forms import VOCABULARY, singular_subtype
from mtg_analyzer.services.card_database import DEFAULT_DB_PATH
from scripts import popularity
from scripts.parallel_pool import JOBS_ENV, ordered_map

DEFAULT_OUT_DIR = ff.BACKEND / "data" / "exports" / "slot-inventory"
#: The four slot kinds a filler is extracted for.
SLOT_KINDS = ("np", "cond", "amt", "frame")

# ---------------------------------------------------------------- lexicon

#: Subtype spellings that are also ordinary rules words: tagging them `<sub>` turned "of" and "will" (the v1218
#: lexicon noise named in the prototype README) and "control" ("you control" read "you <sub>") into subtypes inside
#: every phrase. They stay plain words.
FUNCTION_WORD_SUBTYPES = frozenset({"of", "will", "control"})
KEYWORDS = sorted({d.lower() for d, *_ in KW._TABLE if d and len(d) > 2}, key=len, reverse=True)
KW_RE = re.compile(r"\b(?:" + "|".join(re.escape(k) for k in KEYWORDS) + r")\b")
DUR_RE = re.compile(r"\b(?:until end of turn|until end of combat|until your next turn|until the end of your next turn"
                    r"|this turn|for as long as [^,.]+|until [^,.]+ leaves the battlefield)\b")
COLORS = {"white", "blue", "black", "red", "green", "colorless", "multicolored", "monocolored"}
TYPES = {"artifact", "creature", "enchantment", "instant", "sorcery", "sorceries", "land", "planeswalker", "battle",
         "kindred", "tribal"}
SUPER = {"legendary", "basic", "snow", "world"}
SUBS = {s.lower() for s in VOCABULARY} - FUNCTION_WORD_SUBTYPES
NUMW = re.compile(r"^(?:\d+|x|y|twice|half)$")
PT_RE = re.compile(r"^[+\-−]?[\dx]+/[+\-−]?[\dx]+$")
TOKEN_RE = re.compile(r"\{[^}]+\}|[+\-−]?[\dx]+/[+\-−]?[\dx]+|[a-z0-9'~\-]+|[,:;—•]")
#: Level-2 stop tokens kept verbatim in a frame (structure words, not fillers).
VERBS = set("""add attach attack block become cast change choose copy counter create deal destroy discard double draw
enter exchange exile explore fight flip gain get goad have investigate lose look mill move pay phase play prevent
proliferate put regenerate remove return reveal roll sacrifice scry search shuffle skip surveil switch tap take
transform untap vote win connive amass populate manifest cloak bolster adapt support turn die leave assign redirect
note name guess separate reorder spend cost reduce increase share trade begin end repeat venture learn exert crew
equip fortify incubate collect forage suspect discover open seek conjure perpetually""".split())


def plural_base(word: str) -> str:
    for suffix in ("ies", "es", "s"):
        if word.endswith(suffix) and len(word) > len(suffix) + 2:
            return word[: -len(suffix)] + ("y" if suffix == "ies" else "")
    return word


def category(token: str) -> str:
    """The category tag of one token (`<m>`, `<pt>`, `<n>`, `<color>`, `<type>`, `<super>`, `<sub>`; `non` prefixed
    when negated) or the token itself."""
    if token.startswith("{"):
        return "<m>"
    if PT_RE.match(token):
        return "<pt>"
    if NUMW.match(token):
        return "<n>"
    negated = token.startswith("non") and len(token) > 4
    word = token[3:].lstrip("-") if negated else token
    neg = "non" if negated else ""
    for cand in (word, plural_base(word)):
        if cand in COLORS:
            return f"<{neg}color>"
        if cand in TYPES:
            return f"<{neg}type>"
        if cand in SUPER:
            return f"<{neg}super>"
        if cand in SUBS or (cand not in FUNCTION_WORD_SUBTYPES and singular_subtype(cand)):
            return f"<{neg}sub>"
    return token


def tokens(text: str) -> list[str]:
    """Level-1 abstraction: keywords tagged, tokens categorised."""
    text = KW_RE.sub(" kwtag ", text.lower().strip().rstrip("."))
    return ["<kw>" if tok == "kwtag" else category(tok) for tok in TOKEN_RE.findall(text)]


def abstract(text: str) -> str:
    return " ".join(tokens(text))


def lemma(word: str) -> str:
    for suffix in ("ies", "es", "s", "ed", "ing"):
        if word.endswith(suffix) and len(word) > len(suffix) + 2:
            base = word[: -len(suffix)]
            for cand in (base, base + "e", base + "y"):
                if cand in VERBS:
                    return cand
    return word


# ---------------------------------------------------------------- slot-filler extraction

HEAD = (r"(?:creatures?|cards?|permanents?|spells?|lands?|artifacts?|enchantments?|tokens?|players?|opponents?"
        r"|planeswalkers?|abilit(?:y|ies)|cop(?:y|ies)|instants?|sorcer(?:y|ies)|battles?|emblems?|counters?|sources?"
        r"|objects?)")
DET = (r"(?:target|another|each other|each|all|any number of|up to (?:one|two|three|\d+|x)|an|a|one|two|three|\d+|x"
       r"|that|those|these|the|this|its|your|their|his or her)")
QUAL = (r"(?: (?:you control|you don't control|an opponent controls|your opponents control|they control"
        r"|that player controls|its controller controls|you own|they own"
        r"|from (?:your|their|its owner's|a|an opponent's|any) (?:graveyards?|hands?|librar(?:y|ies))"
        r"|in (?:your|their|a|any|an opponent's) (?:graveyards?|hands?)|from among them|exiled with ~"
        r"|attacking you|that's attacking|that's blocking|blocking or blocked by ~"
        r"|with (?:mana value|power|toughness|total power) [^,.;]+?(?= or less| or greater|$|,|\.)"
        r"(?: or (?:less|greater))?|with [a-z+/0-9{} ]+? counters? on (?:it|them)|with (?:flying|[a-z-]+)"
        r"|without [a-z-]+|of the chosen (?:type|color)"
        r"|that (?:isn't|aren't|doesn't|don't|is|are|has|have|shares?|was|were|dealt) [^,.;]+?"
        r"(?=,|\.|$| and | to | into | onto | until )|other than ~|named ~))*")
NP_RE = re.compile(rf"\b{DET}\b(?: (?!{HEAD}\b)[a-z0-9+/'{{}}-]+){{0,5}}? {HEAD}\b{QUAL}")
COND_RE = re.compile(r"\b(?:if|as long as|unless|only if) ((?!you do\b|you don't\b|they do\b|they don't\b)[^,.;]+)")
AMT_RE = re.compile(r"\b(?:for each|equal to|where x is) ([^,.;]+)")
VERB_RE = re.compile(r"\b(" + "|".join(sorted(VERBS, key=len, reverse=True)) + r")(?:s|es|ed|ing)?\b")
FRAME_PREPS = ("to", "into", "onto", "from", "on", "under", "with", "without", "for", "among", "as", "at", "top",
               "bottom", "until", "instead", "equal", "damage", "life", "counter", "counters")
#: Most argument tokens a verb frame keeps.
FRAME_ARGS = 5


def _noun_phrases(sentence: str) -> list[str]:
    return [abstract(m.group(0)) for m in NP_RE.finditer(sentence)]


def _conditions(sentence: str) -> list[str]:
    return [abstract(m.group(1)) for m in COND_RE.finditer(sentence)]


def _amounts(sentence: str) -> list[str]:
    return [abstract(m.group(1)) for m in AMT_RE.finditer(sentence)]


def _frames(sentence: str) -> list[str]:
    """Verb plus the argument shape that follows it: noun phrases replaced by their head class, prepositions kept."""
    marked = NP_RE.sub(lambda m: " NP_" + re.search(HEAD, m.group(0)).group(0).rstrip("s")[:6] + " ", sentence)
    out = []
    for m in VERB_RE.finditer(marked):
        tail = marked[m.end():].split(",")[0].split(".")[0]
        args = [t for t in tail.split() if t.startswith("NP_") or t in FRAME_PREPS][:FRAME_ARGS]
        out.append(lemma(m.group(1)) + " " + " ".join(args))
    return out


def fillers(sentence: str) -> dict[str, list[str]]:
    """Every slot filler of one sentence, by slot kind."""
    s = sentence.lower()
    return {"np": _noun_phrases(s), "cond": _conditions(s), "amt": _amounts(s), "frame": _frames(s)}


# ---------------------------------------------------------------- corpus

def _card_sentences(card) -> list[str]:
    """The normalized sentences of both faces of one card."""
    name = getattr(card, "name", "") or ""
    keywords = getattr(card, "keywords", None) or []
    out = []
    for text in (card.oracle_text or "", getattr(card, "back_oracle_text", "") or ""):
        if not text.strip():
            continue
        for line in normalize(text, name, keywords).lower().split("\n"):
            out.extend(s.strip() for s in ff.split_sentences(line))
    return out


def build_corpus(jobs: int | None, limit: int | None = None) -> dict:
    """Open sentence rows and parser-modeled sentences of the Commander-legal pool."""
    pool = ff.load_pool(DEFAULT_DB_PATH, False)
    if limit is not None:
        pool = pool[:limit]
    rows, remeasure, totals = ff.collect_fragments(pool, jobs)
    open_names = {r["card"] for r in rows} | set(remeasure)
    open_sentences: dict[str, set[str]] = collections.defaultdict(set)
    for row in rows:
        open_sentences[row["card"]].add(row["clause"].strip())
    claimed: list[str] = []
    for card, sentences in zip(pool, ordered_map(_card_sentences, pool, jobs)):
        name = card.name
        if is_registered(name):  # authored by hand: no evidence for the parser
            continue
        if name in open_names:
            claimed.extend(s for s in sentences if s not in open_sentences.get(name, ()))
        else:
            claimed.extend(sentences)
    return {"rows": rows, "remeasure": remeasure, "totals": totals, "claimed": claimed,
            "open_names": sorted(open_names)}


# ---------------------------------------------------------------- inventory

def inventory(corpus: dict, jobs: int | None) -> dict:
    """Per open card its novel fillers by slot kind, and the occurrence statistics."""
    known = {kind: collections.Counter() for kind in SLOT_KINDS}
    for found in ordered_map(fillers, corpus["claimed"], jobs):
        for kind in SLOT_KINDS:
            known[kind].update(found[kind])
    novel: dict[str, dict[str, set[str]]] = {name: {} for name in corpus["open_names"]}
    stats = {kind: {"total": 0, "known": 0, "novel": collections.defaultdict(set)} for kind in SLOT_KINDS}
    for row, found in zip(corpus["rows"], ordered_map(fillers, [r["clause"] for r in corpus["rows"]], jobs)):
        for kind in SLOT_KINDS:
            for filler in found[kind]:
                stats[kind]["total"] += 1
                if known[kind][filler]:
                    stats[kind]["known"] += 1
                else:
                    stats[kind]["novel"][filler].add(row["card"])
                    novel[row["card"]].setdefault(kind, set()).add(filler)
    return {"known": known, "novel": novel, "stats": stats}


def report(corpus: dict, inv: dict, candidates: list[str]) -> str:
    stats, known = inv["stats"], inv["known"]
    n_open = len(corpus["open_names"])
    lines = [f"# Slot-filler inventory, parser v{PARSER_VERSION}", "",
             f"Open Commander-legal cards: {n_open} ({len(corpus['rows'])} open sentences); parser-modeled corpus: "
             f"{len(corpus['claimed'])} sentences. 'known' = the abstracted filler occurs in modeled text.", "",
             "Inventory of the modeled text: " + ", ".join(
                 f"{len(known[k])} distinct {name}" for k, name in
                 (("np", "noun phrases"), ("cond", "conditions"), ("amt", "amount phrases"), ("frame", "verb frames"))),
             "", "| Slot | occurrences in open sentences | already in modeled text | distinct novel | novel on 1 card only |",
             "| --- | ---: | ---: | ---: | ---: |"]
    for kind in SLOT_KINDS:
        s = stats[kind]
        singles = sum(1 for cards in s["novel"].values() if len(cards) == 1)
        lines.append(f"| {kind} | {s['total']} | {s['known']} ({s['known'] / max(s['total'], 1):.0%}) "
                     f"| {len(s['novel'])} | {singles} |")
    for combo in (("np",), ("np", "cond", "amt"), SLOT_KINDS):
        n = sum(1 for card in corpus["open_names"] if not any(inv["novel"][card].get(k) for k in combo))
        lines += ["", f"Open cards whose every {'+'.join(combo)} filler is already in modeled text: {n} "
                      f"({n / max(n_open, 1):.0%})"]
    lines += ["", f"**Composition candidates (every slot kind known): {len(candidates)}**"]
    for kind in SLOT_KINDS:
        top = sorted(stats[kind]["novel"].items(), key=lambda kv: (-len(kv[1]), kv[0]))[:15]
        lines += ["", f"Top novel {kind}: " + "; ".join(f"`{x[:70]}` ({len(c)})" for x, c in top)]
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- carrier test (context-aware)

CARRIERS = {
    "cond": ["if {}, draw a card.", "as long as {}, ~ gets +1/+1.", "draw a card if {}."],
    "unless": ["counter target spell unless {}.", "sacrifice ~ unless {}.", "~ deals 2 damage to you unless {}."],
    "foreach": ["draw a card for each {}.", "you gain 1 life for each {}.", "~ gets +1/+1 for each {}.",
                "put a +1/+1 counter on ~ for each {}."],
    "equal": ["you gain life equal to {}.", "draw cards equal to {}.", "~ deals damage equal to {} to any target."],
    "wherex": ["draw x cards, where x is {}.", "you gain x life, where x is {}."],
    "dur": ["target creature gets +1/+1 {}.", "target creature gains flying {}."],
    "restr": ["{{t}}: add {{c}}. activate only {}.", "{{t}}: draw a card. activate only {}."],
}
#: Sentences put before an action, so a part is also judged where it has an antecedent ("it", "that card").
CONTEXTS = ["target creature gets +1/+1 until end of turn. ", "reveal the top card of your library. ",
            "exile target card from a graveyard. ", "copy target instant or sorcery spell. ",
            "look at the top 3 cards of your library. put 1 of them into your hand. ",
            "search your library for a card. ", "you may sacrifice a creature. if you do, ",
            "as long as you control an artifact, ", "exile the top card of your library. ",
            "target player reveals their hand. ", "choose target creature. "]
CONTEXT_SUFFIXES = ["", " until end of turn"]
OPTIONAL_OPERATOR = re.compile(r"^(?:the )?(?:you|they|that player|the player|he or she|its controller|a player"
                               r"|an opponent) (?:do|does|don't|doesn't|did|didn't|can't|cannot)$")
TRAILING = [
    ("restr", re.compile(r",?\s+(?:activate|cast) (?:this ability |this spell )?only (.+)$")),
    ("unless", re.compile(r",?\s+unless (.+)$")),
    ("wherex", re.compile(r",?\s+where x is (.+)$")),
    ("foreach", re.compile(r",?\s+for each (.+)$")),
    ("cond", re.compile(r",?\s+(?:only )?if (?!able\b)(.+)$")),
]
EQUAL_RE = re.compile(r"\b(damage|life|cards?|counters?)\s+equal to (.+?)(?=\s+to\s|\s+on\s|,|$)")
LEADING_COND_RE = re.compile(r"^(?:if|as long as) ([^,]+), (.+)$")
#: Stand-in amount for "that many"/"that much" when a part is tested outside its sentence.
STAND_IN_AMOUNT = "2"


def _standins(text: str):
    yield text
    for rx, subs in ff.PRONOUN_STANDINS:
        if rx.search(text):
            for sub in subs:
                yield rx.sub(sub, text, count=1)
    for old, new in (("that many", STAND_IN_AMOUNT), ("that much", STAND_IN_AMOUNT), ("this way", ""),
                     ("the chosen", "target")):
        if old in text:
            yield text.replace(old, new).replace("  ", " ")


def _part_known(kind: str, text: str):
    """True/False: the part claims inside a known-good carrier; None: a composition operator, not vocabulary."""
    if kind == "cond" and OPTIONAL_OPERATOR.match(text.strip()):
        return None
    if kind == "action":
        if any(ff.atom_claims(t) for t in _standins(text)) or ff.pronoun_rescued(text):
            return True
        return any(ff.claims_alone(f"{c}{text}{s}.") for c in CONTEXTS for s in CONTEXT_SUFFIXES)
    candidates = [c.format(t) for c in CARRIERS[kind] for t in _standins(text)]
    if kind == "cond":
        candidates += [f"whenever ~ attacks, if {text}, draw a card.", f"~ gets +1/+1 as long as {text}.",
                       f"at the beginning of your upkeep, if {text}, draw a card."]
    if kind == "dur":
        candidates += [f"exile the top card of your library. you may play that card {text}."]
    return any(ff.claims_alone(c) for c in candidates)


def _decompose(row: dict) -> list[tuple[str, str, bool | None]]:
    text = row["clause"].strip().rstrip(".").lower()
    parts: list[tuple[str, str, bool | None]] = []
    head = row.get("head")
    body = text
    if head and text.startswith(head):
        parts.append(("head", head, bool(row.get("head_ok"))))
        body = text[len(head):].lstrip(", :")
    body = re.sub(r"^then,? ", "", body)
    m = LEADING_COND_RE.match(body)
    if m:
        parts.append(("cond", m.group(1), None))
        body = m.group(2)
    changed = True
    while changed:
        changed = False
        for kind, rx in TRAILING:
            m = rx.search(body)
            if m and m.start() > 0:
                parts.append((kind, m.group(1), None))
                body = body[:m.start()].rstrip(" ,")
                changed = True
    for m in EQUAL_RE.finditer(body):
        parts.append(("equal", m.group(2), None))
    body = EQUAL_RE.sub(lambda m: f"{STAND_IN_AMOUNT} {m.group(1)}", body)
    durations = list(DUR_RE.finditer(body))
    for m in durations:
        parts.append(("dur", m.group(0), None))
    if durations:
        body = DUR_RE.sub("until end of turn", body)
    if re.search(r"\binstead\b", body):
        parts.append(("instead", "instead", None))
        body = re.sub(r",?\s*\binstead\b,?", "", body).strip()
    for atom in ff.ATOM_SEPARATOR_RE.split(body):
        atom = (atom or "").strip(" ,.")
        if atom:
            parts.append(("action", atom, None))
    return parts


def _judge_row(row: dict) -> list[tuple[str, str, bool | None]]:
    out = []
    for kind, text, given in _decompose(row):
        if kind == "head":
            ok = None if re.match(r"^when(ever)? (you|they|that player) do", text) else given
        elif kind == "instead":
            ok = None
        else:
            ok = _part_known(kind, text)
        out.append((kind, text, ok))
    return out


def carrier_report(corpus: dict, ranks: dict, jobs: int | None) -> tuple[str, list[str]]:
    rows = corpus["rows"]
    judged = ordered_map(_judge_row, rows, jobs)
    open_cards = corpus["open_names"]
    classes: collections.Counter = collections.Counter()
    kind_total: collections.Counter = collections.Counter()
    kind_unknown: collections.Counter = collections.Counter()
    unknown_by_card: dict[str, set[str]] = collections.defaultdict(set)
    for row, parts in zip(rows, judged):
        unknown = [(k, t) for k, t, ok in parts if ok is False]
        for kind, _, ok in parts:
            kind_total[kind] += 1
            kind_unknown[kind] += ok is False
        classes["all parts known: composition gap" if not unknown else
                "single atom, unknown" if len(parts) == 1 else "some parts unknown"] += 1
        for kind, text in unknown:
            unknown_by_card[row["card"]].add(f"{kind}: {' '.join(tokens(text))}")
    composition = [c for c in open_cards if not unknown_by_card[c]]
    top = [c for c in composition if (ranks.get(c) or 10**9) <= fragment_axes.TOP_RANK]
    lines = [f"# Carrier test, parser v{PARSER_VERSION}", "",
             f"{len(rows)} open sentences on {len(open_cards)} cards; each part judged inside known-good carriers.",
             "", "## Sentence classes", *[f"- {k}: {v} ({v / len(rows):.0%})" for k, v in classes.most_common()],
             "", f"Cards whose every open sentence is a composition gap: **{len(composition)}** "
             f"({len(composition) / max(len(open_cards), 1):.0%}), {len(top)} in the top {fragment_axes.TOP_RANK}.",
             "", "## Parts by kind (total / unknown)",
             *[f"- {k}: {kind_total[k]} / {kind_unknown[k]}" for k in sorted(kind_total)]]
    return "\n".join(lines) + "\n", composition


# ---------------------------------------------------------------- outputs and queue

def write_outputs(corpus: dict, inv: dict, ranks: dict, out_dir: Path, carrier: str | None,
                  carrier_cards: list[str] | None) -> list[str]:
    out_dir.mkdir(parents=True, exist_ok=True)
    names = corpus["open_names"]
    candidates = sorted(c for c in names if not any(inv["novel"][c].get(k) for k in SLOT_KINDS))
    (out_dir / "composition_candidates.txt").write_text(
        f"# parser_version {PARSER_VERSION}: open cards whose every slot filler occurs in parser-modeled text\n"
        + "\n".join(candidates) + "\n", encoding="utf-8")
    with (out_dir / "novel_fillers.jsonl").open("w", encoding="utf-8") as fh:
        for name in sorted(names, key=lambda n: (ranks.get(n) or 10**9, n)):
            fh.write(json.dumps({"card": name, "rank": ranks.get(name),
                                 "novel": {k: sorted(v) for k, v in sorted(inv["novel"][name].items())}},
                                ensure_ascii=False) + "\n")
    (out_dir / "inventory.json").write_text(json.dumps(
        {"parser_version": PARSER_VERSION, "totals": corpus["totals"], "open": len(names),
         "candidates": len(candidates)}, indent=1) + "\n", encoding="utf-8")
    (out_dir / "report_slots.md").write_text(report(corpus, inv, candidates), encoding="utf-8")
    if carrier is not None:
        (out_dir / "report_carrier.md").write_text(carrier, encoding="utf-8")
        (out_dir / "carrier_composition_cards.txt").write_text("\n".join(sorted(carrier_cards or [])) + "\n",
                                                               encoding="utf-8")
    return candidates


def load_queues(out_dir: Path) -> dict[str, list[dict]]:
    """Owner -> its open cards in rank order (best EDHREC rank first, unranked last, then by name); owners come
    from `fragment_axes.owner_of` over the candidate list, so a CARD_OWNERS edit applies without a rebuild."""
    path = out_dir / "novel_fillers.jsonl"
    if not path.is_file():
        sys.exit(f"no inventory in {out_dir}: run `slot_inventory.py build` first")
    candidates = fragment_axes.load_candidates(out_dir / "composition_candidates.txt")
    queues: dict[str, list[dict]] = collections.defaultdict(list)
    for line in path.read_text(encoding="utf-8").splitlines():
        rec = json.loads(line)
        queues[fragment_axes.owner_of(rec["card"], candidates)].append(rec)
    for cards in queues.values():
        cards.sort(key=lambda r: (r["rank"] is None, r["rank"] or 0, r["card"]))
    return queues


def format_entry(rec: dict) -> str:
    novel = "; ".join(f"{k}: {', '.join(v[:3])}{' ...' if len(v) > 3 else ''}" for k, v in rec["novel"].items())
    note = fragment_axes.GAP_NOTES.get(rec["card"])
    rank = rec["rank"] if rec["rank"] is not None else "-"
    return f"{rank:>6}  {rec['card']}" + (f"  [{note}]" if note else "") + (f"  | {novel}" if novel else "")


# ---------------------------------------------------------------- cluster-first phases (PAR-355)

PHASE_A, PHASE_B, PHASE_C = "A", "B", "C"
#: Phase A is the cards people play: the last ranked EDHREC bucket (`fragment_axes.TOP_RANK`, 5,000).
PHASE_A_MAX_RANK = fragment_axes.TOP_RANK
#: A card with more novel fillers than this is a true one-off (every extra filler is a further missing shape, so a
#: shared cluster no longer pays): Phase C.
MANY_FILLERS = 6
#: Cluster label of a card in Phase B that shares no filler with another card of its filler count.
UNIQUE_CLUSTER = "(no shared filler)"
#: Cluster label of Phase B cards with no novel filler at all (every filler is already modeled text).
OVERLAP_CLUSTER = "(composition overlap: no novel filler)"
DEFAULT_BATCH_SIZE = 20
UNRANKED = 10**9


def _filler_keys(rec: dict) -> list[str]:
    return [f"{kind}: {filler}" for kind, found in sorted(rec["novel"].items()) for filler in found]


def _rank_key(rec: dict) -> tuple:
    return (rec["rank"] is None, rec["rank"] or 0, rec["card"])


def phase_queue(cards: list[dict], gap_notes: dict[str, str] | None = None) -> list[dict]:
    """Order one owner's open cards into Phases A -> B -> C; return one entry per card, in work order:
    `{"card", "rank", "phase", "cluster", "fillers", "note"}`.

    A: rank <= `PHASE_A_MAX_RANK`, by rank. B: the rest, by novel-filler count (fewest first; the 0-filler overlap cards last), within a count by
    shared filler (greedy: the filler on the most remaining cards of that count names the cluster; larger clusters
    first, best rank as the tiebreak), so one batch holds cards that share one gap. C: cards with a `GAP_NOTES`
    hint (already tried and found blocked, in every phase) or more than `MANY_FILLERS` fillers, rank order."""
    notes = fragment_axes.GAP_NOTES if gap_notes is None else gap_notes
    entries = {rec["card"]: {"card": rec["card"], "rank": rec["rank"], "fillers": _filler_keys(rec),
                             "note": notes.get(rec["card"])} for rec in cards}
    order = sorted(cards, key=_rank_key)
    phase_a, phase_b, phase_c = [], [], []
    for rec in order:
        entry = entries[rec["card"]]
        if entry["note"] or len(entry["fillers"]) > MANY_FILLERS:
            phase_c.append(rec)
        elif rec["rank"] is not None and rec["rank"] <= PHASE_A_MAX_RANK:
            phase_a.append(rec)
        else:
            phase_b.append(rec)
    result = []

    def emit(recs: list[dict], phase: str, cluster) -> None:
        for rec in recs:
            entry = entries[rec["card"]]
            result.append({**entry, "phase": phase, "cluster": cluster(rec) if callable(cluster) else cluster})

    emit(phase_a, PHASE_A, "rank order")
    by_count: dict[int, list[dict]] = collections.defaultdict(list)
    for rec in phase_b:
        by_count[len(entries[rec["card"]]["fillers"])].append(rec)
    # 1-filler first, then 2, ...; the 0-filler overlap cards (a loose ceiling, no gap to cluster on) close Phase B
    for count in sorted(by_count, key=lambda n: (n == 0, n)):
        remaining = by_count[count]
        if count == 0:
            emit(remaining, PHASE_B, OVERLAP_CLUSTER)
            continue
        clusters: list[tuple[str, list[dict]]] = []
        while remaining:
            freq = collections.Counter(f for rec in remaining for f in entries[rec["card"]]["fillers"])
            best = max(freq.values())
            if best < 2:
                clusters.append((UNIQUE_CLUSTER, remaining))
                break
            # ties: the filler whose first card ranks best, then alphabetical (deterministic)
            filler = min((f for f, n in freq.items() if n == best),
                         key=lambda f: (next(_rank_key(r) for r in remaining if f in entries[r["card"]]["fillers"]), f))
            members = [r for r in remaining if filler in entries[r["card"]]["fillers"]]
            clusters.append((filler, members))
            remaining = [r for r in remaining if r not in members]
        shared = sorted((c for c in clusters if c[0] != UNIQUE_CLUSTER), key=lambda c: (-len(c[1]), _rank_key(c[1][0])))
        for filler, members in shared + [c for c in clusters if c[0] == UNIQUE_CLUSTER]:
            emit(members, PHASE_B, f"{count}-filler: {filler}" if filler != UNIQUE_CLUSTER else
                 f"{count}-filler: {UNIQUE_CLUSTER}")
    emit(phase_c, PHASE_C, lambda rec: "GAP_NOTES" if entries[rec["card"]]["note"] else "many fillers")
    return result


def make_batches(ordered: list[dict], size: int) -> list[dict]:
    """Cut the ordered queue into disjoint batches of at most `size` cards. A batch never spans two phases; in
    Phase B it also starts a new batch at a cluster boundary when the current one is at least half full, so a batch
    holds one gap (a cluster larger than `size` is split)."""
    batches: list[dict] = []
    current: list[dict] = []

    def flush() -> None:
        if current:
            batches.append({"batch": len(batches) + 1, "phase": current[0]["phase"],
                            "clusters": list(dict.fromkeys(e["cluster"] for e in current)),
                            "cards": [e["card"] for e in current]})
            current.clear()

    for entry in ordered:
        if current and (entry["phase"] != current[0]["phase"] or len(current) >= size or
                        (entry["phase"] == PHASE_B and entry["cluster"] != current[-1]["cluster"]
                         and len(current) * 2 >= size)):
            flush()
        current.append(entry)
    flush()
    return batches


def phase_counts(ordered: list[dict]) -> dict[str, int]:
    return {phase: sum(1 for e in ordered if e["phase"] == phase) for phase in (PHASE_A, PHASE_B, PHASE_C)}


def print_phase_summary(ordered: list[dict]) -> None:
    counts = phase_counts(ordered)
    print(f"  phases: A (rank <= {PHASE_A_MAX_RANK:,}) {counts[PHASE_A]}, B (cluster-grouped) {counts[PHASE_B]}, "
          f"C (GAP_NOTES / > {MANY_FILLERS} fillers) {counts[PHASE_C]}")


def cmd_queue_phases(args, queue: list[dict]) -> None:
    # authored since the last `build`: not open any more, so the queue stays fresh without a rebuild
    ordered = phase_queue([rec for rec in queue if not is_registered(rec["card"])])
    batches = make_batches(ordered, args.size)
    by_card = {e["card"]: e for e in ordered}
    if args.json:
        selected = [b for b in batches if args.batch in (None, b["batch"])]
        print(json.dumps({"parser_version": PARSER_VERSION, "owner": args.owner, "size": args.size,
                          "counts": phase_counts(ordered), "batches": [
                              {**b, "cards": [{"card": c, "rank": by_card[c]["rank"], "cluster": by_card[c]["cluster"],
                                               "note": by_card[c]["note"]} for c in b["cards"]]}
                              for b in selected]}, ensure_ascii=False, indent=1))
        return
    counts = phase_counts(ordered)
    print(f"== {args.owner}: {len(ordered)} open cards; phase A {counts[PHASE_A]}, B {counts[PHASE_B]}, "
          f"C {counts[PHASE_C]}; {len(batches)} batches of <= {args.size}")
    for b in batches:
        if args.batch not in (None, b["batch"]):
            continue
        print(f"-- batch {b['batch']} · phase {b['phase']} · {len(b['cards'])} cards · "
              + " | ".join(b["clusters"]))
        for card in b["cards"]:
            e = by_card[card]
            rank = e["rank"] if e["rank"] is not None else "-"
            print(f"   {rank:>6}  {card}" + (f"  [{e['note']}]" if e["note"] else ""))


def cmd_build(args) -> None:
    corpus = build_corpus(args.jobs, args.limit)
    print(f"open cards {len(corpus['open_names'])}, open sentences {len(corpus['rows'])}, "
          f"modeled sentences {len(corpus['claimed'])}  (parser {PARSER_VERSION}, {corpus['totals']})")
    inv = inventory(corpus, args.jobs)
    ranks = popularity.load_ranks()
    carrier = cards = None
    if args.carrier:
        carrier, cards = carrier_report(corpus, ranks, args.jobs)
    candidates = write_outputs(corpus, inv, ranks, args.out_dir, carrier, cards)
    print(f"composition candidates: {len(candidates)} of {len(corpus['open_names'])} open cards")
    if cards is not None:
        print(f"carrier composition cards: {len(cards)}")
    for owner, queue in sorted(load_queues(args.out_dir).items()):
        print(f"  {owner}: {len(queue)} cards")
        if owner == "PAR-353":
            print_phase_summary(phase_queue([rec for rec in queue if not is_registered(rec["card"])]))
    print(f"outputs -> {args.out_dir}")


def cmd_queue(args) -> None:
    queues = load_queues(args.out_dir)
    if args.phases or args.json or args.batch is not None:
        if not args.owner:
            sys.exit("--phases/--json/--batch need an owner (PAR-353)")
        return cmd_queue_phases(args, queues.get(args.owner, []))
    owners = [args.owner] if args.owner else sorted(queues)
    for owner in owners:
        queue = queues.get(owner, [])
        print(f"== {owner}: {len(queue)} open cards in rank order (rank, card [note] | novel fillers)")
        for rec in queue[:args.head]:
            print(format_entry(rec))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("build", help="scan the pool and write the inventory, candidate list and queues")
    p.add_argument("--carrier", action="store_true", help="also run the carrier test (about three minutes)")
    p.add_argument("--limit", type=int, default=None, help="first N pool cards only (smoke test)")
    p.add_argument("--jobs", type=int, default=None, help="parse workers (default: every CPU; 1 = serial)")
    p.set_defaults(func=cmd_build)
    p = sub.add_parser("queue", help="print the head of an owner's rank-ordered queue")
    p.add_argument("owner", nargs="?", help="PAR-353, MEC-nnn; omit for every owner")
    p.add_argument("--head", type=int, default=30)
    p.add_argument("--phases", action="store_true", help="cluster-first Phases A/B/C, cut into batches")
    p.add_argument("--batch", type=int, default=None, help="only batch N (1-based) of the --phases cut")
    p.add_argument("--size", type=int, default=DEFAULT_BATCH_SIZE, help="cards per batch (default 20)")
    p.add_argument("--json", action="store_true", help="machine-readable batches (implies --phases)")
    p.set_defaults(func=cmd_queue)
    args = ap.parse_args()
    if getattr(args, "jobs", None) is not None:
        os.environ[JOBS_ENV] = str(args.jobs)
    args.func(args)


if __name__ == "__main__":
    main()
