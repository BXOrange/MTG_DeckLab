"""PAR-336 M3: cast / play the exiled card, a chosen creature type, reanimate with a bound.

Bonehoard Dracosaur ("if you exiled a land card this way"), Urza (shuffle, then exile), Valgavoth (graveyard redirect that
links its exile, life-payment play permission), Chandra, Torch of Defiance ("if you don't"), Ugin (search to exile, then a
free window), Wild-Magic Sorcerer (first cast from exile), Case of the Locked Hothouse (solved look-and-play), Banner of
Kinship (enters with a counter per creature of the chosen type), Patriarch's Bidding (each player names a type), Lively
Dirge / Eerie Ultimatum (untargeted group return), Ghalta (any number from hand).
"""

from __future__ import annotations


from mtg_analyzer.game.binding.core import bind_from_catalogue
from mtg_analyzer.game.game_engine import GameEngine
from mtg_analyzer.models.cards.card import Card
from mtg_analyzer.models.game.events import EventType, GameEvent
from mtg_analyzer.models.game.game_object import GameObject, Zone
from mtg_analyzer.parser.oracle.gate import parse_oracle
from tests.support.deck_batch import main_phase

TEXT = {
    "Bonehoard Dracosaur": "Flying, first strike\nAt the beginning of your upkeep, exile the top two cards of your library. You may play them this turn. If you exiled a land card this way, create a 3/1 red Dinosaur creature token. If you exiled a nonland card this way, create a Treasure token.",
    "Urza, Lord High Artificer": "When Urza enters, create a 0/0 colorless Construct artifact creature token with \"This token gets +1/+1 for each artifact you control.\"\nTap an untapped artifact you control: Add {U}.\n{5}: Shuffle your library, then exile the top card. Until end of turn, you may play that card without paying its mana cost.",
    "Valgavoth, Terror Eater": "Flying, lifelink\nWard—Sacrifice three nonland permanents.\nIf a card you didn't control would be put into an opponent's graveyard from anywhere, exile it instead.\nDuring your turn, you may play cards exiled with Valgavoth. If you cast a spell this way, pay life equal to its mana value rather than pay its mana cost.",
    "Chandra, Torch of Defiance": "+1: Exile the top card of your library. You may cast that card. If you don't, Chandra deals 2 damage to each opponent.\n+1: Add {R}{R}.\n−3: Chandra deals 4 damage to target creature.\n−7: You get an emblem with \"Whenever you cast a spell, this emblem deals 5 damage to any target.\"",
    "Ugin, Eye of the Storms": "When you cast this spell, exile up to one target permanent that's one or more colors.\nWhenever you cast a colorless spell, exile up to one target permanent that's one or more colors.\n+2: You gain 3 life and draw a card.\n0: Add {C}{C}{C}.\n−11: Search your library for any number of colorless nonland cards, exile them, then shuffle. Until end of turn, you may cast those cards without paying their mana costs.",
    "Wild-Magic Sorcerer": "The first spell you cast from exile each turn has cascade. (When you cast your first spell from exile, exile cards from the top of your library until you exile a nonland card that costs less. You may cast it without paying its mana cost. Put the exiled cards on the bottom in a random order.)",
    "Case of the Locked Hothouse": "You may play an additional land on each of your turns.\nTo solve — You control seven or more lands. (If unsolved, solve at the beginning of your end step.)\nSolved — You may look at the top card of your library any time, and you may play lands and cast creature and enchantment spells from the top of your library.",
    "Banner of Kinship": "As this artifact enters, choose a creature type. This artifact enters with a fellowship counter on it for each creature you control of the chosen type.\nCreatures you control of the chosen type get +1/+1 for each fellowship counter on this artifact.",
    "Lively Dirge": "Spree (Choose one or more additional costs.)\n+ {1} — Search your library for a card, put it into your graveyard, then shuffle.\n+ {2} — Return up to two creature cards with total mana value 4 or less from your graveyard to the battlefield.",
    "Eerie Ultimatum": "Return any number of permanent cards with different names from your graveyard to the battlefield.",
    "Ghalta, Stampede Tyrant": "Trample\nWhen Ghalta enters, put any number of creature cards from your hand onto the battlefield.",
}
TYPE = {
    "Bonehoard Dracosaur": "Creature — Dinosaur Dragon", "Urza, Lord High Artificer": "Legendary Creature — Human Artificer",
    "Valgavoth, Terror Eater": "Legendary Creature — Elder Demon", "Chandra, Torch of Defiance": "Legendary Planeswalker — Chandra",
    "Ugin, Eye of the Storms": "Legendary Planeswalker — Ugin", "Wild-Magic Sorcerer": "Creature — Human Sorcerer",
    "Case of the Locked Hothouse": "Enchantment — Case", "Banner of Kinship": "Artifact",
    "Lively Dirge": "Sorcery", "Eerie Ultimatum": "Sorcery", "Ghalta, Stampede Tyrant": "Creature — Elder Dinosaur",
}


def card(name, type_line=None, text=None, **extra):
    type_line = type_line or TYPE[name]
    text = TEXT.get(name, "") if text is None else text
    kinds = {"is_creature": "Creature" in type_line, "is_land": "Land" in type_line, "is_instant": "Instant" in type_line,
             "is_sorcery": "Sorcery" in type_line, "is_legendary": "Legendary" in type_line}
    if kinds["is_creature"]:
        extra.setdefault("power", 2)
        extra.setdefault("toughness", 2)
    return Card(id=name, name=name, type_line=type_line, oracle_text=text, **kinds, **extra)


def engine(players=2):
    return GameEngine.new_game([(f"p{i}", f"P{i}", []) for i in range(1, players + 1)], starting_life=20, starting_hand=0)


def put(eng, c, owner="p1", zone=Zone.BATTLEFIELD, controller=None):
    obj = GameObject(c, owner_id=owner, controller_id=controller or owner, zone=zone)
    bind_from_catalogue(obj)
    obj.summoning_sick = False
    if zone == Zone.BATTLEFIELD:
        eng.state.add_to_battlefield(obj)
    elif zone != Zone.STACK:
        eng.state.player_by_id(owner).add_to_zone(obj, zone)
    return obj


def stack_top(eng, *cards, owner="p1"):
    """Put ``cards`` on top of a library; the last argument ends up on top (library top is index -1)."""
    return [put(eng, c, owner, Zone.LIBRARY) for c in cards]


def run_effects(eng, source, specs):
    eng.rules._apply_effect_specs([spec.to_dict() if hasattr(spec, "to_dict") else spec for spec in specs], source)


def modeled_effects(name):
    parsed = parse_oracle(card(name))
    assert parsed.modeled, (name, parsed.unclaimed)
    return parsed


def ability_effects(parsed, kind):
    return [e for spec in parsed.specs if spec.ability_kind == kind for e in spec.effects]


# --- cluster 7: cast / play the exiled card -------------------------------------------------------------------------

def test_bonehoard_dracosaur_pays_out_per_exiled_card_type():
    # RULE 608.2c: "if you exiled a land card this way" reads exactly the two cards this exile moved.
    parsed = modeled_effects("Bonehoard Dracosaur")
    effects = ability_effects(parsed, "triggered")
    assert [e.type for e in effects] == ["exile_top_of_library", "cast_window_exiled_pool", "create_token", "create_token"]
    assert effects[2].condition == {"kind": "this_way_pool", "pool": "exiled", "card_type": "land"}
    assert effects[3].condition == {"kind": "this_way_pool", "pool": "exiled", "card_type": "land", "negate": True}
    for names, tokens in ((("Forest", "Island"), {"Dinosaur"}), (("Bear", "Cub"), {"Treasure"}),
                          (("Forest", "Bear"), {"Dinosaur", "Treasure"})):
        eng = engine()
        dino = put(eng, card("Bonehoard Dracosaur"))
        stack_top(eng, card(names[0], "Basic Land — Forest" if names[0] in ("Forest", "Island") else "Creature — Bear"),
                  card(names[1], "Basic Land — Island" if names[1] == "Island" else "Creature — Bear"))
        before = {o.name for o in eng.state.battlefield}
        run_effects(eng, dino, effects)
        made = {o.name for o in eng.state.battlefield} - before
        assert made == tokens, (names, made)
        player = eng.state.player_by_id("p1")
        assert len(player.exile) == 2 and all(o.instance_id in eng.state.temp_play_permissions for o in player.exile)


def test_urza_shuffles_then_exiles_one_card_playable_for_free():
    parsed = modeled_effects("Urza, Lord High Artificer")
    effects = [e for spec in parsed.specs if spec.ability_kind == "activated" for e in spec.effects
               if e.type in ("shuffle", "exile_top_of_library", "cast_window_exiled_pool")]
    assert [e.type for e in effects] == ["shuffle", "exile_top_of_library", "cast_window_exiled_pool"]
    assert effects[2].params == {"same_turn_only": True, "free": True}
    eng = engine()
    urza = put(eng, card("Urza, Lord High Artificer"))
    stack_top(eng, card("A", "Creature — Bear"), card("B", "Creature — Bear"), card("C", "Creature — Bear"))
    run_effects(eng, urza, effects)
    player = eng.state.player_by_id("p1")
    assert len(player.exile) == 1 and len(player.library) == 2
    (exiled,) = player.exile
    assert exiled.instance_id in eng.state.free_cast_instance_ids  # RULE 118.9: no mana cost is paid


def test_valgavoth_exiles_with_a_link_and_lets_you_play_by_paying_life():
    eng = engine()
    valgavoth = put(eng, card("Valgavoth, Terror Eater"), "p1")
    # Their creature dies: a card the controller didn't control, going to an opponent's graveyard.
    theirs = put(eng, card("Their Bear", "Creature — Bear", mana_cost_string="{2}", converted_mana_cost=2), "p2")
    eng.rules.put_into_graveyard(theirs)
    assert theirs.zone == Zone.EXILE and theirs in eng.state.player_by_id("p2").exile
    assert [o.instance_id for o in __import__("mtg_analyzer.game.linked_exile", fromlist=["x"]).linked_cards(eng.state, valgavoth)] == [theirs.instance_id]
    # A creature Valgavoth's controller controls but does not own was controlled by them: it is left alone.
    stolen = put(eng, card("Stolen Bear", "Creature — Bear"), "p2", controller="p1")
    eng.rules.put_into_graveyard(stolen)
    assert stolen.zone == Zone.GRAVEYARD
    # The controller's own cards are not an opponent's graveyard.
    mine = put(eng, card("My Bear", "Creature — Bear"), "p1")
    eng.rules.put_into_graveyard(mine)
    assert mine.zone == Zone.GRAVEYARD
    # RULE 118.9: casting an exiled card pays life equal to its mana value (no mana), and only on the controller's turn.
    eng.state.active_player_index = 0
    p1, p2 = eng.state.player_by_id("p1"), eng.state.player_by_id("p2")
    assert eng._cast_pays_life(p1, theirs) and not eng._cast_pays_life(p2, theirs)
    main_phase(eng)
    eng.state.active_player_index = 1
    assert not eng.can_cast(p1, theirs)  # not during an opponent's turn (and it is a creature: no flash)
    eng.state.active_player_index = 0
    assert eng.can_cast(p1, theirs)
    eng.cast_spell(p1, theirs)
    assert p1.life == 18 and theirs.zone == Zone.STACK


def test_chandra_burns_each_opponent_unless_the_exiled_card_is_cast():
    parsed = parse_oracle(card("Chandra, Torch of Defiance"))
    assert not parsed.modeled  # the first +1 is hand-authored (runtime effect), not parsed
    for top in ("Forest", "Bear"):
        eng = engine(3)
        chandra = put(eng, card("Chandra, Torch of Defiance"))
        stack_top(eng, card(top, "Basic Land — Forest" if top == "Forest" else "Creature — Bear", mana_cost_string="{5}"))
        run_effects(eng, chandra, [{"type": "chandra_exile_cast_or_burn", "params": {}}])
        if eng.state.pending_choice or eng.state.resolution_play_choice:
            eng.rules._finish_resolution_play_permission()  # the player declines the offer
        assert eng.state.player_by_id("p2").life == 18 and eng.state.player_by_id("p3").life == 18
        assert eng.state.player_by_id("p1").life == 20
    # A cast spell is not burned: the offer closes through the cast action with the played id.
    eng = engine(2)
    chandra = put(eng, card("Chandra, Torch of Defiance"))
    (bolt,) = stack_top(eng, card("Cheap", "Sorcery", mana_cost_string="{0}"))
    run_effects(eng, chandra, [{"type": "chandra_exile_cast_or_burn", "params": {}}])
    assert bolt.zone == Zone.EXILE and eng.state.resolution_play_choice is not None
    eng.rules._finish_resolution_play_permission(played_id=bolt.instance_id)
    assert eng.state.player_by_id("p2").life == 20


def test_ugin_ultimate_exiles_the_searched_cards_and_opens_a_free_cast_window():
    from mtg_analyzer.game.card_registry.core import specs_for

    eng = engine()
    ugin = put(eng, card("Ugin, Eye of the Storms"))
    rock, bear, wastes, golem = stack_top(
        eng, card("Rock", "Artifact", mana_cost_string="{2}"), card("Bear", "Creature — Bear", mana_cost_string="{G}"),
        card("Wastes", "Basic Land"), card("Golem", "Artifact Creature — Golem", mana_cost_string="{3}"))
    (ultimate,) = [s for s in specs_for(ugin.card) if s.cost and s.cost.get("loyalty") == -11]
    run_effects(eng, ugin, ultimate.effects)
    offered = {o["label"] for o in eng.state.pending_choice["options"]}
    assert offered == {"Rock", "Golem", "Nichts wählen"}  # colorless nonland only (RULE 701.19b)
    eng.rules.resolve_choice(str(golem.instance_id))
    eng.rules.resolve_choice(str(rock.instance_id))
    assert eng.state.pending_choice is None
    assert golem.zone == Zone.EXILE and rock.zone == Zone.EXILE and bear.zone == Zone.LIBRARY and wastes.zone == Zone.LIBRARY
    # The window is for those cards only, this turn, free (RULE 118.9), spells only.
    for obj in (golem, rock):
        assert obj.instance_id in eng.state.temp_play_permissions and obj.instance_id in eng.state.free_cast_instance_ids
    assert bear.instance_id not in eng.state.temp_play_permissions


def test_wild_magic_sorcerer_gives_cascade_to_the_first_spell_cast_from_exile_each_turn():
    from mtg_analyzer.game import continuous

    eng = engine()
    sorcerer = put(eng, card("Wild-Magic Sorcerer"))
    parsed = parse_oracle(card("Wild-Magic Sorcerer"))
    assert parsed.modeled  # PAR-339: the grant is the shared `grant_spell_keyword` row
    p1 = eng.state.player_by_id("p1")

    def cast_event(zone, instance_id):
        return GameEvent(EventType.SPELL_CAST, player_id="p1", instance_id=instance_id, object_types=["creature"],
                         from_zone=zone, from_hand=zone == "hand")

    first, second, from_hand = (put(eng, card(n, "Creature — Bear"), zone=Zone.STACK) for n in ("A", "B", "C"))
    for obj in (first, second, from_hand):
        obj.cast_by_player_id = "p1"
    e1 = cast_event("exile", first.instance_id)
    eng.state.fire_event(e1)
    assert continuous.granted_cast_keyword_instances(eng.state, first, e1, "cascade") == 1
    e2 = cast_event("exile", second.instance_id)
    eng.state.fire_event(e2)
    assert continuous.granted_cast_keyword_instances(eng.state, second, e2, "cascade") == 0  # only the first
    e3 = cast_event("hand", from_hand.instance_id)
    assert continuous.granted_cast_keyword_instances(eng.state, from_hand, e3, "cascade") == 0
    assert sorcerer.controller_id == p1.id


def test_case_of_the_locked_hothouse_looks_and_plays_from_the_top_once_solved():
    parsed = modeled_effects("Case of the Locked Hothouse")
    (grant,) = [e for e in ability_effects(parsed, "static") if e.type == "top_library_permission"]
    assert grant.params == {
        "look": True, "play_lands": True, "cast_spells": True, "spell_criteria": {"type": ["creature", "enchantment"]},
        "active_if": {"kind": "source_solved"},
    }


# --- cluster 8: chosen creature type ---------------------------------------------------------------------------------

def test_banner_of_kinship_enters_with_a_counter_per_creature_of_the_chosen_type():
    parsed = modeled_effects("Banner of Kinship")
    assert [s.ability_kind for s in parsed.specs] == ["enter_replacement", "static"]
    eng = engine()
    for name, kind in (("E1", "Elf"), ("E2", "Elf"), ("G1", "Goblin")):
        put(eng, card(name, f"Creature — {kind}"))
    put(eng, card("Enemy Elf", "Creature — Elf"), "p2")
    banner = put(eng, card("Banner of Kinship"), zone=Zone.HAND)
    banner.chosen_type = "Elf"
    eng.rules._apply_entry_counters(banner)
    assert banner.counters.get("fellowship") == 2  # RULE 614.1c: only the controller's Elves, counted as it enters
    other = put(eng, card("Banner of Kinship"), zone=Zone.HAND)  # no type chosen matches nothing
    eng.rules._apply_entry_counters(other)
    assert other.counters.get("fellowship", 0) == 0


def test_patriarchs_bidding_returns_every_creature_of_any_chosen_type_for_every_player():
    eng = engine(3)
    bidding = put(eng, card("Patriarch's Bidding", "Sorcery", text="Each player chooses a creature type. Each player returns all creature cards of a type chosen this way from their graveyard to the battlefield."), zone=Zone.STACK)
    grave = {}
    for owner, name, kind in (("p1", "Elf A", "Elf"), ("p1", "Goblin A", "Goblin"), ("p2", "Elf B", "Elf"),
                              ("p2", "Zombie B", "Zombie"), ("p3", "Goblin C", "Goblin"), ("p3", "Bear C", "Bear")):
        grave[name] = put(eng, card(name, f"Creature — {kind}"), owner, Zone.GRAVEYARD)
    spec = next(s for s in __import__("mtg_analyzer.game.card_registry.core", fromlist=["x"]).specs_for(bidding.card))
    run_effects(eng, bidding, spec.effects)
    asked = []
    for answer in ("Elf", "Goblin", "elf"):  # RULE 101.4: APNAP order; two players may name the same type
        choice = eng.state.pending_choice
        assert choice["kind"] == "each_player_creature_type"
        asked.append(choice["player_id"])
        eng.rules.resolve_choice(answer)
    assert asked == ["p1", "p2", "p3"]
    on_field = {o.name for o in eng.state.battlefield}
    assert on_field == {"Elf A", "Goblin A", "Elf B", "Goblin C"}
    assert grave["Zombie B"].zone == Zone.GRAVEYARD and grave["Bear C"].zone == Zone.GRAVEYARD


# --- cluster 9: reanimate with a bound ------------------------------------------------------------------------------

def test_lively_dirge_returns_up_to_two_creatures_within_a_total_mana_value_bound():
    parsed = modeled_effects("Lively Dirge")
    (mode,) = [e for spec in parsed.specs if spec.modes for opt in spec.modes["options"][1:] for e in opt]
    assert mode.type == "return_from_graveyard"
    assert mode.params["count"] == 2 and mode.params["total_mana_value_max"] == 4 and mode.params["optional"] is True
    eng = engine()
    src = put(eng, card("Lively Dirge"), zone=Zone.STACK)
    cards = {n: put(eng, card(n, "Creature — Bear", converted_mana_cost=mv, mana_cost_string="{%d}" % mv), "p1", Zone.GRAVEYARD)
             for n, mv in (("Three", 3), ("Two", 2), ("One", 1), ("Five", 5))}
    run_effects(eng, src, [mode])
    offered = {o["label"] for o in eng.state.pending_choice["options"]}
    assert offered == {"Three", "Two", "One", "Nichts wählen"}  # the five can never fit
    eng.rules.resolve_choice(str(cards["Three"].instance_id))
    # RULE 107.1: three already spent; only the one-drop still fits the remaining budget of one.
    assert {o["label"] for o in eng.state.pending_choice["options"]} == {"One", "Nichts wählen"}
    eng.rules.resolve_choice(str(cards["One"].instance_id))
    assert {o.name for o in eng.state.battlefield} == {"Three", "One"}
    assert cards["Two"].zone == Zone.GRAVEYARD and cards["Five"].zone == Zone.GRAVEYARD


def test_eerie_ultimatum_offers_each_name_once():
    parsed = modeled_effects("Eerie Ultimatum")
    (effect,) = ability_effects(parsed, "spell_effect")
    assert effect.params["any_number"] and effect.params["distinct_names"] and effect.params["pick"]
    eng = engine()
    src = put(eng, card("Eerie Ultimatum"), zone=Zone.STACK)
    one, two, other, land = (put(eng, card(n, t), "p1", Zone.GRAVEYARD) for n, t in (
        ("Bear", "Creature — Bear"), ("Bear", "Creature — Bear"), ("Rock", "Artifact"), ("Forest", "Basic Land — Forest")))
    sorcery = put(eng, card("Shock", "Instant"), "p1", Zone.GRAVEYARD)
    run_effects(eng, src, [effect])
    labels = sorted(o["label"] for o in eng.state.pending_choice["options"] if o["id"] != "decline")
    assert labels == ["Bear", "Bear", "Forest", "Rock"]  # permanent cards only; the duplicate is still offered once
    eng.rules.resolve_choice(str(one.instance_id))
    assert sorted(o["label"] for o in eng.state.pending_choice["options"] if o["id"] != "decline") == ["Forest", "Rock"]
    eng.rules.resolve_choice(str(land.instance_id))
    eng.rules.resolve_choice("decline")
    assert {o.instance_id for o in eng.state.battlefield} == {one.instance_id, land.instance_id}
    assert two.zone == Zone.GRAVEYARD and other.zone == Zone.GRAVEYARD and sorcery.zone == Zone.GRAVEYARD


def test_ghalta_puts_any_number_of_creature_cards_from_hand_onto_the_battlefield():
    parsed = modeled_effects("Ghalta, Stampede Tyrant")
    (effect,) = ability_effects(parsed, "triggered")
    assert effect.type == "put_from_hand_onto_battlefield" and effect.params["criteria"] == {"type": "creature"}
    eng = engine()
    ghalta = put(eng, card("Ghalta, Stampede Tyrant"))
    bears = [put(eng, card(f"Bear {i}", "Creature — Bear"), "p1", Zone.HAND) for i in range(3)]
    land = put(eng, card("Forest", "Basic Land — Forest"), "p1", Zone.HAND)
    run_effects(eng, ghalta, [effect])
    for bear in bears[:2]:
        eng.rules.resolve_choice(str(bear.instance_id))
    eng.rules.resolve_choice("decline")  # "any number" ends when the player stops
    on_field = {o.name for o in eng.state.battlefield}
    assert {"Bear 0", "Bear 1"} <= on_field and "Bear 2" not in on_field and land.zone == Zone.HAND
