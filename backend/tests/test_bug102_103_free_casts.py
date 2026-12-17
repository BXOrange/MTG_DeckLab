"""BUG-102 / BUG-103 -- every free cast an effect instructs is the ordinary cast, offered through `_request_resolution_play`.

Cascade (RULE 702.85a) and discover (RULE 701.57a) used to write their prompt onto a choice that did not exist when the hit
could not be cast (a `TypeError`), and every direct `cast_without_paying` caller skipped what an ordinary cast does: the
mandatory additional cost (RULE 118.8, 601.2b), targets, cast permissions and cost increases that still apply to a free
cast (RULE 118.9d, 601.2f). All of it runs on a real `GameEngine` with real oracle text from the local card cache.
"""

from __future__ import annotations

import pytest

from mtg_analyzer.game.binding.core import bind_from_catalogue
from mtg_analyzer.game.game_engine import GameEngine
from mtg_analyzer.models.game.events import EventType, GameEvent
from mtg_analyzer.models.game.game_object import GameObject, Zone
from mtg_analyzer.services.card_database import CardDatabase, DEFAULT_DB_PATH
from mtg_analyzer.services.game_session import GameSession

#: Bloodbraid Elf's printed cost, paid exactly so no mana is left over for a cost increase on the cascaded spell.
ELF_COST = {"R": 1, "G": 1, "C": 2}
#: Treasure tokens Hit the Mother Lode makes for a hit of mana value 1 (10 - 1).
MOTHER_LODE_TREASURES = 9
#: Cards in each filler library (any number large enough that the test's own cards are never the whole deck).
LIBRARY_FILLER_CARDS = 10


def _card(name):
    card = CardDatabase(DEFAULT_DB_PATH).get_card(name)
    if card is None:
        pytest.skip(f"{name!r} not present in the local card cache")
    return card


def _engine():
    filler = _card("Grizzly Bears")
    eng = GameEngine.new_game([("p1", "Alice", [filler] * LIBRARY_FILLER_CARDS),
                               ("p2", "Bob", [filler] * LIBRARY_FILLER_CARDS)], starting_hand=0)
    while eng.state.current_phase != "precombat_main":
        eng.advance_step()
    return eng, eng.state.player_by_id("p1")


def _put(eng, name, controller="p1", zone=Zone.BATTLEFIELD):
    obj = GameObject(_card(name), owner_id=controller, zone=zone)
    obj.summoning_sick = False
    bind_from_catalogue(obj)
    if zone == Zone.BATTLEFIELD:
        eng.state.add_to_battlefield(obj)
    else:
        eng.state.player_by_id(controller).add_to_zone(obj, zone)
    return obj


def _on_top(player, *objs):
    """Put ``objs`` on top of ``player``'s library, the first of them topmost."""
    for obj in reversed(objs):
        if obj in player.library:
            player.library.remove(obj)
        player.library.append(obj)


def _library(eng, name, player_id="p1"):
    obj = _put(eng, name, player_id, Zone.LIBRARY)
    return obj


def _cascade(eng, p1, *library_top_first, extra_mana=0):
    """Cast Bloodbraid Elf with ``library_top_first`` on top; return the elf after its cascade trigger resolved."""
    elf = _put(eng, "Bloodbraid Elf", zone=Zone.HAND)
    _on_top(p1, *library_top_first)
    p1.mana_pool.add_many(dict(ELF_COST))
    if extra_mana:
        p1.mana_pool.add("C", extra_mana)
    eng.cast_spell(p1, elf)
    eng.resolve_until_stable()
    return elf


def _offer(eng, p1, spell):
    return next((a for a in eng.resolution_play_actions(p1)
                 if a["type"] == "cast_spell" and a["instance_id"] == spell.instance_id), None)


def _resolve(eng):
    eng.resolve_until_stable()
    while eng.state.stack:
        eng.rules.resolve_top_of_stack()
        eng.resolve_until_stable()


def _bottom_names(p1, count):
    return {o.name for o in p1.library[:count]}


# ---------------------------------------------------------------------------------------------------------------------
# BUG-102: cascade into a hit that cannot be cast
# ---------------------------------------------------------------------------------------------------------------------


class TestCascadeAdditionalCost:
    def test_payable_sacrifice_is_the_casters_pick_and_the_rest_goes_to_the_bottom_after_the_cast(self):
        eng, p1 = _engine()
        keep, pay = _put(eng, "Grizzly Bears"), _put(eng, "Grizzly Bears")
        rites, mountain = _library(eng, "Village Rites"), _library(eng, "Mountain")
        _cascade(eng, p1, mountain, rites)  # the Mountain is exiled first, then the hit
        choice = eng.state.pending_choice
        assert choice["kind"] == "play_during_resolution" and "Village Rites" in choice["prompt"]
        # RULE 702.85a: nothing is bottomed while the cast is still being made.
        assert {o.name for o in p1.exile} == {"Village Rites", "Mountain"}
        offer = _offer(eng, p1, rites)
        assert {o["instance_id"] for o in offer["sacrifice_count_cost"]["options"]} == {keep.instance_id, pay.instance_id}
        eng.play_resolution_card(p1, rites, sacrifice_choices=[pay.instance_id])
        assert pay.zone == Zone.GRAVEYARD and keep.zone == Zone.BATTLEFIELD
        assert rites.zone == Zone.STACK and not p1.exile
        assert p1.library[0].name == "Mountain"  # the miss went to the bottom once the cast was made
        before = len(p1.hand)
        _resolve(eng)
        assert len(p1.hand) == before + 2

    def test_a_hit_with_an_unpayable_cost_goes_to_the_bottom_without_a_choice(self):
        eng, p1 = _engine()
        rites, mountain = _library(eng, "Village Rites"), _library(eng, "Mountain")
        elf = _cascade(eng, p1, mountain, rites)  # no creature to sacrifice (the elf is still on the stack)
        assert eng.state.pending_choice is None and not eng.state.resolution_play_choice
        assert rites.zone == Zone.LIBRARY and not p1.exile
        assert _bottom_names(p1, 2) == {"Village Rites", "Mountain"}
        assert elf.zone in (Zone.STACK, Zone.BATTLEFIELD)

    def test_goblin_grenade_without_a_goblin_does_not_crash(self):
        eng, p1 = _engine()
        _put(eng, "Grizzly Bears")  # a creature, but not a Goblin
        grenade = _library(eng, "Goblin Grenade")
        _cascade(eng, p1, grenade)
        assert eng.state.pending_choice is None
        assert grenade.zone == Zone.LIBRARY and p1.library[0] is grenade

    def test_declining_bottoms_everything_and_sacrifices_nothing(self):
        eng, p1 = _engine()
        bear = _put(eng, "Grizzly Bears")
        rites, mountain = _library(eng, "Village Rites"), _library(eng, "Mountain")
        _cascade(eng, p1, mountain, rites)
        eng.resolve_pending_choice("decline")
        assert bear.zone == Zone.BATTLEFIELD and rites.zone == Zone.LIBRARY and not p1.exile
        assert _bottom_names(p1, 2) == {"Village Rites", "Mountain"}


class TestCascadeTargetsAndPlainSpells:
    def test_a_targeted_hit_with_a_legal_target_is_cast_at_it(self):
        eng, p1 = _engine()
        victim = _put(eng, "Grizzly Bears", controller="p2")
        doom = _library(eng, "Doom Blade")
        _cascade(eng, p1, doom)
        assert _offer(eng, p1, doom) is not None
        eng.play_resolution_card(p1, doom, targets=[victim])
        _resolve(eng)
        assert victim.zone == Zone.GRAVEYARD

    def test_a_targeted_hit_without_a_legal_target_goes_to_the_bottom(self):
        eng, p1 = _engine()
        doom = _library(eng, "Doom Blade")  # no creature anywhere on the battlefield
        _cascade(eng, p1, doom)
        assert eng.state.pending_choice is None and doom.zone == Zone.LIBRARY and p1.library[0] is doom

    def test_a_plain_hit_is_cast_as_before(self):
        eng, p1 = _engine()
        divination = _library(eng, "Divination")
        _cascade(eng, p1, divination)
        eng.play_resolution_card(p1, divination)
        before = len(p1.hand)
        _resolve(eng)
        assert len(p1.hand) == before + 2 and divination.zone == Zone.GRAVEYARD


class TestCostIncreaseOnAFreeCast:
    def test_a_cost_increase_still_applies_and_blocks_a_cast_nobody_can_pay_for(self):
        eng, p1 = _engine()
        _put(eng, "Thalia, Guardian of Thraben", controller="p2")  # RULE 118.9d: noncreature spells cost {1} more
        divination = _library(eng, "Divination")
        _cascade(eng, p1, divination)  # no mana left over for the {1}
        assert eng.state.pending_choice is None and divination.zone == Zone.LIBRARY

    def test_the_increase_is_paid_when_the_mana_is_there(self):
        eng, p1 = _engine()
        _put(eng, "Thalia, Guardian of Thraben", controller="p2")
        divination = _library(eng, "Divination")
        _cascade(eng, p1, divination, extra_mana=1)
        offer = _offer(eng, p1, divination)
        assert offer is not None and not offer.get("locked")
        eng.play_resolution_card(p1, divination)
        assert divination.zone == Zone.STACK and p1.mana_pool.total() == 0  # exactly the {1} tax was spent


# ---------------------------------------------------------------------------------------------------------------------
# BUG-103: discover and every other direct free cast
# ---------------------------------------------------------------------------------------------------------------------


class TestDiscover:
    def test_castable_hit_offers_cast_or_hand_with_the_sacrifice_pick(self):
        eng, p1 = _engine()
        keep, pay = _put(eng, "Grizzly Bears"), _put(eng, "Grizzly Bears")
        rites, mountain = _library(eng, "Village Rites"), _library(eng, "Mountain")
        _on_top(p1, mountain, rites)
        eng.rules._request_discover(p1, 3)
        choice = eng.state.pending_choice
        assert choice["kind"] == "play_during_resolution" and choice["prompt"].startswith("Discover")
        assert [o["label"] for o in choice["options"]] == ["Auf die Hand nehmen"]
        assert {"cast_spell", "decline"} == {a["type"] for a in eng.resolution_play_actions(p1)}
        eng.play_resolution_card(p1, rites, sacrifice_choices=[pay.instance_id])
        assert pay.zone == Zone.GRAVEYARD and keep.zone == Zone.BATTLEFIELD and rites.zone == Zone.STACK
        assert rites not in p1.hand and p1.library[0].name == "Mountain" and not p1.exile

    def test_unpayable_cost_puts_the_hit_into_the_hand_without_a_choice(self):
        eng, p1 = _engine()
        rites, mountain = _library(eng, "Village Rites"), _library(eng, "Mountain")
        _on_top(p1, mountain, rites)
        eng.rules._request_discover(p1, 3)  # no creature to sacrifice
        assert eng.state.pending_choice is None
        assert rites in p1.hand and rites.zone == Zone.HAND  # RULE 701.57a: "If you don't cast it, put it into your hand"
        assert p1.library[0].name == "Mountain" and not p1.exile

    def test_declined_goes_to_the_hand_and_nothing_is_sacrificed(self):
        eng, p1 = _engine()
        bear = _put(eng, "Grizzly Bears")
        rites = _library(eng, "Village Rites")
        _on_top(p1, rites)
        eng.rules._request_discover(p1, 3)
        eng.resolve_pending_choice("decline")
        assert rites in p1.hand and bear.zone == Zone.BATTLEFIELD

    def test_targeted_hit_with_and_without_a_legal_target(self):
        eng, p1 = _engine()
        victim = _put(eng, "Grizzly Bears", controller="p2")
        doom = _library(eng, "Doom Blade")
        _on_top(p1, doom)
        eng.rules._request_discover(p1, 3)
        eng.play_resolution_card(p1, doom, targets=[victim])
        _resolve(eng)
        assert victim.zone == Zone.GRAVEYARD

        eng2, q1 = _engine()
        doom2 = _library(eng2, "Doom Blade")
        _on_top(q1, doom2)
        eng2.rules._request_discover(q1, 3)  # nothing to target
        assert eng2.state.pending_choice is None and doom2 in q1.hand

    def test_plain_hit_is_cast_for_free(self):
        eng, p1 = _engine()
        divination = _library(eng, "Divination")
        _on_top(p1, divination)
        eng.rules._request_discover(p1, 3)
        eng.play_resolution_card(p1, divination)
        before = len(p1.hand)
        _resolve(eng)
        assert len(p1.hand) == before + 2

    def test_a_cost_increase_makes_an_unpayable_hit_go_to_the_hand(self):
        eng, p1 = _engine()
        _put(eng, "Thalia, Guardian of Thraben", controller="p2")
        divination = _library(eng, "Divination")
        _on_top(p1, divination)
        eng.rules._request_discover(p1, 3)
        assert eng.state.pending_choice is None and divination in p1.hand

    def test_cast_limit_still_forces_a_big_hit_into_the_hand(self):
        eng, p1 = _engine()
        _put(eng, "Grizzly Bears")
        divination = _library(eng, "Divination")
        _on_top(p1, divination)
        eng.rules._request_discover(p1, 10, cast_limit=2)  # mana value 3 is over the cap: it can only be taken
        assert eng.state.pending_choice is None and divination in p1.hand

    @pytest.mark.parametrize("creature", [True, False])
    def test_hit_the_mother_lode_makes_its_treasures_after_the_cast_or_the_hand(self, creature):
        eng, p1 = _engine()
        if creature:
            _put(eng, "Grizzly Bears")
        rites = _library(eng, "Village Rites")
        lode = _put(eng, "Hit the Mother Lode", zone=Zone.HAND)
        _on_top(p1, rites)
        for colour in "WUBRG":
            p1.mana_pool.add(colour, 4)
        p1.mana_pool.add("C", 4)
        eng.cast_spell(p1, lode)
        eng.resolve_until_stable()
        if creature:
            assert eng.state.pending_choice["kind"] == "play_during_resolution"
            eng.play_resolution_card(p1, rites)
            assert rites.zone == Zone.STACK
        else:
            assert eng.state.pending_choice is None and rites in p1.hand
        treasures = [o for o in eng.state.battlefield if o.card.name == "Treasure"]
        assert len(treasures) == MOTHER_LODE_TREASURES and all(t.tapped for t in treasures)


class TestOtherFreeCasts:
    def test_search_to_cast_free_pays_the_additional_cost_or_leaves_the_card_in_the_library(self):
        # Sunforger: "Search your library for a red or white instant card ... and cast that card without paying its mana cost."
        eng, p1 = _engine()
        fling = _library(eng, "Fling")
        eng.rules._request_search(p1, {"type": "Instant"}, "cast_free")
        eng.rules.resolve_choice(fling.instance_id)
        assert eng.state.pending_choice is None and fling.zone == Zone.LIBRARY and fling in p1.library  # no creature

        eng2, q1 = _engine()
        bear = _put(eng2, "Grizzly Bears")
        fling2 = _library(eng2, "Fling")
        eng2.rules._request_search(q1, {"type": "Instant"}, "cast_free")
        eng2.rules.resolve_choice(fling2.instance_id)
        assert eng2.state.pending_choice["kind"] == "play_during_resolution"
        assert "decline" not in {a["type"] for a in eng2.resolution_play_actions(q1)}  # "cast", not "may cast"
        eng2.play_resolution_card(q1, fling2, targets=[eng2.state.player_by_id("p2")], sacrifice_choices=[bear.instance_id])
        assert bear.zone == Zone.GRAVEYARD and fling2.zone == Zone.STACK

    def test_choose_objects_cast_free_uses_the_ordinary_cast(self):
        eng, p1 = _engine()
        rites = _put(eng, "Village Rites", zone=Zone.HAND)
        eng.rules._request_choose_objects(p1, [rites], "cast_free", count=1, optional=True)
        eng.rules.resolve_choice(str(rites.instance_id))
        assert eng.state.pending_choice is None and rites.zone == Zone.HAND  # nothing to sacrifice: it stays in hand

        eng2, q1 = _engine()
        bear = _put(eng2, "Grizzly Bears")
        rites2 = _put(eng2, "Village Rites", zone=Zone.HAND)
        eng2.rules._request_choose_objects(q1, [rites2], "cast_free", count=1, optional=True)
        eng2.rules.resolve_choice(str(rites2.instance_id))
        eng2.play_resolution_card(q1, rites2, sacrifice_choices=[bear.instance_id])
        assert bear.zone == Zone.GRAVEYARD and rites2.zone == Zone.STACK

    def test_dig_until_cast_free_hit(self):
        eng, p1 = _engine()
        rites = _library(eng, "Village Rites")
        _on_top(p1, rites)
        eng.rules.dig_until(p1, {"without_type": "land"}, hit_destination="cast_free", rest_destination="library_bottom_random")
        assert eng.state.pending_choice is None and rites.zone == Zone.EXILE  # uncastable: it stays where the dig put it

        eng2, q1 = _engine()
        bear = _put(eng2, "Grizzly Bears")
        rites2 = _library(eng2, "Village Rites")
        _on_top(q1, rites2)
        eng2.rules.dig_until(q1, {"without_type": "land"}, hit_destination="cast_free", rest_destination="library_bottom_random")
        eng2.play_resolution_card(q1, rites2, sacrifice_choices=[bear.instance_id])
        assert bear.zone == Zone.GRAVEYARD and rites2.zone == Zone.STACK

    def test_word_of_command_target_casts_with_their_own_permanents_under_the_casters_control(self):
        eng, p1 = _engine()
        p2 = eng.state.player_by_id("p2")
        mine = _put(eng, "Grizzly Bears")  # the caster's creature can not pay for the target's spell
        rites = _put(eng, "Village Rites", controller="p2", zone=Zone.HAND)
        eng.rules._request_word_of_command(p1, p2)
        eng.resolve_pending_choice(str(rites.instance_id))
        assert eng.state.pending_choice is None and rites.zone == Zone.HAND  # "if able": nothing of theirs to sacrifice
        assert eng.state.word_of_command is None and mine.zone == Zone.BATTLEFIELD

        eng2, q1 = _engine()
        q2 = eng2.state.player_by_id("p2")
        theirs = _put(eng2, "Grizzly Bears", controller="p2")
        rites2 = _put(eng2, "Village Rites", controller="p2", zone=Zone.HAND)
        eng2.rules._request_word_of_command(q1, q2)
        eng2.resolve_pending_choice(str(rites2.instance_id))
        choice = eng2.state.pending_choice
        assert choice["kind"] == "play_during_resolution" and choice["player_id"] == "p2"
        assert eng2.state.decider_for("p2") == "p1" and eng2.state.word_of_command is not None  # RULE 724 window still open
        eng2.play_resolution_card(q2, rites2, sacrifice_choices=[theirs.instance_id])
        assert theirs.zone == Zone.GRAVEYARD and rites2.zone == Zone.STACK and eng2.state.word_of_command is None

    @pytest.mark.parametrize("name, castable", [("Village Rites", True), ("Goblin Grenade", False)])
    def test_memory_vampire_offers_the_cast_and_leaves_an_uncastable_card_in_the_graveyard(self, name, castable):
        eng, p1 = _engine()
        p2 = eng.state.player_by_id("p2")
        p2.library.clear()  # the mill ("that many cards") must not add a better card to the graveyard
        vampire = _put(eng, "Memory Vampire")  # a creature to sacrifice, but not a Goblin
        _put(eng, "Blightsteel Colossus", zone=Zone.GRAVEYARD)  # collect evidence 9 needs mana value 9 in the graveyard
        card = _put(eng, name, controller="p2", zone=Zone.GRAVEYARD)
        eng.state.fire_event(GameEvent(EventType.DAMAGE, source_id=vampire.instance_id, target_id="p2",
                                       amount=1, combat=True, is_player=True))
        eng.resolve_until_stable()
        # BUG-108 (RULE 115.1a): "any number of target players" is the controller's announcement; naming the damaged player.
        assert eng.state.pending_choice["kind"] == "trigger_target_multi"
        eng.resolve_pending_choice("p2")
        eng.resolve_pending_choice("stop")
        eng.resolve_until_stable()
        # BUG-108 (RULE 701.59a): collecting evidence 9 is the player's own payment (one card holds all nine, so no pick).
        assert eng.state.pending_choice["kind"] == "pay_cost_then"
        eng.resolve_pending_choice("pay")
        eng.resolve_until_stable()
        if castable:
            # RULE 603.12: the reflexive trigger's "target nonland card" is announced first.
            assert eng.state.pending_choice["kind"] == "trigger_target"
            eng.resolve_pending_choice(str(card.instance_id))
            eng.resolve_until_stable()
            choice = eng.state.pending_choice
            assert choice["kind"] == "play_during_resolution" and choice["player_id"] == "p1"
            assert "decline" in {a["type"] for a in eng.resolution_play_actions(p1)}  # "you may cast"
            eng.resolve_pending_choice("decline")
        else:
            # RULE 115: a card can be targeted whether or not it can then be cast; the offer just does not open.
            assert eng.state.pending_choice["kind"] == "trigger_target"
            eng.resolve_pending_choice(str(card.instance_id))
            eng.resolve_until_stable()
            assert eng.state.pending_choice is None
        assert card in p2.graveyard


# ---------------------------------------------------------------------------------------------------------------------
# Undo / clone during the choice, and the whole thing through a GameSession
# ---------------------------------------------------------------------------------------------------------------------


class TestSessionAndClone:
    def _opened(self):
        eng, p1 = _engine()
        keep, pay = _put(eng, "Grizzly Bears"), _put(eng, "Grizzly Bears")
        rites, mountain = _library(eng, "Village Rites"), _library(eng, "Mountain")
        session = GameSession(eng, require_setup=False)
        _cascade(eng, p1, mountain, rites)
        return session, eng, p1, rites, keep, pay

    def test_the_offer_survives_a_state_clone_with_its_chosen_group(self):
        session, eng, p1, rites, keep, pay = self._opened()
        clone = eng.state.clone()
        assert clone.pending_choice["kind"] == "play_during_resolution" and clone.resolution_play_choice is not None
        assert clone.pending_choice["prompt"] == eng.state.pending_choice["prompt"]
        twin = GameEngine(clone)
        cp1 = clone.player_by_id("p1")
        cloned_rites = clone.find_object(rites.instance_id)
        victim = clone.find_object(pay.instance_id)
        twin.play_resolution_card(cp1, cloned_rites, sacrifice_choices=[victim.instance_id])
        assert victim.zone == Zone.GRAVEYARD or clone.find_object(victim.instance_id).zone == Zone.GRAVEYARD
        assert clone.find_object(rites.instance_id).zone == Zone.STACK
        assert rites.zone == Zone.EXILE  # the original is untouched

    def test_a_bot_style_answer_through_the_session_pays_the_pick_and_undo_restores_the_offer(self):
        session, eng, p1, rites, keep, pay = self._opened()
        cast = next(a for a in session.legal_actions("p1") if a["type"] == "cast_spell" and a["instance_id"] == rites.instance_id)
        assert cast["sacrifice_count_cost"]["options"]  # an answerable choice: the pool is on the offer
        answer = dict(cast, sacrifice_choices=[pay.instance_id])
        session.apply_action(answer, "p1")
        assert pay.zone == Zone.GRAVEYARD and keep.zone == Zone.BATTLEFIELD and rites.zone == Zone.STACK
        session.rewind(1)
        state = session.engine.state
        assert state.pending_choice and state.pending_choice["kind"] == "play_during_resolution"
        restored_pay = state.find_object(pay.instance_id)
        assert restored_pay.zone == Zone.BATTLEFIELD
        assert state.find_object(rites.instance_id).zone == Zone.EXILE
