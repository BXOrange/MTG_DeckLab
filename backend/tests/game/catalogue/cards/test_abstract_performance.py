"""Abstract Performance: a face-down and a face-up pile, an opponent chooses (PAR-330 replaced the auto-resolving special)."""

from __future__ import annotations

from mtg_analyzer.game.card_registry import _REGISTRY, is_registered, specs_for
from mtg_analyzer.models.cards.card import Card


def _ap_card():
    return Card(id="ap", name="Abstract Performance", type_line="Sorcery", is_sorcery=True,
                oracle_text="Exile the top four cards of your library in a face-down pile, then exile the top four cards "
                            "of your library in a face-up pile. An opponent chooses one of those piles.")


def test_registered_and_composes_existing_pile_type():
    assert is_registered("Abstract Performance")
    spec = _REGISTRY["abstract performance"]()[0]
    spec.validate()
    assert spec.effects[0].type == "reveal_split_piles"
    assert spec.effects[0].params["fate"] == "graveyard_cast_other_rest_hand"


def test_specs_for_real_card():
    assert specs_for(_ap_card())
