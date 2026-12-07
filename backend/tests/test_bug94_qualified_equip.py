"""BUG-94: "Equip <quality> {N}" is its own restricted equip ability beside the plain "Equip {M}" (CR 702.6a, 702.6e).

A card printing one is never MODELED with that line dropped or bound unrestricted; a quality the creature filter
cannot judge leaves the line unclaimed."""
import pytest

from mtg_analyzer.game.targeting import legal_targets
from mtg_analyzer.models.cards.card import Card
from mtg_analyzer.parser.oracle import parse_oracle
from mtg_analyzer.parser.oracle.segmenter.line_rows_triggers import equip_quality_filter
from tests.support.deck_batch import activate, card, filler, game


def _equips(engine_card):
    return sorted((a.cost.raw, a.effects[0].target_spec.creature_filter) for a in engine_card.activated_abilities)


def _targets(engine, source, ability):
    return {o["instance_id"] for o in legal_targets(engine.state, "p1", ability.effects[0].target_spec, source=source)}


@pytest.mark.parametrize("quality,expected", [
    ("legendary creature", {"legendary": True}),
    ("creature token", {"token": True}),
    ("commander", {"is_commander": True}),
    ("Knight", {"subtype": "knight"}),
    ("Shaman, Warlock, or Wizard", {"subtype_any": ["shaman", "warlock", "wizard"]}),
])
def test_a_judgeable_quality_maps_onto_an_existing_creature_filter(quality, expected):
    assert equip_quality_filter(quality) == expected


@pytest.mark.parametrize("quality", ["worthy", "planeswalker", "creature or planeswalker", "Gorilla", "Knight or Both"])
def test_a_quality_outside_the_vocabulary_is_not_judged(quality):
    assert equip_quality_filter(quality) is None


def test_brotherhood_regalia_binds_both_equips_the_cheap_one_for_legends_only():
    engine = game()
    regalia = card(engine, "Brotherhood Regalia")
    legend = filler(engine, "Legend", type_line="Legendary Creature — Human", power=2, toughness=2)
    plain = filler(engine, "Plain", power=2, toughness=2)
    assert _equips(regalia) == [("{1}", {"legendary": True}), ("{3}", None)]
    cheap = next(a for a in regalia.activated_abilities if a.cost.raw == "{1}")
    assert _targets(engine, regalia, cheap) == {legend.instance_id}
    engine.state.player_by_id("p1").mana_pool.add_many({"C": 1})
    activate(engine, regalia, regalia.activated_abilities.index(cheap), targets=[legend])
    assert regalia.attached_to == legend.instance_id
    with pytest.raises(ValueError):
        engine.state.player_by_id("p1").mana_pool.add_many({"C": 1})
        activate(engine, regalia, regalia.activated_abilities.index(cheap), targets=[plain])


def test_steelclaw_lance_equips_a_knight_for_one_and_any_creature_for_three():
    engine = game()
    lance = card(engine, "Steelclaw Lance")
    knight = filler(engine, "Sir Test", type_line="Creature — Human Knight", power=2, toughness=2)
    plain = filler(engine, "Plain", power=2, toughness=2)
    assert _equips(lance) == [("{1}", {"subtype": "knight"}), ("{3}", None)]
    cheap = next(a for a in lance.activated_abilities if a.cost.raw == "{1}")
    anyone = next(a for a in lance.activated_abilities if a.cost.raw == "{3}")
    assert _targets(engine, lance, cheap) == {knight.instance_id}
    assert {knight.instance_id, plain.instance_id} <= _targets(engine, lance, anyone)


def test_excalibur_is_modeled_and_equips_only_legendary_creatures():
    engine = game()
    sword = card(engine, "Excalibur, Sword of Eden")
    legend = filler(engine, "Legend", type_line="Legendary Creature — Human", power=2, toughness=2)
    plain = filler(engine, "Plain", power=2, toughness=2)
    assert _equips(sword) == [("{2}", {"legendary": True})]
    [equip] = sword.activated_abilities
    assert _targets(engine, sword, equip) == {legend.instance_id}
    engine.state.player_by_id("p1").mana_pool.add_many({"C": 2})
    activate(engine, sword, 0, targets=[legend])
    assert sword.attached_to == legend.instance_id and legend.power == 12


@pytest.mark.parametrize("name,extra", [
    ("Wizard's Staff", {"subtype": "wizard"}), ("Pirate Hat", {"subtype": "pirate"}),
    ("Lothlórien Blade", {"subtype": "elf"}), ("Dúnedain Blade", {"subtype": "human"}),
    ("Veteran's Powerblade", {"subtype": "soldier"}), ("Ceremonial Groundbreaker", {"subtype": "citizen"}),
    ("Team Pennant", {"token": True}), ("Thinking Cap", {"subtype": "detective"}),
    ("Hulkbuster Armor", {"subtype": "hero"}), ("Bilbo's Ring", {"subtype": "halfling"}),
    ("Unstable Molecule Suit", {"is_commander": True}),
])
def test_every_qualified_equip_binds_beside_a_plain_unrestricted_one(name, extra):
    engine = game()
    equipment = card(engine, name)
    filters = [a.effects[0].target_spec.creature_filter for a in equipment.activated_abilities]
    assert filters.count(None) == 1 and filters.count(extra) == 1 and len(filters) == 2


def test_a_qualified_only_equip_with_an_unjudgeable_quality_stays_unmodeled():
    oracle = "Equipped creature gets +1/+1.\nEquip worthy {1}"
    result = parse_oracle(Card(id="t", name="Test Hammer", type_line="Artifact — Equipment", oracle_text=oracle,
                               keywords=["Equip"]))
    assert result.coverage != "MODELED" and "equip worthy {1}" in result.unclaimed


def test_blackblade_reforged_keeps_its_cheaper_legendary_equip():
    engine = game()
    blade = card(engine, "Blackblade Reforged")
    legend = filler(engine, "Legend", type_line="Legendary Creature — Human", power=2, toughness=2)
    assert _equips(blade) == [("{3}", {"legendary": True}), ("{7}", None)]
    cheap = next(a for a in blade.activated_abilities if a.cost.raw == "{3}")
    assert _targets(engine, blade, cheap) == {legend.instance_id}
