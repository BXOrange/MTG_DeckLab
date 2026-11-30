"""PAR-294: "if you would draw a card, <body> instead" and the one-shot "the next time you would draw a card this turn,
<body> instead" (RULE 614.1a, 614.5, 121.2).

Cards are bound through the parser onto a real engine; draws go through the real `RulesEngine.draw` path.
"""
from mtg_analyzer.game import durations
from mtg_analyzer.game.binding.core import bind_from_catalogue, build_effects
from mtg_analyzer.game.effects.core import GameContext
from mtg_analyzer.game.game_engine import GameEngine
from mtg_analyzer.models.cards.card import Card
from mtg_analyzer.models.game.game_object import GameObject, Zone
from mtg_analyzer.parser.oracle.catalogue.draw_replacement_statics import draw_instead_specs, next_draw_instead_specs
from mtg_analyzer.parser.oracle.catalogue.handlers import match_clause

WORSHIP = "the next time you would draw a card this turn, you gain 5 life instead"
ERUTH = ("if you would draw a card, exile the top 2 cards of your library instead. "
         "you may play those cards this turn")
TOMORROW = ("if you would draw a card, look at the top 3 cards of your library instead. put 1 of those cards into "
            "your hand and the rest on the bottom of your library in any order")


def _engine():
    eng = GameEngine.new_game([("p1", "P1", []), ("p2", "P2", [])], starting_hand=0)
    eng.state.current_step = "main1"
    for player in eng.state.players:
        for i in range(8):
            card = GameObject(Card(id=f"{player.id}{i}", name=f"Card{player.id}{i}", type_line="Land"),
                              owner_id=player.id, zone=Zone.LIBRARY)
            player.add_to_zone(card, Zone.LIBRARY)
    return eng


def _permanent(eng, name, oracle):
    obj = GameObject(Card(id=name, name=name, type_line="Creature — Wizard", is_creature=True, power=1, toughness=1,
                          oracle_text=oracle), owner_id="p1", zone=Zone.BATTLEFIELD)
    obj.controller_id = "p1"
    bind_from_catalogue(obj)
    eng.state.add_to_battlefield(obj)
    return obj


def _install(eng, clause):
    source = _permanent(eng, "Words", "")
    for effect in build_effects(match_clause(clause), source=source):
        effect.apply(GameContext(eng.state, eng.rules))


def test_parse_shapes():
    assert next_draw_instead_specs(WORSHIP)[0].type == "next_draw_replacement"
    assert draw_instead_specs(ERUTH)[0].type == "draw_instead"
    assert draw_instead_specs(TOMORROW)[0].type == "draw_instead"
    # fail closed: a skip, a targeted body and a card-drawing body (it would replace itself) claim nothing
    assert draw_instead_specs("if you would draw a card, you may skip that draw instead") is None
    assert next_draw_instead_specs("the next time you would draw a card this turn, ~ deals 2 damage to any target instead") is None
    assert draw_instead_specs("if you would draw a card, instead draw 2 cards") is None


def test_one_shot_replaces_exactly_one_draw():
    eng = _engine()
    p = eng.state.players[0]
    start = p.life
    _install(eng, WORSHIP)
    eng.rules.draw(p, 1)
    assert p.life == start + 5 and not p.hand
    assert not p.player_effects  # used up (RULE 614.5: one event)
    eng.rules.draw(p, 1)
    assert len(p.hand) == 1 and p.life == start + 5


def test_one_shot_ignores_an_opponent_draw_and_lapses_at_end_of_turn():
    eng = _engine()
    p, opp = eng.state.players
    start = p.life
    _install(eng, WORSHIP)
    eng.rules.draw(opp, 1)
    assert len(opp.hand) == 1 and p.life == start and p.player_effects  # outside the scope: not consumed
    durations.sweep(eng.state, "cleanup")
    eng.rules.draw(p, 1)
    assert len(p.hand) == 1 and p.life == start


def test_eruth_standing_replacement_exiles_instead_of_drawing():
    eng = _engine()
    p, opp = eng.state.players
    _permanent(eng, "Eruth", ERUTH + ".")
    eng.rules.draw(p, 1)
    eng.resolve_until_stable()
    assert not p.hand and len(p.exile) == 2 and len(p.library) == 6
    eng.rules.draw(opp, 1)
    assert len(opp.hand) == 1  # "if you would draw": only its controller's draws


def test_tomorrow_looks_at_three_and_keeps_one():
    eng = _engine()
    p = eng.state.players[0]
    _permanent(eng, "Tomorrow", TOMORROW + ".")
    eng.rules.draw(p, 1)
    assert eng.state.pending_choice is not None  # the look-and-pick is the replacement's body, not a draw
    assert not p.hand
    eng.resolve_pending_choice(str(eng.state.pending_choice["remaining"][0]))
    eng.resolve_pending_choice("decline")  # keep the rest in their order on the bottom
    eng.resolve_until_stable()
    assert len(p.hand) == 1 and len(p.library) == 7


def test_optional_replacement_is_not_claimed():
    # "you may <body> instead" is the player's choice per draw (Pursuit of Knowledge); a mandatory replacement would be wrong.
    assert draw_instead_specs("if you would draw a card, you may put a study counter on ~ instead") is None


def test_look_top_select_without_of_them_is_claimed():
    # Underrealm Lich's body and Codecracker Hound / Faerie Snoop share "put 1 into your hand and the other(s) ...".
    from mtg_analyzer.parser.oracle.segmenter import parse_effect_body
    specs = parse_effect_body("look at the top 2 cards of your library. put 1 into your hand and the other into your graveyard")
    assert specs is not None and specs[0].type == "look_top_select" and specs[0].params["rest_destination"] == "graveyard"
