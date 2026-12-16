"""Persistent *engineering* database for the card-modeling pipeline.

Reference: docs/implementation-state/10_COMPLETION_ROADMAP.md (M1), and the
plan "Model all Edge Cases, the whole card database, and all ~30k MTG cards"
(Phase 0c). Design mirrors `services/card_database.py` (thread-safe SQLite,
`INSERT OR REPLACE`, indexed lookup columns + JSON blobs for the flexible parts).

Why this exists — and why it is *separate* from the card cache
--------------------------------------------------------------
The card cache (`cache/db/cards.db`) is disposable and is **wiped** by
`services/schema_version.reconcile_schema` on any `Card`-model drift, and
`parse_oracle`'s memoization is per-process only. Neither survives as an
engineering ledger of "which cards are already modeled and which templates are
already handled". This DB is that ledger. It lives under the *persistent*
`DATA_DIR` (never under `cache/`), so a full re-measure over ~30k cards never
re-does settled deterministic work:

* `card_coverage` — one row per card (keyed on `name`), storing the parser's
  own content signature (`gate._parse_cache_key`) plus `PARSER_VERSION`. A
  re-run only (re-)parses cards whose signature is missing or stale; bumping
  `PARSER_VERSION` invalidates exactly the affected cards and replaces their row
  on upsert without accumulating redundant historical rows.
* `snapshots` — a coverage number per run, so progress is tracked over time.
* `handled_templates` — which processing-list templates a handler now claims,
  the durable shared backlog ledger across waves / subagents / machines.

This is a pure engineering-side service: it may import `parser/oracle`, but
nothing in `parser/oracle` imports it (the front-end security boundary holds).
"""

from __future__ import annotations

import dataclasses
import functools
import hashlib
import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional, Union

from mtg_analyzer.config import DATA_DIR
from mtg_analyzer.parser.oracle.gate import PARSER_VERSION, _parse_cache_key

#: Scryfall `legalities.commander` values that count as "in the Commander
#: card pool" for measurement purposes. "restricted" is included for
#: completeness (Scryfall's vocabulary allows it for some formats) even
#: though Commander itself has no restricted list today; "banned"/
#: "not_legal" are excluded. Same field `scripts/update_ban_lists.py`'s
#: `live_banned_names` reads off `RawCardStore` raw data.
COMMANDER_LEGAL_STATUSES = frozenset({"legal", "restricted"})

#: Default on-disk location for the persistent engineering ledger. Under
#: DATA_DIR (persistent user/engineering data), NOT CACHE_DIR (disposable,
#: schema-wiped) — see module docstring.
DEFAULT_COVERAGE_DB_PATH = DATA_DIR / "coverage.db"

#: Verdict a card gets in the ledger. MODELED/UNMODELED/NEVER_SUPPORTED come
#: straight from the parser (`gate.ParseResult.coverage`, lowercased); AUTHORED
#: means the card is hand-registered in `card_registry` and therefore
#: *behaves* even if the parser alone leaves it UNMODELED.
MODELED = "modeled"
UNMODELED = "unmodeled"
NEVER_SUPPORTED = "never_supported"
AUTHORED = "authored"

#: Behaviour-evidence levels of a covered card (ENG-74), weakest first; `evidence_rank` orders them. A covered card
#: with no valid `card_evidence` row is `parsed`. `bound` = `bind_from_catalogue` ran on every bound face;
#: `executed` = the smoke tier played it (scripts/behaviour_evidence.py).
EVIDENCE_PARSED = "parsed"
EVIDENCE_BOUND = "bound"
EVIDENCE_EXECUTED = "executed"
EVIDENCE_LEVELS = (EVIDENCE_PARSED, EVIDENCE_BOUND, EVIDENCE_EXECUTED)


def evidence_rank(level: str) -> int:
    """Position of ``level`` in `EVIDENCE_LEVELS` (a larger rank is stronger evidence); unknown levels raise."""
    return EVIDENCE_LEVELS.index(level)


#: Generation of the engine the evidence was recorded against (ENG-78). `evidence_hash` sees a change of a card's own
#: specs, not a change of the shared engine code that runs them. Raise this when an engine change may alter how already
#: played cards behave broadly (stack, layers, combat, choice plumbing), or to force a periodic full smoke run; every
#: `card_evidence` row then expires at once.
EVIDENCE_EPOCH = 1
#: `AbilitySpec` / `EffectSpec` fields that do not reach the bound behaviour: the printed wording and the provenance
#: stamp, which embeds PARSER_VERSION.
_NON_BEHAVIOUR_FIELDS = frozenset({"raw_text", "parser"})


_SCHEMA = """
CREATE TABLE IF NOT EXISTS card_coverage (
    name           TEXT PRIMARY KEY COLLATE NOCASE,
    content_hash   TEXT NOT NULL,
    parser_version TEXT NOT NULL,
    coverage       TEXT NOT NULL,   -- parser verdict: 'modeled' | 'unmodeled' | 'never_supported'
    source         TEXT NOT NULL,   -- 'parser' | 'authored'
    covered        INTEGER NOT NULL,-- 1 if the card behaves (modeled OR authored)
    unclaimed      TEXT NOT NULL,   -- JSON list[str] of unclaimed clause seeds
    updated_at     TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_card_coverage_hash ON card_coverage (content_hash);
CREATE INDEX IF NOT EXISTS idx_card_coverage_covered ON card_coverage (covered);

-- Behaviour evidence per covered card (ENG-74). Additive and separate from card_coverage, whose INSERT OR REPLACE
-- upsert would reset these columns. A row counts only while its content_hash equals the card's current
-- `evidence_hash` (ENG-78): what the engine binds for the card, not PARSER_VERSION.
CREATE TABLE IF NOT EXISTS card_evidence (
    name         TEXT PRIMARY KEY COLLATE NOCASE,
    content_hash TEXT NOT NULL,
    level        TEXT NOT NULL,     -- 'parsed' | 'bound' | 'executed' (EVIDENCE_LEVELS)
    detail       TEXT NOT NULL,     -- why the card did not reach a higher level (e.g. the bind error); '' otherwise
    updated_at   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS snapshots (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    taken_at       TEXT NOT NULL,
    parser_version TEXT NOT NULL,
    total          INTEGER NOT NULL,
    covered        INTEGER NOT NULL,
    fraction       REAL NOT NULL,
    top_templates  TEXT NOT NULL    -- JSON list[[template, cards]]
);

CREATE TABLE IF NOT EXISTS handled_templates (
    template   TEXT PRIMARY KEY,
    handler    TEXT NOT NULL DEFAULT '',
    handled_at TEXT NOT NULL
);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def content_hash(card: object, parser_version: str = PARSER_VERSION) -> str:
    """Stable hash of the parser's content signature + PARSER_VERSION + whether
    the card is hand-`AUTHORED`.

    Uses `gate._parse_cache_key` so the ledger keys on *exactly* the fields the
    parser reads — a card whose text changes (or a parser-version bump) yields a
    new hash and is transparently re-measured, while an unchanged card is reused.

    The registration flag has to be part of the key because "covered" means
    parser-`MODELED` **or** hand-`AUTHORED` (`scripts/coverage_report.py`):
    hand-authoring a card in `game/card_catalogue` changes its coverage
    without touching a single field the parser reads, so keying on the parse
    signature alone would silently reuse a stale "uncovered" row forever — and
    the only workaround would be bumping `PARSER_VERSION` for a change the
    parser had no part in, invalidating all 34k rows to re-measure a handful.
    """
    from ..game.card_registry import is_authored_card, is_registered  # function-scoped: import cycle
    from ..parser.oracle.gate import castable_back_half

    authored = "1" if is_authored_card(card) else "0"
    # BUG-86: hand-authoring a card's other half changes the card-level verdict without touching a parsed field.
    back = castable_back_half(card)
    authored += "1" if back is not None and is_registered(back.name) else "0"
    key = (parser_version, authored) + tuple(str(part) for part in _parse_cache_key(card))
    return hashlib.sha1("␟".join(key).encode("utf-8")).hexdigest()


def _canonical(value: object) -> object:
    """``value`` as JSON-ready data with a stable order: dataclasses by field (minus `_NON_BEHAVIOUR_FIELDS`), sets
    sorted, and any other object by its type name, never by a ``repr`` that could hold a memory address."""
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {f.name: _canonical(getattr(value, f.name)) for f in dataclasses.fields(value)
                if f.name not in _NON_BEHAVIOUR_FIELDS}
    if isinstance(value, dict):
        return {str(k): _canonical(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_canonical(v) for v in value]
    if isinstance(value, (set, frozenset)):
        return sorted(json.dumps(_canonical(v), sort_keys=True) for v in value)
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return f"{type(value).__module__}.{type(value).__qualname__}"


@functools.lru_cache(maxsize=None)
def _catalogue_source(name: str) -> str:
    """Digest of the hand-authored module(s) behind a registered card name: the card file and its ``*_runtime``
    siblings. An authored card's behaviour may live in runtime code its specs only name."""
    from ..game.card_registry.core import authored_source_files  # function-scoped: import cycle

    digest = hashlib.sha1()
    for path in authored_source_files(name):
        digest.update(path.read_bytes())
    return digest.hexdigest()


def evidence_hash(card: object) -> str:
    """Key of a behaviour-evidence row (ENG-78): what the engine binds for ``card``.

    `content_hash` embeds PARSER_VERSION, so one parser bump expired the evidence of every card although almost none
    changed. This key covers the printed characteristics the engine reads, the canonical specs of each face it binds,
    the source of the card's hand-authored module if it has one, and `EVIDENCE_EPOCH`. A parser change that leaves a
    card's specs alone keeps its evidence; a change of its specs, text-derived data or authored code expires it."""
    from ..game.card_registry import specs_for  # function-scoped: import cycle
    from ..parser.oracle.gate import castable_back_half

    faces = []
    for face in (card, castable_back_half(card)):
        if face is None:
            continue
        name = getattr(face, "name", "") or ""
        faces.append([
            name, getattr(face, "type_line", "") or "", getattr(face, "mana_cost_string", "") or "",
            getattr(face, "layout", "") or "", sorted(getattr(face, "keywords", None) or ()),
            [str(getattr(face, key, None)) for key in ("power", "toughness", "loyalty", "defense")],
            [_canonical(spec) for spec in specs_for(face)], _catalogue_source(name),
        ])
    payload = json.dumps([EVIDENCE_EPOCH, faces], sort_keys=True, ensure_ascii=False)
    return hashlib.sha1(payload.encode("utf-8")).hexdigest()


class CoverageRow:
    """A stored per-card coverage result (lightweight, not a dataclass on purpose)."""

    __slots__ = ("content_hash", "name", "parser_version", "coverage", "source", "covered", "unclaimed")

    def __init__(self, content_hash, name, parser_version, coverage, source, covered, unclaimed):
        self.content_hash = content_hash
        self.name = name
        self.parser_version = parser_version
        self.coverage = coverage
        self.source = source
        self.covered = bool(covered)
        self.unclaimed = unclaimed


class CoverageDatabase:
    """Persistent engineering ledger for card-modeling coverage."""

    def __init__(self, db_path: Union[str, Path] = DEFAULT_COVERAGE_DB_PATH) -> None:
        if db_path != ":memory:":
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        # Same threading posture as CardDatabase: a single instance may be
        # touched from multiple threads, so serialize with a lock.
        self._connection = sqlite3.connect(str(db_path), check_same_thread=False)
        self._lock = threading.Lock()
        with self._lock:
            self._ensure_schema()

    def _ensure_schema(self) -> None:
        info = self._connection.execute("PRAGMA table_info(card_coverage)").fetchall()
        if info:
            # col format: (cid, name, type, notnull, dflt_value, pk)
            pk_col = next((col[1] for col in info if col[5] == 1), None)
            if pk_col == "content_hash":
                self._migrate_legacy_schema()
        self._connection.executescript(_SCHEMA)
        self._connection.commit()

    def _migrate_legacy_schema(self) -> None:
        """Migrate legacy card_coverage (PK content_hash) to new (PK name)."""
        latest_version_row = self._connection.execute(
            "SELECT parser_version FROM snapshots ORDER BY id DESC LIMIT 1"
        ).fetchone()
        latest_version = latest_version_row[0].split("-")[0] if latest_version_row else None

        self._connection.execute("""
            CREATE TABLE card_coverage_v2 (
                name           TEXT PRIMARY KEY COLLATE NOCASE,
                content_hash   TEXT NOT NULL,
                parser_version TEXT NOT NULL,
                coverage       TEXT NOT NULL,
                source         TEXT NOT NULL,
                covered        INTEGER NOT NULL,
                unclaimed      TEXT NOT NULL,
                updated_at     TEXT NOT NULL
            );
        """)
        if latest_version:
            self._connection.execute("""
                INSERT OR REPLACE INTO card_coverage_v2 (
                    name, content_hash, parser_version, coverage, source, covered, unclaimed, updated_at
                )
                SELECT name, content_hash, parser_version, coverage, source, covered, unclaimed, updated_at
                FROM card_coverage
                WHERE parser_version = ?;
            """, (latest_version,))

        migrated_cnt = self._connection.execute("SELECT COUNT(*) FROM card_coverage_v2").fetchone()[0]
        if migrated_cnt < 1000:
            self._connection.execute("""
                INSERT OR IGNORE INTO card_coverage_v2 (
                    name, content_hash, parser_version, coverage, source, covered, unclaimed, updated_at
                )
                SELECT name, content_hash, parser_version, coverage, source, covered, unclaimed, updated_at
                FROM card_coverage
                ORDER BY updated_at DESC;
            """)

        self._connection.execute("DROP TABLE card_coverage;")
        self._connection.execute("ALTER TABLE card_coverage_v2 RENAME TO card_coverage;")
        self._connection.execute("DROP INDEX IF EXISTS idx_card_coverage_name;")
        self._connection.execute("DROP INDEX IF EXISTS idx_card_coverage_covered;")
        self._connection.commit()

    def close(self) -> None:
        self._connection.close()

    def __enter__(self) -> "CoverageDatabase":
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    def vacuum(self) -> None:
        """Compact the database file on disk."""
        with self._lock:
            self._connection.execute("VACUUM")

    # -- per-card coverage ------------------------------------------------

    def get(self, chash: str) -> Optional[CoverageRow]:
        with self._lock:
            row = self._connection.execute(
                "SELECT content_hash, name, parser_version, coverage, source, covered, unclaimed "
                "FROM card_coverage WHERE content_hash = ?",
                (chash,),
            ).fetchone()
        if row is None:
            return None
        return CoverageRow(row[0], row[1], row[2], row[3], row[4], row[5], json.loads(row[6]))

    def get_by_name(self, name: str) -> Optional[CoverageRow]:
        with self._lock:
            row = self._connection.execute(
                "SELECT content_hash, name, parser_version, coverage, source, covered, unclaimed "
                "FROM card_coverage WHERE name = ? COLLATE NOCASE",
                (name,),
            ).fetchone()
        if row is None:
            return None
        return CoverageRow(row[0], row[1], row[2], row[3], row[4], row[5], json.loads(row[6]))

    def upsert(
        self,
        chash: str,
        name: str,
        coverage: str,
        source: str,
        unclaimed: list[str],
        parser_version: str = PARSER_VERSION,
    ) -> None:
        covered = 1 if (source == "authored" or coverage == MODELED) else 0
        with self._lock:
            self._connection.execute(
                "INSERT OR REPLACE INTO card_coverage "
                "(name, content_hash, parser_version, coverage, source, covered, unclaimed, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (name, chash, parser_version, coverage, source, covered,
                 json.dumps(unclaimed), _now()),
            )
            self._connection.commit()

    def counts(self) -> tuple[int, int]:
        """(total, covered) rows currently in the ledger."""
        with self._lock:
            total = self._connection.execute("SELECT COUNT(*) FROM card_coverage").fetchone()[0]
            covered = self._connection.execute(
                "SELECT COUNT(*) FROM card_coverage WHERE covered = 1"
            ).fetchone()[0]
        return total, covered

    # -- behaviour evidence (ENG-74) --------------------------------------

    def set_evidence(self, name: str, chash: str, level: str, detail: str = "") -> None:
        """Record ``level`` for ``name`` as of `evidence_hash` ``chash`` (replacing its row)."""
        evidence_rank(level)  # closed vocabulary: raises on an unknown level
        with self._lock:
            self._connection.execute(
                "INSERT OR REPLACE INTO card_evidence (name, content_hash, level, detail, updated_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (name, chash, level, detail, _now()),
            )
            self._connection.commit()

    def get_evidence(self, name: str, chash: str) -> Optional[tuple[str, str]]:
        """``(level, detail)`` of ``name``'s evidence row, or ``None`` when absent or recorded for another hash."""
        with self._lock:
            row = self._connection.execute(
                "SELECT level, detail FROM card_evidence WHERE name = ? COLLATE NOCASE AND content_hash = ?",
                (name, chash),
            ).fetchone()
        return (row[0], row[1]) if row else None

    # -- snapshots --------------------------------------------------------

    def record_snapshot(
        self, total: int, covered: int, top_templates: list[tuple[str, int]],
        scope: str = "cache",
    ) -> None:
        """Store one coverage measurement.

        `scope` distinguishes measurements taken over different card sets so
        their progress curves don't interleave in the one `snapshots` table:
        the default ``"cache"`` (the whole ~34k cache) stores the bare
        `PARSER_VERSION`, any other scope (e.g. ``"commander"`` from
        `scripts/coverage_report.py --commander-legal-only`) stores
        ``f"{PARSER_VERSION}-{scope}"`` so a reader can filter on the suffix.
        The column stays a plain string; no schema change.
        """
        fraction = (covered / total) if total else 1.0
        version = PARSER_VERSION if scope == "cache" else f"{PARSER_VERSION}-{scope}"
        with self._lock:
            self._connection.execute(
                "INSERT INTO snapshots "
                "(taken_at, parser_version, total, covered, fraction, top_templates) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (_now(), version, total, covered, fraction,
                 json.dumps([list(t) for t in top_templates])),
            )
            self._connection.commit()

    def latest_snapshots(self, limit: int = 10) -> list[dict]:
        with self._lock:
            rows = self._connection.execute(
                "SELECT taken_at, parser_version, total, covered, fraction "
                "FROM snapshots ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [
            {"taken_at": r[0], "parser_version": r[1], "total": r[2],
             "covered": r[3], "fraction": r[4]}
            for r in rows
        ]

    # -- handled-template ledger -----------------------------------------

    def mark_template_handled(self, template: str, handler: str = "") -> None:
        with self._lock:
            self._connection.execute(
                "INSERT OR REPLACE INTO handled_templates (template, handler, handled_at) "
                "VALUES (?, ?, ?)",
                (template, handler, _now()),
            )
            self._connection.commit()

    def handled_templates(self) -> dict[str, str]:
        with self._lock:
            rows = self._connection.execute(
                "SELECT template, handler FROM handled_templates"
            ).fetchall()
        return {r[0]: r[1] for r in rows}


def read_evidence_levels(db_path: Union[str, Path] = DEFAULT_COVERAGE_DB_PATH) -> Optional[dict[str, tuple[str, str]]]:
    """Every ``card_evidence`` row as ``{lower-cased name: (content_hash, level)}``, in one read-only query.

    Opens the file with SQLite's ``mode=ro`` URI, so it never creates the ledger, its parent directory or a table
    (`CoverageDatabase.__init__` does all three). Returns ``None`` when the file or the table is missing or
    unreadable: callers show "unknown", not zero. The caller compares each hash with the card's current
    `evidence_hash` (a stale row is no evidence).
    """
    path = Path(db_path)
    if not path.is_file():
        return None
    try:
        connection = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
        try:
            rows = connection.execute("SELECT name, content_hash, level FROM card_evidence").fetchall()
        finally:
            connection.close()
    except sqlite3.Error:
        return None
    return {name.lower(): (chash, level) for name, chash, level in rows}


def commander_legal_names(store) -> set[str]:
    """Every card name whose raw Scryfall data reports it as part of the
    Commander card pool (`legalities.commander` in `COMMANDER_LEGAL_STATUSES`).

    `store` is a `RawCardStore` (or anything exposing `iter_raw()` yielding
    raw Scryfall dicts — same duck-typed usage as
    `scripts/update_ban_lists.py`'s `live_banned_names`, whose exact
    `legalities` field-reading pattern this mirrors). This is a name-set for
    ad-hoc measurement/filtering only — not a persistent table, and not the
    deck-level legality check in `commander_legality.py`, which is a
    different, structural concern.
    """
    return {
        data["name"]
        for data in store.iter_raw()
        if (data.get("legalities") or {}).get("commander") in COMMANDER_LEGAL_STATUSES
    }
