"""Every scan package of open sentences has one open ticket (backlog completeness rule, re-cut of 2026-12-16)."""

import re
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / ".claude" / "skills" / "find-fragments" / "scripts"))

import fragment_axes as axes  # noqa: E402  (skill script outside the package)

_BACKLOG = _ROOT / "docs" / "implementation-state" / "BACKLOG.md"


def _open_tickets() -> set[str]:
    """Ids of the tickets the backlog lists as open: "- **PAR-339 · <title>"."""
    return set(re.findall(r"^- \*\*([A-Z]+-\d+) ·", _BACKLOG.read_text(encoding="utf-8"), re.MULTILINE))


def test_every_package_has_exactly_one_owner():
    assert axes.all_packages() == set(axes.PACKAGE_OWNERS)
    assert not axes.PARKED_PACKAGES & set(axes.PACKAGE_OWNERS)


def test_every_owner_is_an_open_ticket():
    assert set(axes.PACKAGE_OWNERS.values()) <= _open_tickets()
    assert set(axes.CARD_OWNERS.values()) <= _open_tickets()


def test_a_card_is_closed_by_the_last_of_the_tickets_it_needs():
    packages = {axes.TICKET_CONDITIONS, axes.TICKET_AMOUNTS}
    assert axes.closing_ticket(packages) == axes.PACKAGE_OWNERS[axes.TICKET_CONDITIONS]
    assert axes.closing_ticket({axes.PARKED_UN_SETS}) is None
