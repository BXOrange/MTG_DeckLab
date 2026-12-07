"""Regenerate ``parser/oracle/catalogue/counter_vocabulary.py``.

ENG-70 (S0b, §9 rule 3): the counter kinds a spec may name.  RULE 122.1a leaves the
axis open (any word may name a counter; new ones print every set), so the closed
vocabulary is derived from the seeded card cache: every word that stands in front of
"counter(s)" in a printed oracle text, minus the grammar words a regex catches there
(see ``GRAMMAR_STOPLIST``).  The ``+N/+N`` / ``-N/-N`` forms are RULE 122.1 power /
toughness counters.  Run it after ``update_card_pool.py`` brings in a new set::

    python scripts/build_counter_vocabulary.py            # rewrite the module
    python scripts/build_counter_vocabulary.py --check    # exit 1 if it is stale

It reads the card cache only (offline).
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from mtg_analyzer.services.card_database import CardDatabase, DEFAULT_DB_PATH  # noqa: E402

TARGET = BACKEND / "mtg_analyzer" / "parser" / "oracle" / "catalogue" / "counter_vocabulary.py"

#: The word(s) a counter kind can take before "counter(s)": a P/T pair, "first strike" /
#: "double strike" (RULE 122.1b keyword counters spelt with two words), or one lowercase word.
_COUNTER_RE = re.compile(r"(\+\d+/\+\d+|-\d+/-\d+|first strike|double strike|[a-z]+) counters?\b")
#: "+X/+X" style variable pairs print with a letter; they are not a fixed kind.
_VARIABLE_PT_RE = re.compile(r"[+-][a-z]/[+-][a-z]")

#: Words that sit before "counter" in oracle text without naming a kind: articles,
#: quantifiers, pronouns, targeting words, and the *other* "counter" (counter target spell,
#: RULE 701.6) which the regex also matches ("can't be countered" excluded by the trailing
#: ``\b``, but "that counter", "each counter", "spell, counter", "to counter" are not).
#: Every entry was read off the generator's own output on the full pool; a real kind that
#: happens to collide with one of these words is added to ``CR_KINDS`` instead.
GRAMMAR_STOPLIST = frozenset({
    "a", "an", "the", "that", "this", "those", "these", "each", "every", "any", "all", "no", "one", "two", "three",
    "target", "other", "another", "of", "or", "and", "to", "on", "from", "its", "their", "his", "her", "your",
    "more", "fewer", "many", "much", "same", "different", "such", "them", "it", "x", "n",
    "spell", "ability", "abilities", "can", "cannot", "not", "may", "would", "could", "if", "unless",
    "kind", "type", "named", "puts", "put", "remove", "removed", "removing", "place", "placed", "placing",
    "additional", "new", "first", "last", "rest", "chosen", "choose", "have", "has", "had", "with", "without",
    "was", "were", "is", "are", "be", "been", "being", "until", "when", "whenever", "then", "so", "also",
    "instead", "single", "total", "number", "amount", "like", "least", "most", "which", "what",
    # Read off the first run: "use your shoes as counters", "this creature's counters", "can't get counters",
    # "the moved counter", "remove up to five/six counters", "a spell you control counters a spell".
    "as", "s", "get", "moved", "five", "six", "control",
})

#: Kinds the Comprehensive Rules name (RULE 122.1 and its lettered subrules) or the engine reads
#: that the pool's "<kind> counter" phrasing does not always reach.  Loyalty (RULE 122.1c's
#: planeswalker counter, printed as "loyalty counter") and lore (RULE 714 Saga counters) do print
#: that way; they are pinned here so a pool refresh can never drop a kind the engine reads.
CR_KINDS = frozenset({"+1/+1", "-1/-1", "loyalty", "lore", "defense", "stun", "shield", "finality", "level"})


def collect_kinds(db_path: Path) -> tuple[list[str], dict[str, int]]:
    seen: dict[str, int] = {}
    for card in CardDatabase(db_path).list_cards():
        text = str(card.oracle_text or "").lower()
        for match in _COUNTER_RE.finditer(text):
            kind = match.group(1)
            if kind in GRAMMAR_STOPLIST or _VARIABLE_PT_RE.fullmatch(kind):
                continue
            seen[kind] = seen.get(kind, 0) + 1
    return sorted(set(seen) | CR_KINDS), seen


def render(kinds: list[str]) -> str:
    lines = [
        '"""Every counter kind the card pool prints plus the Comprehensive Rules\' own (generated).',
        "",
        "Regenerate with ``python scripts/build_counter_vocabulary.py`` -- do not edit by hand.",
        "RULE 122.1a: the kind axis is open, so this list is pool-derived; a spec naming a kind",
        "that is not here fails closed instead of being guessed. Pure data, no ``game/`` imports.",
        '"""',
        "",
        "from __future__ import annotations",
        "",
        "COUNTER_KINDS: frozenset[str] = frozenset({",
    ]
    lines += [f"    {kind!r}," for kind in kinds]
    lines += ["})", ""]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--card-db", type=Path, default=DEFAULT_DB_PATH)
    parser.add_argument("--check", action="store_true", help="exit 1 if the module is out of date")
    args = parser.parse_args()
    kinds, _ = collect_kinds(args.card_db)
    rendered = render(kinds)
    if args.check:
        return 0 if TARGET.exists() and TARGET.read_text() == rendered else 1
    TARGET.write_text(rendered)
    print(f"wrote {TARGET.relative_to(BACKEND)} ({len(kinds)} kinds)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
