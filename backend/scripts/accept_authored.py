#!/usr/bin/env python3
"""PAR-353 acceptance gate: one PASS/FAIL line per hand-authored catalogue card, non-zero exit on any failure.

Checks per card, in order (the first failing check is the one reported; later ones still run so a batch reports
everything wrong at once):

  authored  the card has a catalogue entry (`is_authored_card`): a `.py` module or a declarative JSON shard (ENG-80)
  frames    every spec the factory returns validates (`AbilitySpec.validate`) and stays inside its effect type's
            declared frame (`parser/oracle/frame_check.frame_violations`)
  bind      `bind_from_catalogue` binds a `GameObject` of the card without raising
  execute   `smoke_modeled.smoke_card` plays the card once on the standard board: a crash, a refused offered action or an
            unanswered choice FAILS. `no_op` / `unreached` / `skipped_kind` / `not_castable` are warnings (a condition the
            standard board does not meet, a keyword-only card) and FAIL only under `--strict`.
  test      the card's test passes: the `--test` argument if given, else the files that name the card (the module's
            `tests/game/catalogue/cards/test_<slug>.py`, then any test file that mentions the card name).

A card that needs more than a small engine hook (about 30 lines with its test) is not fixed here: log it as
`needs: <mechanism>` in the batch report (PAR-353 rule 4).

Usage (from backend/, venv active):
  python scripts/accept_authored.py "Card A" "Card B" ...
  python scripts/accept_authored.py --test "Card A=tests/test_x.py::test_a" "Card A"     # explicit test per card
  python scripts/accept_authored.py --no-tests ...    # checks 1-4 only (fast, no pytest)
  python scripts/accept_authored.py --strict ...      # warnings fail too
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))

from scripts import smoke_modeled as sm  # noqa: E402

CHECKS = ("authored", "frames", "bind", "execute", "test")
PASS, FAIL, WARN, SKIP = "pass", "fail", "warn", "skip"
#: Smoke outcomes that prove the card's abilities did not run to completion: a gate failure, not a triage note.
SMOKE_FAILURES = (sm.EXCEPTION, sm.PENDING_CHOICE)
#: Where the per-card tests of the catalogue live (`hand-author-card` scaffold), relative to backend/.
CARD_TEST_DIR = Path("tests/game/catalogue/cards")
TESTS_ROOT = Path("tests")
#: Wall-clock ceiling of one pytest invocation of the gate (seconds).
TEST_TIMEOUT_SECONDS = 600


@dataclass
class Check:
    name: str
    status: str
    detail: str = ""


@dataclass
class CardReport:
    name: str
    checks: list[Check] = field(default_factory=list)

    def add(self, name: str, status: str, detail: str = "") -> None:
        self.checks.append(Check(name, status, detail))

    @property
    def failures(self) -> list[Check]:
        return [c for c in self.checks if c.status == FAIL]

    @property
    def passed(self) -> bool:
        return not self.failures


def _factory_specs(card: Any) -> list[Any]:
    from mtg_analyzer.game.card_registry import specs_for
    return specs_for(card, include_granted=False)


def check_authored(card: Any, report: CardReport) -> bool:
    import mtg_analyzer.game.card_catalogue  # noqa: F401  (registers every hand-authored card)
    from mtg_analyzer.game.card_registry import is_authored_card
    if is_authored_card(card):
        report.add("authored", PASS)
        return True
    report.add("authored", FAIL, "no catalogue entry registered under this card's name")
    return False


def check_frames(card: Any, report: CardReport) -> None:
    from mtg_analyzer.parser.oracle import frame_check
    try:
        specs = _factory_specs(card)
        problems: list[str] = []
        for spec in specs:
            try:
                spec.validate()
            except Exception as exc:  # noqa: BLE001
                problems.append(f"validate: {exc}")
            problems += [f"{t}.{k}: {why}" for t, k, why in
                         frame_check.frame_violations([spec.effects, spec.modes, spec.trigger])]
    except Exception as exc:  # noqa: BLE001
        report.add("frames", FAIL, f"factory raised {type(exc).__name__}: {exc}")
        return
    if problems:
        report.add("frames", FAIL, "; ".join(dict.fromkeys(problems))[:300])
    else:
        report.add("frames", PASS, f"{len(specs)} spec(s)")


def check_bind(card: Any, report: CardReport) -> None:
    from mtg_analyzer.game.binding.core import bind_from_catalogue
    from mtg_analyzer.models import GameObject, Zone
    try:
        obj = GameObject(card, owner_id=sm.ACTOR, zone=Zone.HAND)
        obj.controller_id = sm.ACTOR
        bind_from_catalogue(obj)
        report.add("bind", PASS)
    except Exception as exc:  # noqa: BLE001
        report.add("bind", FAIL, f"{type(exc).__name__}: {exc}"[:300])


def check_execute(card: Any, report: CardReport, strict: bool) -> None:
    result = sm.smoke_with_timeout(card)
    detail = f"{result.outcome}: {result.detail}"[:300] if result.detail else result.outcome
    if result.outcome == sm.OK:
        report.add("execute", PASS, "ok")
    elif result.outcome in SMOKE_FAILURES or strict:
        report.add("execute", FAIL, detail)
    else:
        report.add("execute", WARN, detail)


def _slug(card_name: str) -> str:
    from mtg_analyzer.game.card_registry.core import authored_source_files
    files = authored_source_files(card_name)
    return files[0].stem if files else re.sub(r"[^a-z0-9]+", "_", card_name.lower()).strip("_")


def find_test_files(card_name: str) -> list[str]:
    """Test files that cover ``card_name``: its scaffold test module, else every test file naming the card."""
    own = CARD_TEST_DIR / f"test_{_slug(card_name)}.py"
    if (BACKEND / own).is_file():
        return [str(own)]
    needle = card_name.split("//")[0].strip().lower()
    return sorted(str(p.relative_to(BACKEND)) for p in (BACKEND / TESTS_ROOT).rglob("test_*.py")
                  if needle in p.read_text(encoding="utf-8", errors="ignore").lower())


def run_pytest(targets: list[str]) -> dict[str, tuple[bool, str]]:
    """Run each distinct target in one pytest process; returns ``target -> (passed, detail)``. A target is a test file
    or a ``file::node`` id; a file passes when no failing node id starts with it."""
    if not targets:
        return {}
    cmd = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "--tb=line", "-rfE", *targets]
    try:
        proc = subprocess.run(cmd, cwd=BACKEND, capture_output=True, text=True, timeout=TEST_TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired:
        return {t: (False, f"pytest timeout after {TEST_TIMEOUT_SECONDS}s") for t in targets}
    failed = [m.group(1) for m in re.finditer(r"^(?:FAILED|ERROR) (\S+)", proc.stdout, re.M)]
    tail = proc.stdout.strip().splitlines()[-1:] or [""]
    def same_file(node: str, target: str) -> bool:
        # pytest prints node ids relative to its rootdir; compare resolved file paths, then the node part.
        node_file, _, node_id = node.partition("::")
        target_file, _, target_id = target.partition("::")
        if (BACKEND / node_file).resolve() != (BACKEND / target_file).resolve():
            return False
        return not target_id or node_id.startswith(target_id)

    out: dict[str, tuple[bool, str]] = {}
    for target in targets:
        mine = [f for f in failed if same_file(f, target)]
        if mine:
            out[target] = (False, f"{len(mine)} failing: {mine[0]}")
        elif proc.returncode != 0 and not failed:
            out[target] = (False, f"pytest exit {proc.returncode}: {tail[0]}"[:300])
        else:
            out[target] = (True, tail[0])
    return out


def accept(cards: dict[str, Any], tests: Optional[dict[str, list[str]]] = None, *, run_tests: bool = True,
           strict: bool = False) -> list[CardReport]:
    """Run the gate on ``cards`` (name -> `Card`; a `None` card means it is missing from the cache). ``tests`` maps a
    name to explicit pytest targets; a card without an entry has its test files discovered."""
    reports: list[CardReport] = []
    for name, card in cards.items():
        report = CardReport(name)
        reports.append(report)
        if card is None:
            report.add("authored", FAIL, "card not found in the card cache")
            continue
        if check_authored(card, report):
            check_frames(card, report)
            check_bind(card, report)
            check_execute(card, report, strict)
    if run_tests:
        wanted: dict[str, list[str]] = {}
        for report in reports:
            if cards[report.name] is None or any(c.name == "authored" and c.status == FAIL for c in report.checks):
                continue
            targets = (tests or {}).get(report.name) or find_test_files(report.name)
            wanted[report.name] = targets
        verdicts = run_pytest(sorted({t for ts in wanted.values() for t in ts}))
        for report in reports:
            if report.name not in wanted:
                continue
            targets = wanted[report.name]
            if not targets:
                report.add("test", FAIL, "no test file names this card")
                continue
            bad = [(t, verdicts[t][1]) for t in targets if not verdicts[t][0]]
            if bad:
                report.add("test", FAIL, f"{bad[0][0]}: {bad[0][1]}"[:300])
            else:
                report.add("test", PASS, ", ".join(targets))
    return reports


def _parse_tests(values: list[str]) -> dict[str, list[str]]:
    mapping: dict[str, list[str]] = {}
    for value in values:
        name, sep, target = value.partition("=")
        if not sep or not target:
            raise SystemExit(f"--test expects 'Card Name=path[::node]', got {value!r}")
        mapping.setdefault(name.strip(), []).append(target.strip())
    return mapping


def format_report(reports: list[CardReport]) -> str:
    lines = []
    for r in reports:
        if r.passed:
            warns = [c for c in r.checks if c.status == WARN]
            note = f"  (warn {warns[0].name}: {warns[0].detail})" if warns else ""
            lines.append(f"PASS  {r.name}{note}")
        else:
            first = r.failures[0]
            more = f" (+{len(r.failures) - 1} more)" if len(r.failures) > 1 else ""
            lines.append(f"FAIL  {r.name}  [{first.name}] {first.detail}{more}")
    failed = sum(not r.passed for r in reports)
    lines.append(f"{len(reports) - failed}/{len(reports)} passed")
    return "\n".join(lines)


def main(argv: Optional[list[str]] = None) -> int:  # pragma: no cover - thin CLI over `accept`
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("names", nargs="+", help="card names")
    parser.add_argument("--test", action="append", default=[], metavar="CARD=TARGET",
                        help="pytest file or node id for a card (repeatable)")
    parser.add_argument("--no-tests", action="store_true", help="skip the test check")
    parser.add_argument("--strict", action="store_true", help="smoke warnings (no_op, unreached, ...) fail")
    args = parser.parse_args(argv)
    from mtg_analyzer.services.card_database import CardDatabase, DEFAULT_DB_PATH
    started = time.time()
    with CardDatabase(DEFAULT_DB_PATH) as db:
        cards = {name: db.get_card(name) for name in args.names}
    reports = accept(cards, _parse_tests(args.test), run_tests=not args.no_tests, strict=args.strict)
    print(format_report(reports))
    print(f"{time.time() - started:.1f}s")
    return 0 if all(r.passed for r in reports) else 1


if __name__ == "__main__":
    sys.exit(main())
