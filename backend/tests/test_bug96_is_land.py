"""BUG-96: `is_land` follows RULE 205.2a (the card-type word "Land" in the type part of a face), not a substring."""

from __future__ import annotations

import pytest

from mtg_analyzer.game import targeting
from mtg_analyzer.game.effects.life_sacrifice import CurrencyConverterCashOutEffect
from mtg_analyzer.game.game_engine import GameEngine
from mtg_analyzer.models.cards.card import Card
from mtg_analyzer.models.cards.type_line import type_line_has_type, type_line_type_words
from mtg_analyzer.models.game.game_object import GameObject, Zone
from mtg_analyzer.services.scryfall_client import card_from_scryfall_data
from mtg_analyzer.services.token_database import synthesize_token_card

LANDER_RIZZI = "Legendary Artifact Creature — Lander Rogue"
LANDER_TOKEN = "Token Artifact — Lander"
DRYAD_ARBOR = "Land Creature — Forest Dryad"
BASIC = "Basic Land — Forest"
MDFC_LINE = "Instant // Land"


def _scry(name: str, type_line: str, **extra) -> Card:
    return card_from_scryfall_data({"id": name, "name": name, "type_line": type_line, "cmc": 0,
                                    "layout": "normal", **extra})


@pytest.mark.parametrize("line, expected", [
    (LANDER_RIZZI, False), (LANDER_TOKEN, False), (DRYAD_ARBOR, True), (BASIC, True),
    ("Land", True), ("Artifact Land — Lander", True), (MDFC_LINE, True), ("", False), (None, False),
])
def test_type_line_helper_reads_type_words_only(line, expected) -> None:
    assert type_line_has_type(line, "land") is expected


def test_helper_excludes_subtypes() -> None:
    assert "lander" not in type_line_type_words(LANDER_RIZZI)
    assert type_line_type_words(LANDER_RIZZI) == {"legendary", "artifact", "creature"}


def test_import_marks_lander_rizzi_as_not_a_land() -> None:
    assert not _scry("Lander Rizzi", LANDER_RIZZI).is_land


def test_import_keeps_real_lands() -> None:
    assert _scry("Forest", BASIC).is_land
    assert _scry("Dryad Arbor", DRYAD_ARBOR).is_land


def test_synthesized_lander_token_is_not_a_land() -> None:
    token = synthesize_token_card("Lander", subtypes=["Lander"], is_artifact=True)
    assert token.type_line == LANDER_TOKEN
    assert not token.is_land
    assert type_line_has_type(token.type_line, "land") is False


def test_synthesized_land_creature_token_is_a_land() -> None:
    token = synthesize_token_card("Dryad", power=1, toughness=1, colors=["G"], subtypes=["Forest", "Dryad"],
                                  is_land=True)
    assert token.is_land and token.is_creature


def _mdfc(back_line: str) -> Card:
    return _scry("Front // Back", f"Instant // {back_line}", layout="modal_dfc", card_faces=[
        {"name": "Front", "type_line": "Instant", "oracle_text": ""},
        {"name": "Back", "type_line": back_line, "oracle_text": ""},
    ])


def test_mdfc_back_face_land_is_a_land() -> None:
    card = _mdfc("Land")
    assert not card.is_land
    assert card.back_face().is_land


def test_mdfc_back_face_lander_is_not_a_land() -> None:
    assert not _mdfc("Artifact \u2014 Lander").back_face().is_land


def test_stale_cached_flag_is_not_trusted_on_load() -> None:
    blob = _scry("Lander Rizzi", LANDER_RIZZI).to_dict()
    blob["is_land"] = True  # what the pre-fix cache stored
    assert not Card.from_dict(blob).is_land


def test_stale_false_flag_on_a_real_land_is_corrected() -> None:
    blob = _scry("Forest", BASIC).to_dict()
    blob["is_land"] = False
    assert Card.from_dict(blob).is_land


def _engine() -> GameEngine:
    filler = _scry("Filler", "Creature — Bear")
    return GameEngine.new_game([(seat, seat.upper(), [filler] * 3) for seat in ("p1", "p2")],
                               starting_life=20, starting_hand=0)


def _cash_out(type_line: str) -> list[str]:
    engine = _engine()
    obj = GameObject(_scry("Exiled", type_line), owner_id="p1", zone=Zone.EXILE)
    engine.state.player_by_id("p1").exile.append(obj)
    CurrencyConverterCashOutEffect(source=None)._cash_out(engine.rules.context, obj)
    return [o.name for o in engine.state.battlefield]


def test_currency_converter_gives_a_rogue_for_a_lander_not_a_treasure() -> None:
    assert _cash_out(LANDER_RIZZI) == ["Rogue"]


def test_currency_converter_still_gives_a_treasure_for_a_land() -> None:
    assert _cash_out(DRYAD_ARBOR) == ["Treasure"]


def test_graveyard_nonland_permanent_frame_offers_lander_rizzi() -> None:
    engine = _engine()
    rizzi = GameObject(_scry("Lander Rizzi", LANDER_RIZZI), owner_id="p1", zone=Zone.GRAVEYARD)
    forest = GameObject(_scry("Forest", BASIC), owner_id="p1", zone=Zone.GRAVEYARD)
    engine.state.player_by_id("p1").graveyard.extend([rizzi, forest])
    assert targeting.graveyard_card_matches("any_graveyard_nonland_permanent", rizzi)
    assert not targeting.graveyard_card_matches("any_graveyard_nonland_permanent", forest)
    spec = targeting.TargetSpec(kind="any_graveyard_nonland_permanent")
    offered = {t.get("id") or t.get("instance_id") for t in targeting.legal_targets(engine.state, "p1", spec)}
    assert rizzi.instance_id in offered and forest.instance_id not in offered


def test_schema_upgrade_from_before_the_derivation_keeps_the_cache(tmp_path) -> None:
    """Blob format is unchanged (BUG-96), so the pre-fix schema hash must not wipe a user's card cache."""
    import sqlite3

    from mtg_analyzer.services.card_database import _IS_LAND_DERIVE_PREDECESSOR, CardDatabase
    from mtg_analyzer.services.schema_version import write_schema_hash

    path = tmp_path / "cards.db"
    with CardDatabase(path) as db:
        db.save_card(_scry("Lander Rizzi", LANDER_RIZZI))
    with sqlite3.connect(path) as conn:
        write_schema_hash(conn, _IS_LAND_DERIVE_PREDECESSOR)
    with CardDatabase(path) as db:
        loaded = db.get_card("Lander Rizzi")
        assert loaded is not None and not loaded.is_land
        assert db.schema_migrated and not db.schema_reset
