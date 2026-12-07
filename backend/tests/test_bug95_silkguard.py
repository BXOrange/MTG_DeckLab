"""BUG-95: Silkguard puts one +1/+1 counter on each of up to X announced targets and grants hexproof until end of
turn only to your Auras, Equipment and modified creatures (RULE 601.2b/c, 700.9, 514.2)."""
from mtg_analyzer.game.targeting import requirements_with_targets
from mtg_analyzer.models.game.game_object import Zone
from tests.support.deck_batch import card, cast, filler, game


def _board():
    engine = game()
    bears = [filler(engine, f"Bear {i}", type_line="Creature — Bear", power=2, toughness=2) for i in range(3)]
    spell = card(engine, "Silkguard", zone=Zone.HAND)
    return engine, bears, spell


def _hexproof(obj):
    return "hexproof" in obj.temp_keywords


def test_x_two_puts_one_counter_on_each_of_two_targets_and_only_them():
    engine, bears, spell = _board()
    cast(engine, spell, targets=bears[:2], x=2)
    assert [b.counters.get("+1/+1", 0) for b in bears] == [1, 1, 0]
    assert [_hexproof(b) for b in bears] == [True, True, False]


def test_the_announced_x_caps_the_target_range_and_zero_targets_is_legal():
    engine, bears, spell = _board()
    [req] = requirements_with_targets(engine.state, "p1", spell)
    assert req["count_from_x"] == 1 and req["optional"]
    cast(engine, spell, targets=[], x=0)
    assert all(b.counters.get("+1/+1", 0) == 0 and not _hexproof(b) for b in bears)


def test_aura_equipment_and_a_countered_creature_gain_hexproof_but_a_plain_creature_does_not():
    engine, bears, spell = _board()
    aura = filler(engine, "Test Aura", type_line="Enchantment — Aura")
    gear = filler(engine, "Test Gear", type_line="Artifact — Equipment")
    foreign = filler(engine, "Their Aura", type_line="Enchantment — Aura", player="p2")
    plain_enchantment = filler(engine, "Plain Enchantment", type_line="Enchantment")
    bears[1].counters["+1/+1"] = 1
    cast(engine, spell, targets=[], x=0)
    assert _hexproof(aura) and _hexproof(gear) and _hexproof(bears[1])
    assert not _hexproof(bears[0]) and not _hexproof(bears[2])
    assert not _hexproof(foreign) and not _hexproof(plain_enchantment)


def test_hexproof_ends_at_end_of_turn():
    engine, bears, spell = _board()
    cast(engine, spell, targets=bears[:1], x=1)
    assert _hexproof(bears[0])
    engine._step_cleanup()
    assert not _hexproof(bears[0])
