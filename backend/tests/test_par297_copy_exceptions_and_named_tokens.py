"""PAR-297 round 3: copy-token "except" tails, self copies, enchanted-creature copies, become-a-copy noun phrases and
named noncreature tokens with quoted abilities.

Everything goes through the real parse -> bind -> trigger/activate -> resolve path. Rules: RULE 707.2 (copiable values),
707.9a/b (an "except" clause becomes part of the copiable values, so a further copy keeps it), 707.8 / 608.2h (a copy of a
copy, last-known information), 111.4 / 111.10 / 113.1a (a token's own name and abilities), 303.4 (the enchanted permanent).
"""
from __future__ import annotations

from mtg_analyzer.parser.oracle.target_frames import kind_names

from mtg_analyzer.game.binding.core import bind_from_catalogue
from mtg_analyzer.game.game_engine import GameEngine
from mtg_analyzer.models.cards.card import Card
from mtg_analyzer.models.game.events import EventType, GameEvent
from mtg_analyzer.models.game.game_object import GameObject, Zone
from mtg_analyzer.parser.oracle import parse_oracle

TYRANT = ("When this creature dies, if it's not a token, create a token that's a copy of it, except it's an artifact in "
          "addition to its other types.")
PATRIARCH = ("Whenever a creature with an infection counter on it dies, you create a token that's a copy of that creature, "
             "except it's a Tyranid in addition to its other types.")
BRENARD = ('Whenever another nontoken creature you control dies, you may exile it. If you do, create a token that\'s a copy '
           'of that creature, except it\'s a 1/1 Food Golem artifact creature in addition to its other types and it has '
           '"{2}, {T}, Sacrifice this token: You gain 3 life."')
NOTARY = ("When this creature enters, if they're not a token, create 2 tokens that are copies of them, except the tokens "
          "aren't legendary.")
BIOMANCY = ('Create X tokens that are copies of target creature you control, except they have "When this creature enters, '
            'it fights up to one target creature you don\'t control."')
FOOTSTEPS = "At the beginning of your upkeep, create a token that's a copy of enchanted creature."
MIMICRY = ("At the beginning of your upkeep, create a token that's a copy of enchanted creature, except it's a Spirit in "
           "addition to its other types.")
HULKLING = ("Whenever you cast a noncreature spell, this creature becomes a copy of up to one other target creature until "
            "end of turn, except its name is Hulkling, Young Avenger, it's 4/4, and it has flying and this ability.")
SUNFRILL = ("Whenever this creature attacks, you may have it become a copy of another target Dinosaur you control, except "
            "its name is Sunfrill Imitator and it has this ability.")
TILONALLI = ("Whenever this creature attacks, it becomes a copy of another target nonlegendary attacking creature until "
             "end of turn.")
TALENT = 'When this creature enters, create a colorless Equipment artifact token named Sword with "Equipped creature gets +1/+1" and equip {2}.'
TEZZERET = '{3}, {T}: Create a colorless Snow artifact token named Icy Manalith with "{T}: Add one mana of any color."'
KABOOM = ('At the beginning of your upkeep, create a colorless artifact token named Land Mine with "{R}, Sacrifice this '
          'artifact: It deals 2 damage to target attacking creature without flying."')


def _creature(name, text="", power=2, toughness=2, type_line="Creature — Bear", legendary=False):
    return Card(id=name, name=name, type_line=type_line, is_creature=True, power=power, toughness=toughness,
                oracle_text=text, mana_cost_string="{1}", converted_mana_cost=1, is_legendary=legendary)


def _aura(name, text):
    return Card(id=name, name=name, type_line="Enchantment — Aura", oracle_text="Enchant creature\n" + text,
                mana_cost_string="{1}", converted_mana_cost=1)


def _engine():
    eng = GameEngine.new_game([("p1", "Alice", []), ("p2", "Bob", [])], starting_life=20, starting_hand=0)
    eng.begin_turn()
    eng.state.current_step = "main1"
    return eng


def _bf(eng, card, owner="p1"):
    obj = GameObject(card, owner_id=owner, zone=Zone.BATTLEFIELD)
    obj.summoning_sick = False
    bind_from_catalogue(obj)
    eng.state.add_to_battlefield(obj)
    eng.recompute_continuous_effects()
    return obj


def _tokens(eng, name=None, owner="p1"):
    return [o for o in eng.state.permanents_controlled_by(owner) if o.is_token and (name is None or o.name == name)]


def _kill(eng, obj):
    eng.rules.destroy(obj)
    eng.resolve_until_stable()


def _sorcery(name, text):
    return Card(id=name, name=name, type_line="Sorcery", oracle_text=text, mana_cost_string="{1}",
                converted_mana_cost=1, is_sorcery=True)


def _modeled(name, text, **kw):
    return parse_oracle(_creature(name, text, **kw)).modeled


# -- copy-token "except" tails ----------------------------------------------------------------------------------------


def test_cards_model_and_neighbouring_tails_stay_closed():
    for name, text in (("Vaultborn Tyrant", TYRANT), ("Genestealer Patriarch", PATRIARCH), ("Brenard", BRENARD),
                       ("Notary Hobbits", NOTARY)):
        assert _modeled(name, text), name
    assert parse_oracle(_sorcery("Aggressive Biomancy", BIOMANCY)).modeled
    # an unmodeled piece of the tail keeps the whole clause unclaimed; so does a quoted ability nothing models
    assert not _modeled("X", "When this creature dies, create a token that's a copy of it, except it frobnicates.")
    assert not _modeled("Y", 'Whenever a creature dies, create a token that\'s a copy of that creature, except it has '
                             '"Frobnicate the plinth."')


def test_self_dies_copy_gets_the_exception_and_a_copy_of_the_copy_keeps_it():
    eng = _engine()
    tyrant = _bf(eng, _creature("Vaultborn Tyrant", TYRANT, 6, 6))
    _kill(eng, tyrant)
    [token] = _tokens(eng, "Vaultborn Tyrant")
    assert token.card.is_artifact or "Artifact" in token.card.type_line and token.is_creature
    # RULE 707.9b: the exception is a copiable value, so copying the token copies "artifact" too
    [clone] = eng.rules.copy_permanent("p1", token)
    assert "Artifact" in clone.card.type_line


def test_self_dies_copy_is_not_made_when_the_source_is_a_token():
    eng = _engine()
    tyrant = _bf(eng, _creature("Vaultborn Tyrant", TYRANT, 6, 6))
    _kill(eng, tyrant)
    [token] = _tokens(eng, "Vaultborn Tyrant")
    _kill(eng, token)  # RULE 111.1 / 603.4: "if it's not a token"
    assert not _tokens(eng, "Vaultborn Tyrant")


def test_enters_copy_of_a_plural_named_card_makes_two_nonlegendary_tokens_only_when_not_a_token():
    eng = _engine()
    hobbits = _bf(eng, _creature("The Notary Hobbits", NOTARY, 3, 3, legendary=True, type_line="Legendary Creature — Hobbit"))
    eng.state.fire_event(GameEvent(EventType.ENTERS_BATTLEFIELD, instance_id=hobbits.instance_id,
                                   subject_zone_incarnations={"instance_id": hobbits.zone_incarnation}))
    eng.resolve_until_stable()
    copies = _tokens(eng, "The Notary Hobbits")
    assert len(copies) == 2 and not any(c.card.is_legendary for c in copies)
    eng.state.fire_event(GameEvent(EventType.ENTERS_BATTLEFIELD, instance_id=copies[0].instance_id,
                                   subject_zone_incarnations={"instance_id": copies[0].zone_incarnation}))
    eng.resolve_until_stable()
    assert len(_tokens(eng, "The Notary Hobbits")) == 2  # a token copy's own entry makes no more (RULE 603.4)


def test_group_death_copy_uses_you_create_and_the_last_battlefield_visit():
    eng = _engine()
    _bf(eng, _creature("Genestealer Patriarch", PATRIARCH, 3, 3, type_line="Creature — Tyranid"))
    victim = _bf(eng, _creature("Ogre", "", 3, 3, type_line="Creature — Ogre"))
    victim.counters["infection"] = 1
    _kill(eng, victim)
    [token] = _tokens(eng, "Ogre")
    assert token.has_subtype("Tyranid") and token.has_subtype("Ogre")
    assert not token.counters  # RULE 707.2: counters are not copiable


def test_quoted_exception_ability_belongs_to_the_token_and_to_copies_of_it():
    eng = _engine()
    bear = _bf(eng, _creature("Grizzly Bears"))
    spec = parse_oracle(_sorcery("Aggressive Biomancy", BIOMANCY)).specs[0]
    copy_effect = spec.effects[0]
    assert copy_effect.params["add_ability_lines"] == ["when ~ enters, it fights up to one target creature you don't control"] \
        or "fights" in copy_effect.params["add_ability_lines"][0]
    [token] = eng.rules.copy_permanent("p1", bear, add_ability_lines=copy_effect.params["add_ability_lines"])
    assert token.triggered_abilities  # the quoted ability is bound on the token
    [again] = eng.rules.copy_permanent("p1", token)  # RULE 707.9a: part of the copiable values
    assert again.triggered_abilities


def test_exile_then_copy_with_exceptions_is_gated_on_the_exile():
    eng = _engine()
    _bf(eng, _creature("Brenard, Ginger Sculptor", BRENARD, 2, 2))
    victim = _bf(eng, _creature("Ogre", "", 4, 4, type_line="Creature — Ogre"))
    _kill(eng, victim)
    assert eng.state.pending_choice is not None  # "you may exile it" is offered
    eng.resolve_pending_choice("do")
    eng.resolve_until_stable()
    assert [c.name for c in eng.state.player_by_id("p1").exile] == ["Ogre"]
    [token] = _tokens(eng, "Ogre")
    eng.recompute_continuous_effects()
    assert (token.power, token.toughness) == (1, 1)
    assert token.has_subtype("Food") and token.has_subtype("Golem") and token.card.is_artifact and token.is_creature
    assert any(a for a in token.activated_abilities)  # the quoted "{2}, {T}, Sacrifice this token: gain 3 life"


def test_declining_the_exile_makes_no_copy():
    eng = _engine()
    _bf(eng, _creature("Brenard, Ginger Sculptor", BRENARD, 2, 2))
    victim = _bf(eng, _creature("Ogre", "", 4, 4, type_line="Creature — Ogre"))
    _kill(eng, victim)
    eng.resolve_pending_choice("decline")
    eng.resolve_until_stable()
    assert not _tokens(eng, "Ogre") and [c.name for c in eng.state.player_by_id("p1").graveyard] == ["Ogre"]


# -- enchanted-creature copies ----------------------------------------------------------------------------------------


def test_aura_copies_the_enchanted_creature_with_its_exception():
    eng = _engine()
    host = _bf(eng, _creature("Bear", "Flying", 2, 2))
    aura = _bf(eng, _aura("Ghastly Mimicry", MIMICRY))
    aura.attached_to = host.instance_id
    eng.state.fire_event(GameEvent(EventType.STEP_BEGIN, step="upkeep"))
    eng.resolve_until_stable()
    [token] = _tokens(eng, "Bear")
    assert token is not host and token.has_subtype("Spirit") and token.has_subtype("Bear")
    # RULE 303.4: nothing is copied from a different creature, and the aura itself is not copied
    assert not _tokens(eng, "Ghastly Mimicry")


def test_plain_aura_copy_has_no_exception_and_nothing_to_copy_when_unattached():
    eng = _engine()
    host = _bf(eng, _creature("Bear", "", 2, 2))
    aura = _bf(eng, _aura("Followed Footsteps", FOOTSTEPS))
    eng.state.fire_event(GameEvent(EventType.STEP_BEGIN, step="upkeep"))
    eng.resolve_until_stable()
    assert not _tokens(eng, "Bear")  # unattached: no object to copy
    aura.attached_to = host.instance_id
    eng.state.fire_event(GameEvent(EventType.STEP_BEGIN, step="upkeep"))
    eng.resolve_until_stable()
    [token] = _tokens(eng, "Bear")
    assert not token.has_subtype("Spirit")


# -- become a copy: noun phrases and base P/T ---------------------------------------------------------------------------


def test_become_copy_noun_phrase_cards_model():
    for name, text in (("Hulkling, Young Avenger", HULKLING), ("Sunfrill Imitator", SUNFRILL), ("Tilonalli's Skinshifter", TILONALLI)):
        assert _modeled(name, text), name


def test_become_copy_base_pt_exception_is_part_of_the_copiable_values():
    eng = _engine()
    hulk = _bf(eng, _creature("Hulkling, Young Avenger", HULKLING, 2, 2, legendary=True, type_line="Legendary Creature — Human"))
    target = _bf(eng, _creature("Wurm", "Trample", 1, 1, type_line="Creature — Wurm"))
    spec = parse_oracle(_creature("Hulkling, Young Avenger", HULKLING)).specs[0].effects[0]
    assert spec.params["set_power"] == 4 and spec.params["set_toughness"] == 4
    eng.rules.become_copy_until_end_of_turn(hulk, target, set_power=4, set_toughness=4)
    eng.recompute_continuous_effects()
    assert (hulk.power, hulk.toughness) == (4, 4)
    # RULE 707.9b: a clone copying the 4/4 copy is 4/4 as well
    [clone] = eng.rules.copy_permanent("p1", hulk)
    eng.recompute_continuous_effects()
    assert (clone.power, clone.toughness) == (4, 4)


def test_sunfrill_pool_is_only_dinosaurs_you_control_other_than_itself():
    spec = parse_oracle(_creature("Sunfrill Imitator", SUNFRILL)).specs[0].effects[0]
    assert spec.params["creature_filter"] == {"subtype": "Dinosaur"}
    assert kind_names(spec.params)["target_kind"] == "other_creature_you_control" and spec.params["excludes_source"]


def test_tilonalli_pool_is_nonlegendary_attacking_creatures():
    spec = parse_oracle(_creature("Tilonalli's Skinshifter", TILONALLI)).specs[0].effects[0]
    assert spec.params["creature_filter"] == {"nonlegendary": True, "attacking": True}
    assert kind_names(spec.params)["target_kind"] == "other_creature"


# -- named noncreature tokens with quoted abilities --------------------------------------------------------------------


def test_named_token_cards_model_and_unmodeled_ability_stays_closed():
    assert _modeled("Blacksmith's Talent", TALENT) and _modeled("Tezzeret", TEZZERET)
    assert not _modeled("Odd", 'When this creature enters, create a colorless artifact token named Odd with "Frobnicate the plinth."')
    # a bare "artifact token" with neither a name nor a subtype names nothing
    assert not _modeled("Bare", "When this creature enters, create a colorless artifact token.")


def test_equipment_token_carries_its_static_ability_and_equip():
    eng = _engine()
    smith = _bf(eng, _creature("Iron Hills Blacksmith", TALENT))
    eng.state.fire_event(GameEvent(EventType.ENTERS_BATTLEFIELD, instance_id=smith.instance_id,
                                   subject_zone_incarnations={"instance_id": smith.zone_incarnation}))
    eng.resolve_until_stable()
    [sword] = _tokens(eng, "Sword")
    assert sword.has_subtype("Equipment") and sword.card.is_artifact and not sword.is_creature
    assert sword.parametric_keywords.get("equip") and sword.activated_abilities  # equip {2}, bound from the quoted text
    # RULE 301.5: equipping it buffs the creature
    eng.recompute_continuous_effects()
    sword.attached_to = smith.instance_id
    eng.recompute_continuous_effects()
    assert (smith.power, smith.toughness) == (3, 3)


def test_snow_mana_token_has_the_supertype_and_taps_for_mana():
    eng = _engine()
    maker = _bf(eng, _creature("Svella", TEZZERET.replace("{3}, {T}", "{T}")))
    eng.activate_ability(eng.state.player_by_id("p1"), maker, 0)
    eng.resolve_until_stable()
    [mana] = _tokens(eng, "Icy Manalith")
    assert "Snow" in mana.card.type_line and mana.card.is_artifact and not mana.is_creature  # RULE 205.4a
    assert eng.tap_for_mana(eng.state.player_by_id("p1"), mana)
    assert mana.tapped


def test_a_copy_of_the_spell_is_not_the_source_and_pronoun_forms_stay_scoped():
    # "an opponent casts ... copy of it" names the spell, which no copy row models: closed, never the source (RULE 707.10)
    assert not _modeled("Welcome", "Whenever an opponent casts a creature spell, create a token that's a copy of it, "
                                   "except it's 1/1.")
    assert _modeled("Skitter", "When this creature enters, if you cast it, create 2 tokens that are copies of it.")


def test_lotus_token_taps_and_sacrifices_for_three_mana():
    eng = _engine()
    maker = _bf(eng, _creature("Kwia", 'When this creature enters, create a colorless artifact token named Lotus with '
                                         '"{T}, Sacrifice this token: Add three mana of any one color."'))
    eng.state.fire_event(GameEvent(EventType.ENTERS_BATTLEFIELD, instance_id=maker.instance_id,
                                   subject_zone_incarnations={"instance_id": maker.zone_incarnation}))
    eng.resolve_until_stable()
    [lotus] = _tokens(eng, "Lotus")
    assert eng.tap_for_mana(eng.state.player_by_id("p1"), lotus, color_split={"G": 3})
    assert lotus.zone != Zone.BATTLEFIELD  # sacrificed as a cost


def test_self_copy_rewrite_leaves_a_body_with_another_object_alone():
    from mtg_analyzer.parser.oracle.segmenter.trigger_heads import spell_self_copies_itself

    # Miss Highwater: "it" is each artifact or creature of the loop, never the source
    loop = ("whenever ~ deals combat damage to a player, for each artifact and creature they controlled, "
            "create a token that's a copy of it.")
    assert spell_self_copies_itself(loop) == loop
    assert spell_self_copies_itself("when ~ dies, create a token that's a copy of it.") == \
        "when ~ dies, create a token that's a copy of ~."
    assert spell_self_copies_itself("when ~ enters, exile that creature. create a token that's a copy of it.") \
        .endswith("copy of it.")
