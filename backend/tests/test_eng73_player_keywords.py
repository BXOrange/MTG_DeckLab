"""ENG-73 M2: `player_hexproof` carries a `keywords` param ("You have hexproof" / "You have shroud"); the former
`player_shroud` type is gone, and the parsed / authored cards behave as before (RULE 702.11b, 702.18b)."""
import pytest

from mtg_analyzer.game import continuous, isa
from mtg_analyzer.game.effects import EffectRegistry
from mtg_analyzer.game.targeting import TargetSpec, legal_targets
from mtg_analyzer.models.game.game_object import Zone
from mtg_analyzer.parser.oracle import parse_oracle
from tests.support.deck_batch import card, filler, game


def _effects(name):
    from mtg_analyzer.config import DB_PATH
    from mtg_analyzer.services.card_database import CardDatabase

    with CardDatabase(DB_PATH) as db:
        printed = db.get_card(name)
    return [e for s in parse_oracle(printed).specs for e in s.effects]


def test_the_retired_type_name_is_gone_and_the_survivor_is_classified():
    assert "player_shroud" not in EffectRegistry._factories and "player_shroud" not in isa.EFFECT_TYPES
    assert isa.classification_of("player_hexproof") is isa.Classification.STATIC


@pytest.mark.parametrize("name,keyword", [
    ("Leyline of Sanctity", "hexproof"), ("Ivory Mask", "shroud"), ("True Believer", "shroud"),
])
def test_the_parser_emits_one_type_with_keywords(name, keyword):
    found = [e for e in _effects(name) if e.type == "player_hexproof"]
    assert found and found[0].params == {"keywords": [keyword]}


def _targets(engine, caster, target_player):
    src = filler(engine, "Src", type_line="Sorcery", zone=Zone.HAND)
    return {t["player_id"] for t in legal_targets(engine.state, caster, TargetSpec(kind="player"), src)}


@pytest.mark.parametrize("name", ["Leyline of Sanctity", "Shalai, Voice of Plenty"])
def test_a_hexproof_player_is_untargetable_by_opponents_only(name):
    engine = game(players=2)
    card(engine, name)
    engine.recompute_continuous_effects()
    assert continuous.player_has_hexproof(engine.state, "p1") and not continuous.player_has_shroud(engine.state, "p1")
    assert "p1" not in _targets(engine, "p2", "p1")
    assert "p1" in _targets(engine, "p1", "p1")


@pytest.mark.parametrize("name", ["Ivory Mask", "True Believer"])
def test_a_shroud_player_is_untargetable_by_everyone(name):
    engine = game(players=2)
    card(engine, name)
    engine.recompute_continuous_effects()
    assert continuous.player_has_shroud(engine.state, "p1") and not continuous.player_has_hexproof(engine.state, "p1")
    assert "p1" not in _targets(engine, "p2", "p1") and "p1" not in _targets(engine, "p1", "p1")
    assert "p2" in _targets(engine, "p1", "p2")


@pytest.mark.parametrize("keywords", [["flying"], ["protection"], ["hexproof", "flying"], []])
def test_an_unknown_keyword_or_an_empty_list_is_rejected(keywords):
    with pytest.raises(ValueError, match="player_hexproof keywords"):
        EffectRegistry.create("player_hexproof", {"keywords": keywords})


def test_an_absent_keywords_param_means_hexproof():
    assert EffectRegistry.create("player_hexproof", {}).params["keywords"] == ["hexproof"]
    assert EffectRegistry.create("player_hexproof", {"keywords": ["hexproof", "shroud"]}).params["keywords"] == ["hexproof", "shroud"]
