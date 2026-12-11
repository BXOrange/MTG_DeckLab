"""Primevals' Glorious Rebirth: returns every legendary permanent card from your graveyard, nothing else."""
from mtg_analyzer.game.card_registry import specs_for
from mtg_analyzer.models.game.game_object import Zone
from tests.support.deck_batch import card, cast, filler, game


def test_returns_only_your_legendary_permanents():
    engine = game()
    p1 = engine.state.player_by_id("p1")
    spell = card(engine, "Primevals' Glorious Rebirth", zone=Zone.HAND)
    filler(engine, "Legend Guy", "Legendary Creature — Human", power=1, toughness=1)  # legendary creature to cast
    legend_creature = filler(engine, "Legend", "Legendary Creature — Elf", zone=Zone.GRAVEYARD, power=2, toughness=2)
    legend_artifact = filler(engine, "Legend Rock", "Legendary Artifact", zone=Zone.GRAVEYARD)
    plain = filler(engine, "Plain", "Creature — Elf", zone=Zone.GRAVEYARD, power=1, toughness=1)
    legend_sorcery = filler(engine, "Legend Spell", "Legendary Sorcery", zone=Zone.GRAVEYARD)
    theirs = filler(engine, "Their Legend", "Legendary Creature — Elf", player="p2", zone=Zone.GRAVEYARD, power=1, toughness=1)
    assert specs_for(spell.card)
    cast(engine, spell)
    assert legend_creature.zone == Zone.BATTLEFIELD and legend_artifact.zone == Zone.BATTLEFIELD
    assert plain.zone == Zone.GRAVEYARD and legend_sorcery.zone == Zone.GRAVEYARD and theirs.zone == Zone.GRAVEYARD
    assert legend_creature.controller_id == "p1"
    assert spell in p1.graveyard
