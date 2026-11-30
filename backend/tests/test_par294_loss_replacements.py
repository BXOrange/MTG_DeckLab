"""PAR-294: "if you would lose the game, instead <body>" and its one-shot "the next time ... this turn" form.

RULE 104.3 / 704.5 loss conditions, RULE 614.1a / 614.5 (a replacement applies once per event), 104.3a (concession is
never replaced). Cards are bound through the parser fallback onto a real engine; losses come from real SBAs.
"""
import pytest

from mtg_analyzer.game.binding.core import bind_from_catalogue
from mtg_analyzer.game.game_engine import GameEngine
from mtg_analyzer.models.cards.card import Card
from mtg_analyzer.models.game.game_object import GameObject, Zone
from mtg_analyzer.parser.oracle.catalogue.loss_replacement_statics import lose_game_instead_specs, next_loss_instead_specs

ARCHANGEL = "If you would lose the game, instead exile ~ and your life total becomes equal to your starting life total."
THRONE = "If you would lose the game, instead exile ~ and your life total becomes 1."
REVERSAL = "The next time you would lose the game this turn, instead draw 7 cards and your life total becomes 1."
LICH = ("If you would lose the game, instead shuffle your hand, your graveyard, and all permanents you own into your "
        "library, then draw 7 cards and your life total becomes 20.")


def _engine():
    eng = GameEngine.new_game([("p1", "P1", []), ("p2", "P2", [])], starting_hand=0)
    eng.state.current_step = "main1"
    return eng


def _permanent(eng, name, oracle, type_line="Artifact"):
    card = Card(id=name, name=name, type_line=type_line, oracle_text=oracle)
    obj = GameObject(card, owner_id="p1", zone=Zone.BATTLEFIELD)
    bind_from_catalogue(obj)
    eng.state.add_to_battlefield(obj)
    return obj


def _library(eng, player, count):
    for i in range(count):
        card = GameObject(Card(id=f"lib{i}", name=f"Lib{i}", type_line="Land"), owner_id=player.id, zone=Zone.LIBRARY)
        player.add_to_zone(card, Zone.LIBRARY)


def test_parse_shapes():
    spec = lose_game_instead_specs(ARCHANGEL[:-1])
    assert spec is not None and spec[0].type == "lose_game_instead"
    assert [e["type"] for e in spec[0].params["effects"]] == ["exile", "set_life"]
    assert next_loss_instead_specs(REVERSAL[:-1])[0].type == "next_loss_replacement"
    # fail closed: an unclaimed body (Lich's Mirror's shuffle) and a targeted body claim nothing
    assert lose_game_instead_specs(LICH[:-1]) is None
    assert lose_game_instead_specs("if you would lose the game, instead target creature gets +1/+1") is None


@pytest.mark.parametrize("reason", ["life", "draw_from_empty"])
def test_archangel_replaces_each_sba_loss_and_exiles_itself(reason):
    eng = _engine()
    p = eng.state.players[0]
    angel = _permanent(eng, "Exquisite Archangel", ARCHANGEL, "Creature — Angel")
    p.life = p.starting_life // 2
    if reason == "life":
        p.life = 0
    if reason == "draw_from_empty":
        eng.rules.draw(p, 1)
    eng.rules.check_state_based_actions()
    assert not p.has_lost and not eng.state.game_over
    assert p.life == p.starting_life
    assert angel not in eng.state.battlefield and angel.zone == Zone.EXILE
    # RULE 614.5: the source is gone, so the next loss is real.
    p.life = 0
    eng.rules.check_state_based_actions()
    assert p.has_lost


def test_golden_throne_sets_life_to_one():
    eng = _engine()
    p = eng.state.players[0]
    _permanent(eng, "The Golden Throne", THRONE)
    p.life = -4
    eng.rules.check_state_based_actions()
    assert not p.has_lost and p.life == 1


def test_concession_is_not_replaced():
    # RULE 104.3a
    eng = _engine()
    p = eng.state.players[0]
    angel = _permanent(eng, "Exquisite Archangel", ARCHANGEL, "Creature — Angel")
    eng.rules._player_loses(p, "conceded")
    assert p.has_lost and angel.zone == Zone.BATTLEFIELD


def test_only_the_controllers_loss_is_replaced():
    eng = _engine()
    p, q = eng.state.players
    _permanent(eng, "The Golden Throne", THRONE)
    q.life = 0
    eng.rules.check_state_based_actions()
    assert q.has_lost and not p.has_lost


def test_one_shot_next_time_is_used_up_after_one_loss():
    eng = _engine()
    p = eng.state.players[0]
    _library(eng, p, 10)
    spell = _permanent(eng, "Stunning Reversal", REVERSAL, "Instant")
    spell.zone = Zone.BATTLEFIELD  # resolve its effect directly: only the replacement install is under test
    from mtg_analyzer.game.binding.core import build_effects
    from mtg_analyzer.game.effects.core import GameContext
    from mtg_analyzer.parser.oracle.catalogue.handlers import match_clause
    for effect in build_effects(match_clause(REVERSAL[:-1].lower()), source=spell):
        effect.apply(GameContext(eng.state, eng.rules))
    assert len(p.player_effects) == 1
    p.life = 0
    eng.rules.check_state_based_actions()
    assert not p.has_lost and p.life == 1 and len(p.hand) == 7
    assert not p.player_effects  # consumed
    p.life = 0
    eng.rules.check_state_based_actions()
    assert p.has_lost


def test_one_shot_expires_at_end_of_turn():
    from mtg_analyzer.game import durations
    eng = _engine()
    p = eng.state.players[0]
    spell = _permanent(eng, "Stunning Reversal", REVERSAL, "Instant")
    from mtg_analyzer.game.binding.core import build_effects
    from mtg_analyzer.game.effects.core import GameContext
    from mtg_analyzer.parser.oracle.catalogue.handlers import match_clause
    for effect in build_effects(match_clause(REVERSAL[:-1].lower()), source=spell):
        effect.apply(GameContext(eng.state, eng.rules))
    durations.sweep(eng.state, "cleanup")
    assert not p.player_effects
    p.life = 0
    eng.rules.check_state_based_actions()
    assert p.has_lost


def test_poison_loss_is_replaced_once_then_stands():
    # RULE 704.5c: the rescue does not remove the poison, so once the source is exiled the player loses again.
    eng = _engine()
    p = eng.state.players[0]
    angel = _permanent(eng, "Exquisite Archangel", ARCHANGEL, "Creature — Angel")
    p.poison = 10
    eng.rules.check_state_based_actions()
    assert angel.zone == Zone.EXILE and p.has_lost and p.loss_reason == "poison"


def test_two_loss_replacements_ask_the_player_which_applies_first():
    # RULE 616.1: the affected player orders simultaneous replacements; the second source never gets to apply.
    eng = _engine()
    p = eng.state.players[0]
    angel = _permanent(eng, "Exquisite Archangel", ARCHANGEL, "Creature — Angel")
    throne = _permanent(eng, "The Golden Throne", THRONE)
    p.life = 0
    eng.rules.check_state_based_actions()
    assert eng.state.pending_choice["kind"] == "replacement_order"
    eng.resolve_pending_choice("0")
    eng.resolve_until_stable()
    assert not p.has_lost
    assert sorted(o.zone.name for o in (angel, throne)).count("EXILE") == 1


def test_nira_enters_installs_the_one_shot():
    eng = _engine()
    p = eng.state.players[0]
    _library(eng, p, 6)
    from mtg_analyzer.game.binding.core import build_effects
    from mtg_analyzer.game.effects.core import GameContext
    from mtg_analyzer.parser.oracle.catalogue.handlers import match_clause
    nira = _permanent(eng, "Nira", "", "Creature")
    specs = match_clause("the next time you would lose the game this turn, instead draw 3 cards and your life total becomes 5")
    for effect in build_effects(specs, source=nira):
        effect.apply(GameContext(eng.state, eng.rules))
    p.life = 0
    eng.rules.check_state_based_actions()
    assert not p.has_lost and p.life == 5 and len(p.hand) == 3
