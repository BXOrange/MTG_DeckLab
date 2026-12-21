"""BUG-92: a MODELED spec names only subtypes that exist (CR 205.3), and each class of impossible value is fixed
in the shared grammar rather than left to bind and match nothing."""
import pytest

from mtg_analyzer.game import combat, continuous
from mtg_analyzer.game.targeting import TargetSpec, legal_targets
from mtg_analyzer.models.game.game_object import Zone
from mtg_analyzer.parser.oracle import SpecValidationError, parse_oracle
from mtg_analyzer.parser.oracle.spec import AbilitySpec, EffectSpec
from mtg_analyzer.parser.oracle.subtype_forms import (
    impossible_subtype_values, singular_subtype, subtype_set,
)
from tests.support.deck_batch import RICH, activate, card, filler, game
from tests.support.star_trek import advance_to


# --- the vocabulary: inflected forms resolve through it, never by suffix stripping ---------------------------------

@pytest.mark.parametrize("word,singular", [
    ("mice", "mouse"), ("allies", "ally"), ("oxen", "ox"), ("pegasus", "pegasus"), ("pegasi", "pegasus"),
    ("armies", "army"), ("detectives", "detective"), ("heroes", "hero"), ("elves", "elf"), ("wolves", "wolf"),
    ("fish", "fish"), ("Allies", "ally"),
])
def test_plural_forms_resolve_through_the_vocabulary(word, singular):
    assert singular_subtype(word) == singular


@pytest.mark.parametrize("word", ["both", "you", "it", "those", "blocking", "nontoken", "artifact", "battle", "outlaw",
                                  "gorilla", "playtest", "armie", "allie", "pegasu"])
def test_a_word_outside_the_vocabulary_is_no_subtype(word):
    assert singular_subtype(word) is None


def test_a_collective_term_expands_to_its_members():
    assert subtype_set("outlaws") == ("assassin", "mercenary", "pirate", "rogue", "warlock")
    assert subtype_set("allies") == ("ally",)
    assert subtype_set("both") is None


# --- fail-closed check ---------------------------------------------------------------------------------------------

def test_validate_rejects_an_impossible_subtype_in_a_nested_filter():
    spec = AbilitySpec("static", effects=[EffectSpec("grant_keyword", {
        "keywords": ["flying"], "affects": {"zone": "battlefield", "of": "you",
                                            "filter": {"card_type": "creature", "subtype": "Both"}}})])
    with pytest.raises(SpecValidationError, match="subtype"):
        spec.validate()


def test_validate_accepts_vocabulary_values_placeholders_and_the_changeling_marker():
    spec = AbilitySpec("static", effects=[
        EffectSpec("grant_keyword", {"keywords": ["flying"], "affects": {"filter": {"subtype": "Ally"}}}),
        EffectSpec("grant_keyword", {"keywords": ["flying"], "affects": {"filter": {"subtype": "$chosen_type"}}}),
        EffectSpec("type_change", {"add_subtypes": ["Changeling"]}),
    ])
    assert spec.validate() is spec
    # ENG-70: the card-type words of the type-word conditions sit under ``types`` now, so no kind is tolerated.
    assert impossible_subtype_values({"kind": "control_legendary_subtype", "subtype": "creature"}) == [("subtype", "creature")]
    assert impossible_subtype_values({"kind": "other", "subtype": "creature"}) == [("subtype", "creature")]


def test_the_gate_leaves_a_clause_with_an_impossible_value_unclaimed():
    from mtg_analyzer.models.cards.card import Card
    printed = Card(id="t", name="Zzz Playtest", type_line="Enchantment",
                   oracle_text="Playtest creatures you control get +1/+1.")
    assert not parse_oracle(printed).modeled  # "Playtest" is no subtype


def test_a_created_token_may_name_a_token_only_creature_type():
    spec = AbilitySpec("spell_effect", effects=[EffectSpec("create_token", {"subtypes": ["Windmill"]})])
    assert spec.subtype_violations() == []
    assert AbilitySpec("spell_effect", effects=[EffectSpec("create_token", {"subtypes": ["Land"]})]).subtype_violations()


# --- one parse check per class -------------------------------------------------------------------------------------

def _filters(name):
    from mtg_analyzer.config import DB_PATH
    from mtg_analyzer.services.card_database import CardDatabase
    result = parse_oracle(CardDatabase(DB_PATH).get_card(name))
    assert result.modeled, result.unclaimed
    return [s for s in result.specs]


@pytest.mark.parametrize("name", [
    "Silverblade Paladin", "Lightning Mauler", "Nearheath Pilgrim", "Elgaud Shieldmate", "Hanweir Lancer",
    "Nightshade Peddler", "Pathbreaker Wurm", "Spectral Gateguards", "Diregraf Escort", "Geist Trappers", "Wingcrafter",
])
def test_soulbond_both_creatures_is_the_pair_not_a_subtype(name):
    statics = [e for s in _filters(name) for e in s.effects]
    assert statics and all(e.params["affects"]["filter"] == {"paired_with_reference": True} for e in statics)


@pytest.mark.parametrize("name,subtype", [
    ("Mabel, Heir to Cragflame", "Mouse"), ("Sokka's Charge", "Ally"), ("Archon of Sun's Grace", "Pegasus"),
    ("Great Goblin, Foul-Hearted", "Army"), ("Private Eye", "Detective"), ("Zarda, the Power Princess", "Hero"),
])
def test_plural_scope_words_become_the_vocabulary_subtype(name, subtype):
    found = [e for s in _filters(name) for e in s.effects if e.type in {"anthem", "grant_keyword"}]
    assert any(e.params["affects"]["filter"].get("subtype") == subtype for e in found)


def test_outlaw_expands_to_its_member_types():
    effects = [e for s in _filters("At Knifepoint") for e in s.effects if e.type == "grant_keyword"]
    assert effects[0].params["affects"]["filter"]["subtype_any"] == ["Assassin", "Mercenary", "Pirate", "Rogue", "Warlock"]


def test_a_multi_word_subtype_scope_is_an_intersection():
    effect = _filters("Broodwarden")[0].effects[0]
    assert effect.params["affects"]["filter"]["all_of"] == [{"subtype": "Eldrazi"}, {"subtype": "Spawn"}]


def test_blocking_is_a_combat_status_not_a_subtype():
    filters = [e.params["affects"]["filter"] for s in _filters("Crescendo of War") for e in s.effects if e.type == "anthem"]
    assert {"card_type": "creature", "blocking": True} in filters


def test_you_have_shroud_is_a_player_static():
    for name in ("Ivory Mask", "True Believer", "Solitary Confinement"):
        assert any(e.type == "player_hexproof" and e.params["keywords"] == ["shroud"] for s in _filters(name) for e in s.effects)


def test_withdrawn_false_claims_stay_unmodeled():
    from mtg_analyzer.config import DB_PATH
    from mtg_analyzer.services.card_database import CardDatabase
    db = CardDatabase(DB_PATH)
    for name in ("Lord of Atlanta", "Hish of the Snake Cult"):
        assert not parse_oracle(db.get_card(name)).modeled, name


# --- one executed card per class -----------------------------------------------------------------------------------

def _pair(engine, a, b):
    a.paired_with, b.paired_with = b.instance_id, a.instance_id
    engine.recompute_continuous_effects()


def test_silverblade_paladin_gives_the_pair_double_strike():
    engine = game()
    paladin = card(engine, "Silverblade Paladin", without=("soulbond",))
    partner = filler(engine, "Partner", power=2, toughness=2)
    bystander = filler(engine, "Bystander", power=2, toughness=2)
    _pair(engine, paladin, partner)
    assert combat.has(paladin, "double strike") and combat.has(partner, "double strike")
    assert not combat.has(bystander, "double strike")
    paladin.paired_with = partner.paired_with = None
    engine.recompute_continuous_effects()
    assert not combat.has(partner, "double strike")


def test_mabel_pumps_mice_only():
    engine = game()
    card(engine, "Mabel, Heir to Cragflame", without=True)
    mouse = filler(engine, "Field Mouse", type_line="Creature — Mouse", power=1, toughness=1)
    other = filler(engine, "Bear", type_line="Creature — Bear", power=1, toughness=1)
    engine.recompute_continuous_effects()
    assert (mouse.power, mouse.toughness) == (2, 2) and (other.power, other.toughness) == (1, 1)


def test_at_knifepoint_grants_first_strike_to_every_outlaw_on_your_turn():
    engine = game()
    card(engine, "At Knifepoint", zone=Zone.BATTLEFIELD)
    rogue = filler(engine, "Thief", type_line="Creature — Human Rogue", power=1, toughness=1)
    bear = filler(engine, "Bear", type_line="Creature — Bear", power=1, toughness=1)
    engine.state.active_player_id = "p1"
    engine.recompute_continuous_effects()
    assert combat.has(rogue, "first strike") and not combat.has(bear, "first strike")


def test_broodwarden_pumps_only_creatures_with_both_subtypes():
    engine = game()
    card(engine, "Broodwarden", without=True)
    spawn = filler(engine, "Spawn", type_line="Creature — Eldrazi Spawn", power=0, toughness=1)
    plain = filler(engine, "Eldrazi", type_line="Creature — Eldrazi", power=0, toughness=1)
    engine.recompute_continuous_effects()
    assert spawn.power == 2 and plain.power == 0


def test_player_shroud_stops_its_own_controller_too():
    engine = game(players=2)
    card(engine, "Ivory Mask")
    spec = TargetSpec(kind="player")
    src = filler(engine, "Src", type_line="Sorcery", zone=Zone.HAND)
    assert "p1" not in {t["player_id"] for t in legal_targets(engine.state, "p1", spec, src)}
    assert "p1" not in {t["player_id"] for t in legal_targets(engine.state, "p2", spec, src)}
    assert "p2" in {t["player_id"] for t in legal_targets(engine.state, "p1", spec, src)}


# --- full-cache invariant ------------------------------------------------------------------------------------------

@pytest.mark.full_cache
def test_every_modeled_spec_names_only_real_subtypes(full_cache_parse):
    offenders = {}
    for printed in full_cache_parse.cards:
        result = parse_oracle(printed)
        if not result.modeled:
            continue
        bad = [violation for spec in result.specs for violation in spec.subtype_violations()]
        if bad:
            offenders[printed.name] = bad[:3]
    assert not offenders, offenders


# --- land creature tokens (card type in the token's words, not a subtype) -------------------------------------------

def _walk_effects(effect):
    """The effect and every nested ``{"type": ..., "params": ...}`` effect dict under it."""
    node = effect.to_dict() if hasattr(effect, "to_dict") else effect
    stack = [node]
    while stack:
        item = stack.pop()
        if isinstance(item, dict):
            if "type" in item and "params" in item:
                yield item
            stack.extend(item.values())
        elif isinstance(item, list):
            stack.extend(item)


@pytest.mark.parametrize("name", ["Autumn Willow, Harmony", "Awaken the Woods", "Chatterstorm and Awaken the Woods",
                                  "Jyoti, Moag Ancient", "Staff of Titania", "Verdant Kraken"])
def test_forest_dryad_land_creature_tokens_are_modeled_as_land_tokens(name):
    tokens = [d for s in _filters(name) for e in s.effects for d in _walk_effects(e) if d.get("type") == "create_token"
              and d["params"].get("is_land")]
    assert tokens and all(t["params"]["subtypes"][:2] == ["Forest", "Dryad"] or "Forest" in t["params"]["subtypes"] for t in tokens)


def test_awaken_the_woods_makes_land_creatures_that_tap_for_green():
    from mtg_analyzer.game.mana_abilities import mana_options
    engine = game()
    spell = card(engine, "Awaken the Woods", zone=Zone.HAND)
    player = engine.state.player_by_id("p1")
    player.mana_pool.add_many(RICH)
    engine.state.current_phase, engine.state.current_step = "main", "main1"
    engine.cast_spell(player, spell, x=2)
    engine.resolve_until_stable()
    tokens = [o for o in engine.state.battlefield if o.is_token and "Dryad" in o.card.type_line]
    assert len(tokens) == 2
    for token in tokens:
        assert token.is_creature and token.is_land and (token.power, token.toughness) == (1, 1)
        assert continuous.has_subtype(token, "forest") and continuous.has_subtype(token, "dryad")
        assert mana_options(token.card) == [{"G": 1}]  # RULE 305.6: the Forest subtype brings its own {T}: Add {G}


# --- protection qualities --------------------------------------------------------------------------------------------

@pytest.mark.parametrize("quality,type_line,expected", [
    ("elves", "Creature — Elf Warrior", True), ("wolves", "Creature — Wolf", True), ("zombies", "Creature — Zombie", True),
    ("cyclopes", "Creature — Cyclops", True), ("elves", "Creature — Human", False), ("dragons", "Creature — Dragon", True),
    ("elves", "Creature — Elve", False), ("outlaws", "Creature — Human Rogue", True),
])
def test_creature_type_protection_resolves_plurals_through_the_vocabulary(quality, type_line, expected):
    from mtg_analyzer.game.combat import _quality_matches_type
    from mtg_analyzer.models.cards.card import Card
    assert _quality_matches_type(quality, Card(id="x", name="X", type_line=type_line)) is expected


def test_protection_from_multicolored_is_judged_by_colour_count():
    from mtg_analyzer.game.combat import protection_qualities_cover
    engine = game()
    mono = filler(engine, "Mono", power=1, toughness=1, color_identity={"R"})
    gold = filler(engine, "Gold", power=1, toughness=1, color_identity={"R", "G"})
    engine.recompute_continuous_effects()
    assert protection_qualities_cover({"multicolored"}, gold) and not protection_qualities_cover({"multicolored"}, mono)
    assert protection_qualities_cover({"monocolored"}, mono) and not protection_qualities_cover({"monocolored"}, gold)


def test_protection_quality_vocabulary_matches_the_combat_tables():
    from mtg_analyzer.game import combat
    from mtg_analyzer.parser.oracle.subtype_forms import protection_quality_ok
    assert all(protection_quality_ok(q) for q in combat._CARD_TYPE_PROTECTIONS)
    assert all(protection_quality_ok(w) for w in combat._COLOUR_WORDS)
    for word in ("elves", "Wolves", "name:Foo", "mv:3", "$chosen_color", combat.RING_BEARER_QUALITY):
        assert protection_quality_ok(word)
    # PAR-342 M10 (Spare from Evil): "non-<creature type> creatures" is a vocabulary form, judged by `combat._quality_matches_type`;
    # a "non-" word that names no creature type stays refused.
    assert protection_quality_ok("non-spirit creatures") and protection_quality_ok("non-Human creatures")
    for word in ("non-flurb creatures", "non-legendary creatures", "legendary creatures", "god creatures", "die rolls", "snow", "spells"):
        assert not protection_quality_ok(word)


@pytest.mark.parametrize("name", ["Sigrid, God-Favored", "Tsabo Tavoc", "Harbinger of Spring", "Mistmeadow Skulk",
                                  "Reaver Titan", "Frenemy of the Guildpact"])
def test_protection_from_a_quality_nothing_enforces_is_unclaimed(name):
    from mtg_analyzer.config import DB_PATH
    from mtg_analyzer.services.card_database import CardDatabase
    assert not parse_oracle(CardDatabase(DB_PATH).get_card(name)).modeled


# --- copy "except it's a <subtype> in addition to its other creature types" (Mirror Room) -----------------------------

def test_mirror_room_copy_adds_the_reflection_subtype_and_nothing_else():
    effect = next(e for s in _filters("Mirror Room // Fractured Realm") for e in s.effects if e.type == "copy_permanent")
    assert effect.params["add_subtypes"] == ["Reflection"]


def test_unlocking_mirror_room_makes_a_reflection_copy_of_your_creature():
    from tests.support.deck_batch import answer
    engine = game()
    bear = card(engine, "Grizzly Bears")
    room = card(engine, "Mirror Room // Fractured Realm", zone=Zone.HAND)
    player = engine.state.player_by_id("p1")
    player.mana_pool.add_many(RICH)
    engine.state.current_phase, engine.state.current_step = "main", "main1"
    engine.cast_spell(player, room, face="front")
    engine.resolve_until_stable()
    answer(engine)
    engine.resolve_until_stable()
    copies = [o for o in engine.state.battlefield if o.is_token and o.name == "Grizzly Bears"]
    assert len(copies) == 1
    assert continuous.has_subtype(copies[0], "reflection") and continuous.has_subtype(copies[0], "bear")
    assert not continuous.has_subtype(bear, "reflection")
