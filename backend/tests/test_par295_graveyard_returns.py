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


# --- "with lesser mana value" relative to the creature that died / was sacrificed (RULE 608.2h / 113.7a) -----------

LESSER_MV_CARDS = [
    "Havi, the All-Father", "Jackdaw Savior", "Orah, Skyclave Hierophant", "Riveteers Ascendancy", "Scrap Trawler",
    "Death's Oasis",
]


def _mv_card(name: str, type_line: str, mv: int):
    card = _card(name, type_line)
    card.converted_mana_cost = mv
    return card


def _pending_ids(eng) -> set:
    choice = eng.state.pending_choice
    return {o.get("instance_id") for o in (choice or {}).get("options", []) if o.get("instance_id")}


@pytest.mark.parametrize("name", LESSER_MV_CARDS)
def test_lesser_mana_value_cards_are_modeled(name):
    assert parse_oracle(_real(name)).modeled is True


def test_lesser_mana_value_needs_a_firing_creature():
    # No trigger referent to compare against: a spell or an unrelated trigger must not claim the clause.
    assert match_clause("return target creature card with lesser mana value from your graveyard to the battlefield") is None


def test_havi_returns_only_a_lesser_legendary_creature_than_the_one_that_died():
    eng = _engine()
    _put(eng, _real("Havi, the All-Father"), "p1")
    dying = _put(eng, _mv_card("Dying Legend", "Legendary Creature — Bear", 4), "p1")
    cheap = _put(eng, _mv_card("Cheap Legend", "Legendary Creature — Bear", 3), "p1", Zone.GRAVEYARD)
    _put(eng, _mv_card("Equal Legend", "Legendary Creature — Bear", 4), "p1", Zone.GRAVEYARD)
    _put(eng, _mv_card("Cheap Plain", "Creature — Bear", 1), "p1", Zone.GRAVEYARD)  # not legendary
    eng.rules.destroy(dying)
    eng.rules.put_triggers_on_stack()
    assert _pending_ids(eng) == {cheap.instance_id}
    eng.rules.resolve_choice(str(cheap.instance_id))
    eng.resolve_until_stable()
    assert cheap.zone == Zone.BATTLEFIELD and cheap.tapped  # RULE 110.5b "tapped"


def test_a_token_that_died_has_mana_value_zero_so_nothing_is_lesser():
    eng = _engine()
    _put(eng, _real("Jackdaw Savior"), "p1")
    token = _put(eng, _mv_card("Bird", "Creature — Bird", 0), "p1")
    token.card.keywords = ["flying"]
    _put(eng, _mv_card("Free", "Creature — Bear", 0), "p1", Zone.GRAVEYARD)
    eng.rules.destroy(token)
    eng.rules.put_triggers_on_stack()
    assert not _pending_ids(eng)


def test_scrap_trawler_self_death_reads_its_own_mana_value():
    eng = _engine()
    trawler = _put(eng, _real("Scrap Trawler"), "p1")
    p1 = eng.state.player_by_id("p1")
    cheap = _put(eng, _mv_card("Cheap Gadget", "Artifact", trawler.mana_value - 1), "p1", Zone.GRAVEYARD)
    _put(eng, _mv_card("Dear Gadget", "Artifact", trawler.mana_value), "p1", Zone.GRAVEYARD)
    _put(eng, _mv_card("Cheap Bear", "Creature — Bear", 0), "p1", Zone.GRAVEYARD)  # not an artifact
    eng.rules.destroy(trawler)
    eng.rules.put_triggers_on_stack()
    assert _pending_ids(eng) == {cheap.instance_id}
    eng.rules.resolve_choice(str(cheap.instance_id))
    eng.resolve_until_stable()
    assert cheap in p1.hand


def test_riveteers_reads_the_sacrificed_creature():
    eng = _engine()
    _put(eng, _real("Riveteers Ascendancy"), "p1")
    victim = _put(eng, _mv_card("Victim", "Creature — Bear", 3), "p1")
    cheap = _put(eng, _mv_card("Cheap", "Creature — Bear", 2), "p1", Zone.GRAVEYARD)
    _put(eng, _mv_card("Dear", "Creature — Bear", 3), "p1", Zone.GRAVEYARD)
    eng.rules.sacrifice(eng.state.player_by_id("p1"), "creature")
    assert victim.zone == Zone.GRAVEYARD
    eng.rules.put_triggers_on_stack()
    assert _pending_ids(eng) == {cheap.instance_id}


def test_deaths_oasis_untargeted_pick_is_strictly_lesser():
    eng = _engine()
    _put(eng, _real("Death's Oasis"), "p1")
    dying = _put(eng, _mv_card("Dying", "Creature — Bear", 3), "p1")
    cheap = _put(eng, _mv_card("Cheap", "Creature — Bear", 2), "p1", Zone.GRAVEYARD)
    cheaper = _put(eng, _mv_card("Cheaper", "Creature — Bear", 1), "p1", Zone.GRAVEYARD)
    dear = _put(eng, _mv_card("Dear", "Creature — Bear", 3), "p1", Zone.GRAVEYARD)
    ring = _put(eng, _mv_card("Cheap Ring", "Artifact", 1), "p1", Zone.GRAVEYARD)  # not a creature card
    eng.rules.destroy(dying)
    eng.rules.put_triggers_on_stack()
    eng.resolve_until_stable()
    options = _pending_ids(eng)
    assert {cheap.instance_id, cheaper.instance_id} <= options
    assert not options & {dear.instance_id, ring.instance_id, dying.instance_id}


# --- PAR-295 run 3: Aura / Equipment returned from a graveyard attached to a host (RULE 303.4i / 301.5c) ---------------

ATTACHED_CARDS = ["Magnetic Snuffler", "Hakim, Loreweaver", "Mantle of the Ancients", "Eagle's Rescue", "Gryff's Boon"]


@pytest.mark.parametrize("name", ATTACHED_CARDS)
def test_attached_return_cards_are_modeled(name):
    assert parse_oracle(_real(name)).modeled is True


def _attach(eng, aura_or_equip, host):
    aura_or_equip.attached_to = host.instance_id
    return aura_or_equip


def test_equipment_returns_attached_to_the_source():
    eng = _engine()
    snuffler = _put(eng, _real("Magnetic Snuffler"), "p1")
    gear = _put(eng, _real("Bonesplitter"), "p1", Zone.GRAVEYARD)
    other = _put(eng, _real("Pacifism"), "p1", Zone.GRAVEYARD)  # an Aura is no Equipment pick
    effect = build_effects(_effects("Magnetic Snuffler", "return_from_graveyard"), snuffler)[0]
    assert _offered(eng, effect) == {gear.instance_id}
    effect.apply(GameContext(eng.state, eng.rules), [gear])
    assert gear.zone == Zone.BATTLEFIELD and gear.attached_to == snuffler.instance_id
    assert other.zone == Zone.GRAVEYARD


def test_aura_that_cannot_enchant_the_host_stays_in_the_graveyard():
    eng = _engine()
    hakim = _put(eng, _real("Hakim, Loreweaver"), "p1")
    land_aura = _put(eng, _real("Wild Growth"), "p1", Zone.GRAVEYARD)  # Enchant land: Hakim is a creature
    good = _put(eng, _real("Pacifism"), "p1", Zone.GRAVEYARD)
    effect = build_effects(_effects("Hakim, Loreweaver", "return_from_graveyard"), hakim)[0]
    effect.apply(GameContext(eng.state, eng.rules), [land_aura])
    assert land_aura.zone == Zone.GRAVEYARD  # RULE 303.4i
    effect = build_effects(_effects("Hakim, Loreweaver", "return_from_graveyard"), hakim)[0]
    effect.apply(GameContext(eng.state, eng.rules), [good])
    assert good.zone == Zone.BATTLEFIELD and good.attached_to == hakim.instance_id


def test_hakim_is_gated_on_upkeep_and_not_being_enchanted():
    spec = parse_oracle(_real("Hakim, Loreweaver")).specs[1]
    marker = next(e for e in spec.effects if e.type == "activation_condition_marker")
    assert marker.params["condition"] == {"kind": "all", "conditions": [
        {"kind": "your_upkeep"}, {"kind": "not", "condition": {"kind": "source_enchanted"}}]}


def test_mass_attached_return_enters_on_the_enchanted_creature():
    eng = _engine()
    host = _put(eng, _card("Host", "Creature — Bear"), "p1")
    mantle = _put(eng, _real("Mantle of the Ancients"), "p1")
    _attach(eng, mantle, host)
    aura = _put(eng, _real("Pacifism"), "p1", Zone.GRAVEYARD)
    gear = _put(eng, _real("Bonesplitter"), "p1", Zone.GRAVEYARD)
    land_aura = _put(eng, _real("Wild Growth"), "p1", Zone.GRAVEYARD)
    effect = build_effects(_effects("Mantle of the Ancients", "return_from_graveyard"), mantle)[0]
    effect.apply(GameContext(eng.state, eng.rules), [aura, gear, land_aura])
    assert aura.zone == Zone.BATTLEFIELD and aura.attached_to == host.instance_id
    assert gear.zone == Zone.BATTLEFIELD and gear.attached_to == host.instance_id
    assert land_aura.zone == Zone.GRAVEYARD  # cannot enchant a creature (RULE 303.4i)


def test_self_return_attached_to_target_creature_with_power_cap():
    spec = next(e for a in parse_oracle(_real("Eagle's Rescue")).specs for e in a.effects
                if e.type == "return_self_from_graveyard")
    assert spec.params["host_target"] == {"kind": "creature_you_control", "creature_filter": {"max_power": 1}}
    eng = _engine()
    rescue = _put(eng, _real("Gryff's Boon"), "p1", Zone.GRAVEYARD)
    host = _put(eng, _card("Host", "Creature — Bear"), "p1")
    effect = build_effects([next(e for a in parse_oracle(_real("Gryff's Boon")).specs for e in a.effects
                                 if e.type == "return_self_from_graveyard")], rescue)[0]
    assert effect.target_spec is not None and effect.target_spec.kind == "creature"
    effect.apply(GameContext(eng.state, eng.rules), [host])
    assert rescue.zone == Zone.BATTLEFIELD and rescue.attached_to == host.instance_id


def test_self_return_with_an_unenchantable_host_stays():
    eng = _engine()
    boon = _put(eng, _real("Gryff's Boon"), "p1", Zone.GRAVEYARD)
    land = _put(eng, _card("Forest", "Basic Land — Forest"), "p1")
    effect = build_effects([next(e for a in parse_oracle(_real("Gryff's Boon")).specs for e in a.effects
                                 if e.type == "return_self_from_graveyard")], boon)[0]
    effect.apply(GameContext(eng.state, eng.rules), [land])
    assert boon.zone == Zone.GRAVEYARD


def test_not_enchanted_condition_rows():
    from mtg_analyzer.parser.oracle.catalogue.effect_rows.costs_mana_limits import activation_condition_dict
    assert activation_condition_dict("~ isn't enchanted") == {"kind": "not", "condition": {"kind": "source_enchanted"}}
    assert activation_condition_dict("~ isn't equipped") == {"kind": "not", "condition": {"kind": "source_equipped"}}


# --- PAR-295 run 3: "two target creature cards that share a creature type" (RULE 205.3m / 601.2c / 608.2b) -----------

@pytest.mark.parametrize("name", ["Raise the Draugr", "Return from Extinction", "Unbury"])
def test_share_a_creature_type_pairs_are_modeled(name):
    assert parse_oracle(_real(name)).modeled is True


def _shared_pair_effect(eng, src):
    modes = parse_oracle(_real("Raise the Draugr")).specs[0].modes["options"]
    return build_effects(modes[1], src)[0]


def test_pair_must_share_a_creature_type_at_target_choice_and_resolution():
    from mtg_analyzer.game.targeting import target_group_within_budget

    eng = _engine()
    src = _put(eng, _real("Raise the Draugr"), "p1", Zone.GRAVEYARD)
    elf = _gy(eng, "p1", "Elf A", "Creature — Elf Warrior")
    warrior = _gy(eng, "p1", "Elf B", "Creature — Human Warrior")
    cat = _gy(eng, "p1", "Cat", "Creature — Cat")
    effect = _shared_pair_effect(eng, src)
    spec = effect.target_spec
    assert spec.count == 2 and spec.shared_creature_type is True
    assert target_group_within_budget(spec, [elf, warrior]) is True
    assert target_group_within_budget(spec, [elf, cat]) is False  # no common type
    effect.apply(GameContext(eng.state, eng.rules), [elf, warrior])
    assert elf.zone == warrior.zone == Zone.HAND
    assert cat.zone == Zone.GRAVEYARD


def test_single_mode_has_no_shared_type_constraint():
    modes = parse_oracle(_real("Raise the Draugr")).specs[0].modes["options"]
    assert "shared_creature_type" not in modes[0][0].params


# --- PAR-295 run 3: "look at the top card ... if it's a land card, you may put it onto the battlefield [tapped]" ---------

LOOK_TOP_CARDS = ["Into the Wilds", "Mobile Homestead", "Raiders' Karve"]


@pytest.mark.parametrize("name", LOOK_TOP_CARDS)
def test_look_top_may_put_cards_are_modeled(name):
    assert parse_oracle(_real(name)).modeled is True


def test_look_top_land_is_put_onto_the_battlefield_tapped_when_taken():
    from tests.test_par144_dig_family import _answer, _card as dig_card, _cast, _engine as dig_engine, _names, _stock

    text = "Look at the top card of your library. If it's a land card, you may put it onto the battlefield tapped."
    eng, p1 = dig_engine()
    _stock(p1, dig_card("Forest", "Basic Land — Forest", cost="", cmc=0), dig_card("Bear"))
    _cast(eng, p1, text)
    _answer(eng, {"Forest"})
    forest = next(o for o in eng.state.battlefield if o.name == "Forest")
    assert forest.tapped is True


def test_look_top_land_declined_or_nonland_stays_on_top():
    from tests.test_par144_dig_family import _answer, _card as dig_card, _cast, _engine as dig_engine, _names, _stock

    text = "Look at the top card of your library. If it's a land card, you may put it onto the battlefield."
    eng, p1 = dig_engine()
    _stock(p1, dig_card("Forest", "Basic Land — Forest", cost="", cmc=0), dig_card("Bear"))
    _cast(eng, p1, text)
    _answer(eng, set())  # decline
    assert _names(p1.library)[-1] == "Forest" and not any(o.name == "Forest" for o in eng.state.battlefield)
    eng, p1 = dig_engine()
    _stock(p1, dig_card("Bear"), dig_card("Forest", "Basic Land — Forest", cost="", cmc=0))
    _cast(eng, p1, text)
    assert eng.state.pending_choice is None  # a non-land top card offers nothing
    assert _names(p1.library)[-1] == "Bear"
