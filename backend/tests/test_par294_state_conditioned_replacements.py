"""PAR-294: "while you have no cards in hand" draw doubling (Blood Scrivener, Phial of Galadriel) and "while you have
5 or less life" life-gain doubling (Phial of Galadriel). RULE 614.1a: the condition is read as the event would happen.
Real draws and life gain through the `RulesEngine`."""
from mtg_analyzer.game.binding.core import bind_from_catalogue
from mtg_analyzer.game.game_engine import GameEngine
from mtg_analyzer.models.cards.card import Card
from mtg_analyzer.models.game.game_object import GameObject, Zone
from mtg_analyzer.parser.oracle.catalogue.life_replacement_statics import state_conditioned_replacement_specs

SCRIVENER = "If you would draw a card while you have no cards in hand, instead you draw two cards and you lose 1 life."
PHIAL = ("If you would draw a card while you have no cards in hand, draw two cards instead.\n"
         "If you would gain life while you have 5 or less life, you gain twice that much life instead.")


def _engine(oracle):
    eng = GameEngine.new_game([("p1", "P1", []), ("p2", "P2", [])], starting_hand=0)
    eng.state.current_step = "main1"
    for player in eng.state.players:
        for i in range(8):
            card = GameObject(Card(id=f"{player.id}{i}", name=f"Card{player.id}{i}", type_line="Land"),
                              owner_id=player.id, zone=Zone.LIBRARY)
            player.add_to_zone(card, Zone.LIBRARY)
    host = GameObject(Card(id="host", name="Host", type_line="Creature — Human", is_creature=True, power=1,
                           toughness=1, oracle_text=oracle), owner_id="p1", zone=Zone.BATTLEFIELD)
    bind_from_catalogue(host)
    eng.state.add_to_battlefield(host)
    return eng


def test_parse_shapes():
    spec = state_conditioned_replacement_specs(SCRIVENER[:-1].replace("two", "2"))
    assert spec[0].type == "draw_multiplier" and spec[0].params == {"multiplier": 2, "while_hand_empty": True, "lose_life": 1}
    spec = state_conditioned_replacement_specs(
        "if you would gain life while you have 5 or less life, you gain twice that much life instead")
    assert spec[0].params == {"life_at_most": 5}
    assert state_conditioned_replacement_specs("if you would draw a card while you have no cards in hand, draw three cards instead") is None


def test_scrivener_doubles_only_an_empty_hand_draw_and_costs_life():
    eng = _engine(SCRIVENER)
    p1, p2 = eng.state.players
    life = p1.life
    eng.rules.draw(p1, 1)
    assert len(p1.hand) == 2 and p1.life == life - 1
    eng.rules.draw(p1, 1)  # a hand is no longer empty
    assert len(p1.hand) == 3 and p1.life == life - 1
    eng.rules.draw(p2, 1)  # the opponent is not "you"
    assert len(p2.hand) == 1


def test_scrivener_applies_once_to_a_multi_card_draw():
    eng = _engine(SCRIVENER)
    p1 = eng.state.players[0]
    life = p1.life
    eng.rules.draw(p1, 2)  # first draw (empty hand) becomes two; the second sees a non-empty hand
    assert len(p1.hand) == 3 and p1.life == life - 1


def test_phial_doubles_draw_and_low_life_gain():
    eng = _engine(PHIAL)
    p1 = eng.state.players[0]
    eng.rules.draw(p1, 1)
    assert len(p1.hand) == 2
    p1.life = 5
    eng.rules.gain_life(p1, 3)
    assert p1.life == 11  # 5 or less: doubled
    eng.rules.gain_life(p1, 3)
    assert p1.life == 14  # 11 > 5: ordinary
    p1.life = 6
    eng.rules.gain_life(p1, 2)
    assert p1.life == 8
