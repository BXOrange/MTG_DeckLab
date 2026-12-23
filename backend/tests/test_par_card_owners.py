"""Every open Commander-legal card has one open owning ticket (backlog PAR rules, re-plan of 2026-12-23)."""

import re
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / ".claude" / "skills" / "find-fragments" / "scripts"))

import fragment_axes as axes  # noqa: E402  (skill script outside the package)

_BACKLOG = _ROOT / "docs" / "implementation-state" / "BACKLOG.md"


def _open_tickets() -> set[str]:
    """Ids of the tickets the backlog lists as open: "- **PAR-353 · <title>"."""
    return set(re.findall(r"^- \*\*([A-Z]+-\d+) ·", _BACKLOG.read_text(encoding="utf-8"), re.MULTILINE))


def test_every_owner_is_an_open_ticket():
    owners = {axes.DEFAULT_OWNER} | set(axes.CARD_OWNERS.values())
    assert owners <= _open_tickets()


def test_a_card_routed_to_a_mechanism_belongs_to_that_ticket_even_as_a_candidate(monkeypatch):
    # A stand-in route: the table is empty whenever no MEC ticket owns cards (wave 6 closed the last ones).
    card, ticket = "Some Routed Card", "MEC-0"
    monkeypatch.setitem(axes.CARD_OWNERS, card, ticket)
    assert axes.owner_of(card) == ticket
    assert axes.owner_of(card, {card}) == ticket


def test_every_non_routed_card_belongs_to_the_single_authoring_queue():
    assert axes.owner_of("Some Open Card", {"Some Open Card"}) == axes.DEFAULT_OWNER
    assert axes.owner_of("Some Open Card") == axes.DEFAULT_OWNER


def test_gap_notes_route_nothing():
    assert not set(axes.GAP_NOTES) & set(axes.CARD_OWNERS)
    assert axes.owner_of(next(iter(axes.GAP_NOTES))) == axes.DEFAULT_OWNER
