"""BUG-93: a refused keyword unclaims its own printed line, in normalized form, never a neighbouring line that merely
shares the word ("Equipped creature ..." is not the "Equip" line)."""
from mtg_analyzer.models.cards.card import Card
from mtg_analyzer.parser.oracle import parse_oracle
from mtg_analyzer.parser.oracle.catalogue.keywords import _clause_for


def test_a_keyword_is_a_whole_word_when_its_line_is_located():
    text = "Equipped creature gets +10/+0 and has vigilance.\nEquip legendary creature {2}"
    assert _clause_for(text, "Equip") == "Equip legendary creature {2}"
    assert _clause_for("Overloaded things\nOverload {1}{U}", "Overload") == "Overload {1}{U}"


def test_the_refused_equip_line_is_the_unclaimed_one():
    card = Card(id="t", name="Zzz Blade", type_line="Legendary Artifact — Equipment", keywords=["Equip"],
                oracle_text="Equipped creature gets +10/+0 and has vigilance.\nEquip legendary creature {2}")
    result = parse_oracle(card)
    assert not result.modeled  # a restricted equip has no cost the binder can carry, so the card stays unclaimed
    assert result.unclaimed == ["equip legendary creature {2}"]
