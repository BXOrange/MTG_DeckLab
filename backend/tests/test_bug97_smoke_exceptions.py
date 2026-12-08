"""BUG-97: engine exceptions the ENG-74 smoke tier found, one regression group per root cause.

The cards are built from their oracle text on the smoke tier's standard board (`scripts.smoke_modeled`), so no card
cache is needed.
"""

from __future__ import annotations

from mtg_analyzer.game.targeting import TargetSpec, all_requirements_satisfiable
from mtg_analyzer.models.cards.card import Card
from mtg_analyzer.models.game.game_object import Zone
from scripts import smoke_modeled as sm


def _card(name: str, type_line: str, cost: str, text: str, **flags) -> Card:
    return Card(id=name, name=name, type_line=type_line, mana_cost_string=cost, oracle_text=text, **flags)


CURSE = ("Curse of the Swine", "Sorcery", "{X}{U}{U}",
         "Exile X target creatures. For each creature exiled this way, its controller creates a 2/2 green Boar "
         "creature token.")
PEST = ("Pest Infestation", "Sorcery", "{X}{G}{G}",
        "Destroy up to X target artifacts and/or enchantments. Create twice X 1/1 black and green Pest creature "
        "tokens with \"When this token dies, you gain 1 life.\"")
FERAL = ("Feral Appetite", "Enchantment", "{2}{G}",
         "Attacking Pests you control get +1/+0 and have deathtouch.\n{1}{G}: Exile target card from a graveyard. If a "
         "creature card is exiled this way, create a 1/1 black and green Pest creature token with \"When this token "
         "dies, you gain 1 life.\"")
MISTVEIL = ("Mistveil Plains", "Land — Plains", "",
            "({T}: Add {W}.)\nThis land enters tapped.\n{W}, {T}: Put target card from your graveyard on the bottom of "
            "your library. Activate only if you control two or more white permanents.")
DRAGON = ("Ancient Brass Dragon", "Creature — Elder Dragon", "{5}{B}{B}",
          "Flying\nWhenever this creature deals combat damage to a player, roll a d20. When you do, put any number of "
          "target creature cards with total mana value X or less from graveyards onto the battlefield under your "
          "control, where X is the result.")
IMPERIOSAUR = ("Imperiosaur", "Creature — Dinosaur", "{2}{G}{G}", "Spend only mana produced by basic lands to cast this spell.")
SUPERION = ("Myr Superion", "Artifact Creature — Myr", "{2}", "Spend only mana produced by creatures to cast this spell.")
DUEL = ("Rivals' Duel", "Sorcery", "{3}{R}",
        "Choose two target creatures that share no creature types. Those creatures fight each other.")


def _board(spec, **flags):
    name, type_line, cost, text = spec
    engine, session, subject = sm.standard_scenario(_card(name, type_line, cost, text, **flags))
    return engine, session, subject, engine.state.player_by_id(sm.ACTOR)


def _offers(engine, player, subject):
    return [a for a in engine.legal_actions(player) if a.get("instance_id") == subject.instance_id]


def _creatures(engine, owner, count):
    return [o for o in engine.state.battlefield if o.controller_id == owner and o.is_creature][:count]


# -- 1. a variable "X" target count is never compared or sliced as a number (RULE 601.2b, 107.3) -----------------


def test_an_x_target_count_becomes_the_announced_x_not_a_string():
    spec = TargetSpec(kind="creature", count="x", count_max="x")
    assert isinstance(spec.count, int) and spec.count_max is None
    assert spec.count_selector == "source_x_paid"
    assert spec.effective_count >= 1  # a resolution cap that never bottlenecks the announced X


def test_a_still_variable_count_never_locks_a_requirement():
    requirement = {"kind": "creature", "optional": False, "count": "x", "options": []}
    assert all_requirements_satisfiable([requirement]) is True


def test_curse_of_the_swine_in_hand_does_not_break_legal_actions_and_the_view():
    engine, session, subject, player = _board(CURSE, is_sorcery=True)
    offers = _offers(engine, player, subject)
    assert [a["type"] for a in offers] == ["cast_spell"]
    assert offers[0]["has_x"] and not offers[0].get("locked")
    assert session.view(sm.ACTOR)  # the board renders for the holder


def test_curse_of_the_swine_exiles_exactly_the_announced_x():
    engine, _session, subject, player = _board(CURSE, is_sorcery=True)
    victims = _creatures(engine, sm.OPPONENT, 2)
    engine.cast_spell(player, subject, x=2, targets=victims)
    engine.resolve_until_stable()
    assert all(v.zone == Zone.EXILE for v in victims)
    boars = [o for o in engine.state.battlefield if o.name == "Boar"]
    assert len(boars) == 2


def test_pest_infestation_destroys_up_to_x_and_makes_twice_x_pests():
    engine, _session, subject, player = _board(PEST, is_sorcery=True)
    relic = next(o for o in engine.state.battlefield if o.name == f"{sm.OPPONENT} Relic")
    engine.cast_spell(player, subject, x=1, targets=[relic])
    engine.resolve_until_stable()
    assert relic.zone == Zone.GRAVEYARD
    assert len([o for o in engine.state.battlefield if o.name == "Pest"]) == 2


# -- 2. a card in a graveyard is a card target, never a player ("exile target card from a graveyard") -----------


def _activate_on_card(spec, target_of, **flags):
    """Put a fresh copy of ``spec`` into play, activate its first activated ability on ``target_of(player)``."""
    engine, _session, _subject, player = _board(spec, **flags)
    placed = sm._place(engine, _card(*spec, **flags), sm.ACTOR)
    target = target_of(engine)
    engine.state.player_by_id(sm.ACTOR).mana_pool.add("W", 3)
    engine.activate_ability(player, placed, 0, targets=[target])
    engine.resolve_until_stable()
    return engine, player, target


def test_feral_appetite_exiles_one_targeted_card_not_a_whole_graveyard():
    opponent_graveyard = None

    def pick(engine):
        nonlocal opponent_graveyard
        opponent_graveyard = engine.state.player_by_id(sm.OPPONENT).graveyard
        return next(o for o in opponent_graveyard if o.card.is_creature)

    engine, player, target = _activate_on_card(FERAL, pick)
    assert target.zone == Zone.EXILE
    assert len(opponent_graveyard) == 2  # the land and the spell stay: one card was exiled, not the graveyard
    assert any(o.name == "Pest" for o in engine.state.battlefield)  # a creature card was exiled


def test_mistveil_plains_puts_the_targeted_card_on_the_library_bottom():
    engine, player, target = _activate_on_card(
        MISTVEIL, lambda e: next(o for o in e.state.player_by_id(sm.ACTOR).graveyard if o.card.is_creature))
    assert target.zone == Zone.LIBRARY and player.library[0] is target  # the bottom of the library


# -- 3. a reflexive trigger is not built before its die roll (RULE 706, 603.12) ---------------------------------


def test_a_die_result_placeholder_is_not_built_while_the_trigger_is_placed():
    from mtg_analyzer.game.effects.composition import BindEffect
    from mtg_analyzer.game.trigger_division import has_divisions

    bind = BindEffect(
        effects=[{"type": "return_creatures_total_mana_value", "params": {"budget": "$die"}}],
        name="die", amount={"kind": "die_result"},
    )
    assert has_divisions([bind]) is False  # inspected before any die was rolled: "$die" must not reach int()
    assert bind.created_objects_are_referent is False


def test_ancient_brass_dragon_walks_a_combat_without_raising():
    result = sm.smoke_card(_card(*DRAGON, is_creature=True, power=7, toughness=6, keywords=["Flying"]))
    assert result.outcome != sm.EXCEPTION, result


# -- 4. a spend-only cast is locked when the restricted mana cannot pay it (RULE 106.6) --------------------------


def test_imperiosaur_is_locked_when_only_unrestricted_mana_is_available():
    engine, _session, subject, player = _board(IMPERIOSAUR, is_creature=True, power=5, toughness=5)
    offers = _offers(engine, player, subject)
    # The pool holds unattributed mana and the board a single basic land: the basic-land restriction cannot be met.
    assert not any(a["type"] == "cast_spell" and not a.get("locked") for a in offers)


def test_myr_superion_is_locked_without_creature_mana():
    engine, _session, subject, player = _board(SUPERION, is_creature=True, power=5, toughness=6)
    assert not any(a["type"] == "cast_spell" and not a.get("locked") for a in _offers(engine, player, subject))


def test_imperiosaur_is_offered_once_enough_basic_land_mana_exists():
    engine, _session, subject, player = _board(IMPERIOSAUR, is_creature=True, power=5, toughness=5)
    for index in range(4):
        sm._place(engine, _card(f"Extra Forest {index}", "Basic Land — Forest", "", "({T}: Add {G}.)", is_land=True), sm.ACTOR)
    assert any(a["type"] == "cast_spell" and not a.get("locked") for a in _offers(engine, player, subject))


# -- 5. a cast with no legal target group is locked (RULE 601.2c) ---------------------------------------------


def test_rivals_duel_is_locked_when_every_creature_shares_a_type():
    engine, _session, subject, player = _board(DUEL, is_sorcery=True)
    offers = _offers(engine, player, subject)
    assert offers and all(a.get("locked") for a in offers)


def test_rivals_duel_unlocks_when_two_creatures_share_no_type():
    engine, _session, subject, player = _board(DUEL, is_sorcery=True)
    sm._place(engine, _card("Lone Elf", "Creature — Elf", "{G}", "", is_creature=True, power=1, toughness=1), sm.ACTOR)
    sm._place(engine, _card("Lone Goblin", "Creature — Goblin", "{R}", "", is_creature=True, power=1, toughness=1),
              sm.OPPONENT)
    assert any(not a.get("locked") for a in _offers(engine, player, subject))
