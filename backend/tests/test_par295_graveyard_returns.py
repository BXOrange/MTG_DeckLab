"""PAR-295: graveyard-return shapes -- card-type unions (RULE 205.2a), "put there from the battlefield this turn"
(RULE 400.7 / 603.6c), the two-pick return and the power cap on multi/mass returns."""
from __future__ import annotations

import pytest

from mtg_analyzer.config import DB_PATH
from mtg_analyzer.game.binding.core import build_effects
from mtg_analyzer.game.effects.core import GameContext
from mtg_analyzer.game.targeting import legal_targets
from mtg_analyzer.models.game.game_object import Zone
from mtg_analyzer.parser.oracle.catalogue.handlers import match_clause
from mtg_analyzer.parser.oracle.gate import parse_oracle
from mtg_analyzer.services.card_database import CardDatabase
from tests.test_mec118_opponent_choice import _engine, _put
from tests.test_par285_union_negation_filters import _card, _effects, _offered, _real


def _gy(eng, owner, name, type_line):
    return _put(eng, _card(name, type_line), owner, Zone.GRAVEYARD)


@pytest.mark.parametrize("name", [
    "Neva, Stalked by Nightmares", "Treasury Thrull", "Possessed Skaab", "Repair and Recharge", "Wisdom of Ages",
    "Triumphant Reckoning", "Gleancrawler", "Twilight Shepherd", "Garna, the Bloodflame", "Pull from the Deep",
    "Graceful Restoration", "Reveillark", "Scholar of the Ages", "Crop Sigil",
])
def test_cards_are_modeled(name):
    assert parse_oracle(_real(name)).modeled is True


def test_union_kind_is_sorted_and_scoped():
    spec = match_clause("return target enchantment or creature card from your graveyard to your hand")[0]
    assert spec.params["target_kind"] == "graveyard_types_creature_enchantment"
    spec = match_clause("return target creature or enchantment card from an opponent's graveyard to your hand")
    assert spec is None or spec[0].params["target_kind"].startswith("opponent_graveyard_types_")


def test_union_offers_only_listed_types_from_own_graveyard():
    eng = _engine()
    src = _put(eng, _real("Neva, Stalked by Nightmares"), "p1")
    bear = _gy(eng, "p1", "Bear", "Creature — Bear")
    aura = _gy(eng, "p1", "Pacifism", "Enchantment — Aura")
    _gy(eng, "p1", "Ring", "Artifact")
    _gy(eng, "p1", "Forest", "Basic Land — Forest")
    _gy(eng, "p2", "Their Bear", "Creature — Bear")  # "your graveyard" only
    effect = build_effects(_effects("Neva, Stalked by Nightmares", "return_from_graveyard"), src)[0]
    assert _offered(eng, effect) == {bear.instance_id, aura.instance_id}
    effect.apply(GameContext(eng.state, eng.rules), [aura])
    assert aura.zone == Zone.HAND


def test_three_type_union_with_comma_list():
    eng = _engine()
    src = _put(eng, _real("Repair and Recharge"), "p1")
    ok = [_gy(eng, "p1", "Ring", "Artifact"), _gy(eng, "p1", "Aura", "Enchantment — Aura"),
          _gy(eng, "p1", "Jace", "Legendary Planeswalker — Jace")]
    _gy(eng, "p1", "Bear", "Creature — Bear")
    effect = build_effects(_effects("Repair and Recharge", "return_from_graveyard"), src)[0]
    assert _offered(eng, effect) == {o.instance_id for o in ok}


def test_mass_return_of_cards_put_there_from_battlefield_this_turn():
    eng = _engine()
    eng.state.announce_graveyard_arrivals()  # baseline
    src = _put(eng, _real("Gleancrawler"), "p1")
    died = _put(eng, _card("Died", "Creature — Bear"), "p1")
    milled = _gy(eng, "p1", "Milled", "Creature — Bear")  # arrived from nowhere the battlefield
    eng.state.announce_graveyard_arrivals()
    p1 = eng.state.player_by_id("p1")
    eng.state.remove_from_battlefield(died) if hasattr(eng.state, "remove_from_battlefield") else None
    p1.graveyard.append(died)
    died.zone = Zone.GRAVEYARD
    eng.state.announce_graveyard_arrivals()
    _gy(eng, "p2", "Theirs", "Creature — Bear")
    effects = build_effects(_effects("Gleancrawler", "return_from_graveyard"), src)
    effects[0].apply(GameContext(eng.state, eng.rules), [])
    assert died.zone == Zone.HAND
    assert milled.zone == Zone.GRAVEYARD  # not put there from the battlefield
    assert not any(o.zone == Zone.HAND for o in eng.state.player_by_id("p2").graveyard)


def test_pair_row_parses_two_independent_picks():
    specs = match_clause("return up to 1 target instant card and up to 1 target sorcery card from your graveyard to your hand")
    assert [s.params["target_kind"] for s in specs] == ["graveyard_instant", "graveyard_sorcery"]
    assert all(s.params["optional"] for s in specs)


def test_power_cap_on_multi_return():
    eng = _engine()
    src = _put(eng, _real("Reveillark"), "p1")
    small = _put(eng, _card("Small", "Creature — Bear"), "p1", Zone.GRAVEYARD)
    small.card.power = 2
    big = _put(eng, _card("Big", "Creature — Bear"), "p1", Zone.GRAVEYARD)
    big.card.power = 3
    effect = build_effects(_effects("Reveillark", "return_from_graveyard"), src)[0]
    assert _offered(eng, effect) == {small.instance_id}


def test_out_of_scope_phrases_stay_unclaimed():
    assert match_clause("return target creature or sorcery or card from your graveyard to your hand") is None
