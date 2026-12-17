"""BUG-104: a keyword line claims only the parts it can read, and "trample over planeswalkers" is one of them (RULE 702.19c).

`segmenter._KEYWORD_TOKEN_RE` anchored only the keyword word and ended in a greedy ``.*$``, so "trample over planeswalkers"
was claimed as a plain "trample" token and the card counted as MODELED with the rest of the line dropped unseen. A flag
keyword now carries no tail (except Partner's named variants) and a number keyword only its N or X; the variant is its own
keyword in the closed RULE 702 vocabulary.
"""

from __future__ import annotations

import pytest

from mtg_analyzer.models.cards.card import Card
from mtg_analyzer.parser.oracle.catalogue.keywords import KEYWORDS, KeywordShape, keyword_slug, parse_keywords
from mtg_analyzer.parser.oracle.gate import UNMODELED, parse_oracle
from mtg_analyzer.parser.oracle.normalize import normalize
from mtg_analyzer.parser.oracle.segmenter import is_keyword_line
from mtg_analyzer.parser.oracle.segmenter.keyword_and_trigger_conditions import is_keyword_token

THRASTA = (
    "This spell costs {3} less to cast for each other spell cast this turn.\n"
    "Trample, haste\n"
    "Trample over planeswalkers (This creature can deal excess combat damage to the controller of the planeswalker it's attacking.)\n"
    "Thrasta has hexproof as long as it entered this turn."
)


def _card(name, text, keywords, **kw):
    return Card(id=name, name=name, type_line=kw.pop("type_line", "Creature — Dinosaur"), is_creature=True, power=7, toughness=7,
                oracle_text=text, keywords=list(keywords), **kw)


def _keyword_names(card):
    return [(s.keyword or {}).get("name") for s in parse_keywords(card)]


def test_trample_over_planeswalkers_is_a_flag_keyword_of_rule_702_19():
    row = KEYWORDS[keyword_slug("Trample over planeswalkers")]
    assert row.slug == "trample_over_planeswalkers" and row.shape is KeywordShape.FLAG and row.rule == "702.19"


def test_thrasta_comes_out_as_trample_haste_and_the_variant():
    """Scryfall lists only Haste and Trample for Thrasta; the printed line supplies the variant."""
    card = _card("Thrasta, Tempest's Roar", THRASTA, ["Haste", "Trample"])
    assert sorted(_keyword_names(card)) == ["haste", "trample", "trample_over_planeswalkers"]
    result = parse_oracle(card)
    assert result.modeled


def test_a_card_printing_only_the_variant_has_no_plain_trample():
    """Kevin, Questing Dragon's line, with Scryfall's folded "Trample"."""
    card = _card("Kevin", "Flying, mountainwalk, rampage 2, bushido 2, trample over planeswalkers", ["Flying", "Trample"])
    names = _keyword_names(card)
    assert "trample_over_planeswalkers" in names and "trample" not in names and "flying" in names


def test_plain_trample_is_still_read_and_a_grant_is_not_a_printed_variant():
    assert _keyword_names(_card("Rhino", "Trample", ["Trample"])) == ["trample"]
    grant = _card("Lord", "Other creatures you control have flying, trample over planeswalkers.", [])
    assert "trample_over_planeswalkers" not in _keyword_names(grant)


@pytest.mark.parametrize("line", [
    "trample over planeswalkers",
    "trample, haste",
    "flying, mountainwalk, rampage 2, bushido 2, trample over planeswalkers",
    "flying; banding",  # old printings separate keywords with a semicolon: each part is a keyword
    "partner with trynn, champion of freedom",
    "partner—friends forever",
    "devour 2",
    "crew 3",
    "protection from red, from blue",
])
def test_real_keyword_lines_are_still_keyword_lines(line):
    assert is_keyword_line(line)


@pytest.mark.parametrize("line", [
    "trample but not over planeswalkers",       # a keyword part whose tail no keyword reads
    "flying, trample except while blocking",
    "haste and the rest of this line",
    "vigilance; first strike for one turn",
    "devour a creature",                        # a number keyword with a non-number tail
])
def test_an_unknown_part_keeps_the_line_unclaimed(line):
    assert not is_keyword_line(line)


def test_an_unknown_part_keeps_the_card_unmodeled():
    card = _card("Odd Dinosaur", "Trample, haste\nTrample but not over planeswalkers", ["Trample", "Haste"])
    result = parse_oracle(card)
    assert result.coverage == UNMODELED and not result.modeled
    assert any("trample but not over planeswalkers" in line.lower() for line in result.unclaimed)


def test_tokens_are_judged_one_part_at_a_time():
    assert is_keyword_token("trample over planeswalkers") and is_keyword_token("rampage 2")
    assert not is_keyword_token("trample over creatures")
    assert not is_keyword_token("haste forever")


def test_normalize_drops_the_reminder_text_of_the_variant():
    assert normalize(THRASTA, "Thrasta, Tempest's Roar").splitlines()[2] == "trample over planeswalkers"


# -- the number keywords whose tail the old claim silently dropped ---------------------------------------------


@pytest.mark.parametrize(("name", "line", "quality", "n"), [
    ("Famished Worldsire", "Devour land 3", "land", 3),
    ("Feasting Hobbit", "Devour Food 3", "food", 3),
    ("Caprichrome", "Devour artifact 1", "artifact", 1),
])
def test_devour_names_what_it_sacrifices(name, line, quality, n):
    """RULE 702.82a: "Devour [quality] N". The quality used to be dropped, devouring creatures for the wrong creatures."""
    card = _card(name, line, ["Devour"])
    [devour] = [s.keyword for s in parse_keywords(card)]
    assert devour == {"name": "devour", "n": n, "quality": quality}
    assert parse_oracle(card).modeled


def test_devour_with_a_quality_the_sacrifice_cannot_name_is_not_claimed():
    card = _card("Odd Devourer", "Devour flibbertigibbet 2", ["Devour"])
    assert not parse_oracle(card).modeled
    assert not is_keyword_line("devour instant 2")


def test_plain_devour_and_a_crew_rider_are_still_claimed():
    assert parse_oracle(_card("Mycoloth", "Devour 2", ["Devour"])).modeled
    assert is_keyword_line("crew 1. activate only once each turn.")


def test_modular_sunburst_is_not_a_plain_modular():
    """"Modular--Sunburst" carries no N: claiming it as a bare modular dropped the sunburst count."""
    assert not is_keyword_line("modular—sunburst")
