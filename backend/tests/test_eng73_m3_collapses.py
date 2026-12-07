"""ENG-73 M3: the three alias types that only parameterized their instruction's class are gone.

Each retired factory is rebuilt here from the class it constructed and compared with the surviving type driven by the
params the old spelling implied: same effect state, and (where it moves cards) the same zone moves on a real engine."""
from __future__ import annotations

import pytest

from mtg_analyzer.game.card_catalogue.g.gwyndala_the_progeny import _gwyndala_the_progeny
from mtg_analyzer.game.card_catalogue.s.saheeli_sublime_artificer import _saheeli_sublime_artificer
from mtg_analyzer.game.effects.attachments_transforms import ReturnSelfFromGraveyardToHandEffect
from mtg_analyzer.game.effects.core import GameContext
from mtg_analyzer.game.effects.counters_tokens import BecomeCopyOfTargetUntilEndOfTurnEffect
from mtg_analyzer.game.effects.damage_draw import PutHandCardsOnTopEffect
from mtg_analyzer.game.effects.registry import EffectRegistry
from mtg_analyzer.game.game_engine import GameEngine
from mtg_analyzer.game.isa import EFFECT_TYPES
from mtg_analyzer.models.cards.card import Card
from mtg_analyzer.models.game.game_object import GameObject, Zone
from mtg_analyzer.parser.oracle.catalogue.handlers import match_clause

RETIRED = ("put_hand_cards_on_top", "return_self_from_graveyard_to_library_top", "become_copy_of_target_until_eot")


def _engine() -> GameEngine:
    return GameEngine.new_game([("p1", "Alice", []), ("p2", "Bob", [])], starting_life=20, starting_hand=0)


def _obj(eng: GameEngine, name: str, zone: Zone) -> GameObject:
    obj = GameObject(Card(id=name, name=name, type_line="Instant", is_instant=True), owner_id="p1", zone=zone)
    getattr(eng.state.player_by_id("p1"), zone.value).append(obj)
    return obj


def _state(effect) -> dict:
    return {k: v for k, v in vars(effect).items() if k != "source"}


@pytest.mark.parametrize("name", RETIRED)
def test_retired_names_are_gone(name):
    assert not EffectRegistry.is_registered(name)
    assert name not in EFFECT_TYPES


@pytest.mark.parametrize("params", [{"count": 2}, {"count": 2, "position": "top"}])
def test_put_hand_cards_on_library_defaults_to_the_retired_top_spelling(params):
    legacy = PutHandCardsOnTopEffect(count=2, player=None)
    assert _state(EffectRegistry.create("put_hand_cards_on_library", params)) == _state(legacy)

    def run(effect):
        eng = _engine()
        p = eng.state.player_by_id("p1")
        hand = [_obj(eng, f"H{i}", Zone.HAND) for i in range(2)]
        effect.source = None
        effect.apply(GameContext(eng.state, eng.rules))
        for card in reversed(hand):
            if eng.state.pending_choice is not None:
                eng.resolve_pending_choice(card.instance_id)
        return [o.card.name for o in p.library], [o.card.name for o in p.hand]

    assert run(EffectRegistry.create("put_hand_cards_on_library", params)) == run(legacy) == (["H1", "H0"], [])


def test_the_catalogue_spelling_of_brainstorm_and_brainstone_uses_the_surviving_type():
    from mtg_analyzer.game.card_catalogue.b import brainstone, brainstorm
    import inspect
    for module in (brainstone, brainstorm):
        text = inspect.getsource(module)
        assert "put_hand_cards_on_library" in text and 'EffectSpec("put_hand_cards_on_top"' not in text


def test_return_self_from_graveyard_destination_library_top_matches_the_retired_type():
    [spec] = match_clause("put this card from your graveyard on top of your library")
    assert (spec.type, spec.params) == ("return_self_from_graveyard_to_hand", {"destination": "library_top"})

    def run(effect):
        eng = _engine()
        card = _obj(eng, "Colossus", Zone.GRAVEYARD)
        effect.source = card
        effect.apply(GameContext(eng.state, eng.rules))
        p = eng.state.player_by_id("p1")
        return [o.card.name for o in p.library], [o.card.name for o in p.graveyard], [o.card.name for o in p.hand]

    legacy = ReturnSelfFromGraveyardToHandEffect(destination="library_top")
    new = EffectRegistry.create(spec.type, spec.params)
    assert _state(new) == _state(legacy)
    assert run(new) == run(legacy) == (["Colossus"], [], [])


def test_return_self_from_graveyard_without_destination_still_goes_to_hand():
    legacy = ReturnSelfFromGraveyardToHandEffect(exact_visit=False, destination="hand")
    assert _state(EffectRegistry.create("return_self_from_graveyard_to_hand", {})) == _state(legacy)
    exiled = EffectRegistry.create("return_self_from_graveyard_to_hand", {"exile_instead": True})
    assert exiled.destination == "exile"


def _effect_of(factory):
    [ability] = [a for a in factory() if a.ability_kind == "activated"]
    return ability.effects[0]


def test_saheeli_form_matches_the_retired_until_eot_defaults():
    spec = _effect_of(_saheeli_sublime_artificer)
    assert spec.type == "become_copy_of_target"
    params = {k: v for k, v in spec.params.items() if k != "excludes_source"}  # the binder's stamp, not a factory read
    legacy = BecomeCopyOfTargetUntilEndOfTurnEffect(
        target_kind="artifact_you_control", copy_target_kind="artifact_or_creature_you_control",
        add_types=["Artifact"], group_word=None,
    )
    assert _state(EffectRegistry.create(spec.type, params)) == _state(legacy)


def test_gwyndala_form_matches_the_retired_until_eot_defaults():
    spec = _effect_of(_gwyndala_the_progeny)
    assert spec.type == "become_copy_of_target"
    legacy = BecomeCopyOfTargetUntilEndOfTurnEffect(
        target_kind="artifact_you_control", copy_target_kind="equipment_you_control", group_word="equipment_token",
    )
    assert _state(EffectRegistry.create(spec.type, spec.params)) == _state(legacy)
    assert legacy.group_word == "equipment_token" and legacy.duration == "end_of_turn"


def test_the_surviving_copy_type_without_the_explicit_params_is_the_open_ended_one():
    # The old defaults were not the survivor's: omitting `duration` / `distinct` is True Polymorph's shape.
    open_ended = EffectRegistry.create("become_copy_of_target", {})
    assert open_ended.duration is None and len(open_ended.extra_target_specs) == 1
    assert open_ended.extra_target_specs[0].distinct_from_others is False
