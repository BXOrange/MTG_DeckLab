"""BUG-105 -- a keyword's cost is mana *and* whatever else it prints (RULE 601.2b, 118.8, 702.37e).

"Flashback--{1}{U}, Pay 3 life", "Buyback--Sacrifice a land", "Cycling--Pay 2 life", "Morph--Discard a card": the parser stores
the whole printed cost and the engine pays every part of it through the one additional-cost payer (casting) or the one
activation-cost payer (activated keywords), the player choosing what is discarded, sacrificed, returned or revealed. A cost
the engine cannot pay in full leaves its card UNMODELED instead of cheaper than printed. Every case runs real oracle text on a
real `GameEngine`: the option is not offered when the cost cannot be paid, is offered when it can, and paying takes it.
"""

from __future__ import annotations

import re

import pytest

from mtg_analyzer.game.combat import protections_of_text
from mtg_analyzer.game.costs import parse_activation_cost
from mtg_analyzer.models.game.game_object import Zone
from mtg_analyzer.parser.oracle.gate import parse_oracle

from test_par339_additional_cast_costs import _card, _engine, _free, _fund, _put, _resolve

BF, HAND, GY = Zone.BATTLEFIELD, Zone.HAND, Zone.GRAVEYARD


def _cast_offers(eng, player, obj):
    return [a for a in eng.legal_actions(player) if a["type"] == "cast_spell" and a["instance_id"] == obj.instance_id]


def _keyword_cost(name, keyword):
    result = parse_oracle(_card(name))
    return next((s.keyword.get("cost") for s in result.specs if s.keyword and s.keyword.get("name") == keyword), None)


def _verdict(name):
    return str(parse_oracle(_card(name)).coverage).split(".")[-1]


class TestParserStoresTheWholeCost:
    @pytest.mark.parametrize("name,keyword,cost", [
        ("Deep Analysis", "flashback", "{1}{U}, Pay 3 life"),
        ("Twinned Vision", "flashback", "{1}{U/R}{U/R}, Discard a card"),
        ("Dread Return", "flashback", "Sacrifice three creatures"),
        ("Constant Mists", "buyback", "Sacrifice a land"),
        ("Vicious Offering", "kicker", "Sacrifice a creature"),
        ("Street Wraith", "cycling", "Pay 2 life"),
        ("Sinuous Striker", "eternalize", "{3}{U}{U}, Discard a card"),
        ("Shadowgrange Archfiend", "madness", "{2}{B}, Pay 8 life"),
        ("Gathan Raiders", "morph", "Discard a card"),
        ("Ruthless Ripper", "morph", "Reveal a black card in your hand"),
        ("Captain Howler, Sea Scourge", "ward", "{2}, Pay 2 life"),
    ])
    def test_the_non_mana_part_is_kept(self, name, keyword, cost):
        assert _keyword_cost(name, keyword) == cost

    @pytest.mark.parametrize("name,keyword,cost", [
        # MEC-187: every one of these is paid whole by the engine now.
        ("Titania, Rugged Rumbler", "ward", "Discard a card or pay {2}"),
        ("Reiterating Bolt", "replicate", "Pay {E}{E}{E}"),
        ("Exterminate!", "replicate", "Tap an untapped Dalek you control"),
        ("Solar Tide", "entwine", "Sacrifice two lands"),
        ("Kindle the Inner Flame", "flashback", "{1}{R}, Behold three Elementals"),
        ("Escape Detection", "freerunning", "Return a blue creature you control to its owner's hand"),
    ])
    def test_a_cost_the_engine_pays_in_full_is_claimed_whole(self, name, keyword, cost):
        assert _verdict(name) == "MODELED"
        assert _keyword_cost(name, keyword).lower() == cost.lower()

    @pytest.mark.parametrize("name", [
        "Light Up the Night",  # flashback "Remove three loyalty counters": no payer asks it
        "Timeline Culler",  # warp "Pay 2 life": the warp payer is not the additional-cost payer
    ])
    def test_a_cost_the_engine_cannot_pay_in_full_is_not_claimed(self, name):
        assert _verdict(name) == "UNMODELED"

    def test_wind_walk_is_an_ability_word_not_landwalk(self):
        specs = parse_oracle(_card("Bane's Invoker")).specs
        assert not any(s.keyword and s.keyword.get("name") == "landwalk" for s in specs)

    def test_a_protection_list_names_every_quality(self):
        assert protections_of_text("protection from vampires, from werewolves, and from zombies") == {"vampires", "werewolves", "zombies"}
        assert protections_of_text("protection from blue, from black, and from red") == {"U", "B", "R"}
        assert protections_of_text("flying, protection from red, vigilance") == {"R"}

    def test_ward_mixed_cost_reads_mana_and_life(self):
        cost = parse_activation_cost(_keyword_cost("Captain Howler, Sea Scourge", "ward"))
        assert cost.mana.raw == "{2}" and cost.pay_life == 2


class TestFlashback:
    def test_the_life_is_paid_with_the_mana(self):
        eng, p1 = _engine()
        spell = _put(eng, "Deep Analysis", zone=GY)
        _fund(p1)
        eng.cast_spell(p1, spell)
        assert p1.life == p1.starting_life - 3

    def test_not_enough_life_is_not_offered(self):
        eng, p1 = _engine()
        spell = _put(eng, "Deep Analysis", zone=GY)
        _fund(p1)
        p1.life = 2
        assert not any(a.get("instance_id") == spell.instance_id for a in eng.legal_actions(p1))
        with pytest.raises(Exception):
            eng.cast_spell(p1, spell)

    def test_the_discard_is_the_players_pick(self):
        eng, p1 = _engine()
        spell = _put(eng, "Twinned Vision", zone=GY)
        keep, pay = _put(eng, "Grizzly Bears", zone=HAND), _put(eng, "Llanowar Elves", zone=HAND)
        _fund(p1)
        offer = _cast_offers(eng, p1, spell)[0]
        assert {o["instance_id"] for o in offer["discard_cost"]["options"]} == {keep.instance_id, pay.instance_id}
        eng.cast_spell(p1, spell, discard_choices=[pay.instance_id])
        assert pay.zone == GY and keep.zone == HAND

    def test_without_a_card_to_discard_it_is_not_offered(self):
        eng, p1 = _engine()
        spell = _put(eng, "Twinned Vision", zone=GY)
        _fund(p1)
        assert not _cast_offers(eng, p1, spell)

    def test_a_cost_of_three_creatures_needs_three(self):
        eng, p1 = _engine()
        spell = _put(eng, "Dread Return", zone=GY)
        angel = _put(eng, "Serra Angel", zone=GY)  # the creature card the spell returns
        victims = [_put(eng, "Grizzly Bears") for _ in range(2)]
        _fund(p1)
        assert not _cast_offers(eng, p1, spell)
        victims.append(_put(eng, "Llanowar Elves"))
        offer = _cast_offers(eng, p1, spell)[0]
        assert offer["sacrifice_count_cost"]["count"] == 3
        eng.cast_spell(p1, spell, targets=[angel], sacrifice_choices=[v.instance_id for v in victims])
        assert all(v.zone == GY for v in victims)

    def test_discard_x_follows_the_spells_x(self):
        eng, p1 = _engine()
        spell = _put(eng, "Conflagrate", zone=GY)
        cards = [_put(eng, "Grizzly Bears", zone=HAND) for _ in range(2)]
        _fund(p1)
        eng.cast_spell(p1, spell, x=2)
        assert all(c.zone == GY for c in cards)


class TestKickerAndBuyback:
    def test_a_kicker_of_a_sacrifice_is_offered_only_with_a_creature(self):
        eng, p1 = _engine()
        spell = _put(eng, "Vicious Offering", zone=HAND)
        _fund(p1)
        offer = _cast_offers(eng, p1, spell)[0]
        assert not offer.get("kicker_variant") or offer["kicker_variant"]["locked"]
        _put(eng, "Grizzly Bears")
        offer = _cast_offers(eng, p1, spell)[0]
        assert offer["kicker_variant"] and not offer["kicker_variant"].get("locked")

    def test_kicking_pays_it_and_records_it(self):
        eng, p1 = _engine()
        spell = _put(eng, "Vicious Offering", zone=HAND)
        victim = _put(eng, "Grizzly Bears")
        _fund(p1)
        eng.cast_spell(p1, spell, kicked=1, targets=None, sacrifice_choice=victim.instance_id)
        assert victim.zone == GY and spell.kicker_count == 1  # "if this spell was kicked" reads the record

    def test_unkicked_costs_nothing_extra(self):
        eng, p1 = _engine()
        spell = _put(eng, "Vicious Offering", zone=HAND)
        victim = _put(eng, "Grizzly Bears")
        _fund(p1)
        eng.cast_spell(p1, spell, targets=None)
        assert victim.zone == BF and not spell.kicker_count

    def test_kicker_of_life(self):
        eng, p1 = _engine()
        spell = _put(eng, "Phyrexian Scuta", zone=HAND)
        _fund(p1)
        eng.cast_spell(p1, spell, kicked=1)
        assert p1.life == p1.starting_life - 3

    def test_buyback_of_a_sacrifice_is_its_own_offer(self):
        eng, p1 = _engine()
        spell = _put(eng, "Constant Mists", zone=HAND)
        _fund(p1)
        assert not any(a.get("buyback") for a in _cast_offers(eng, p1, spell))
        land = _put(eng, "Forest")
        buyback = [a for a in _cast_offers(eng, p1, spell) if a.get("buyback")]
        assert buyback and buyback[0]["sacrifice_count_cost"]["options"][0]["instance_id"] == land.instance_id
        eng.cast_spell(p1, spell, buyback=True, sacrifice_choices=[land.instance_id])
        assert land.zone == GY and spell.buyback_paid

    def test_buyback_without_the_sacrifice_is_refused(self):
        eng, p1 = _engine()
        spell = _put(eng, "Constant Mists", zone=HAND)
        _fund(p1)
        with pytest.raises(Exception):
            eng.cast_spell(p1, spell, buyback=True)
        assert spell.zone == HAND

    def test_buyback_of_life(self):
        eng, p1 = _engine()
        spell = _put(eng, "Slaughter", zone=HAND)
        _put(eng, "Grizzly Bears")
        _fund(p1)
        eng.cast_spell(p1, spell, buyback=True, targets=None)
        assert p1.life == p1.starting_life - 4 and spell.buyback_paid

    def test_a_free_cast_still_pays_the_kicker(self):
        # RULE 118.9: only the mana cost is waived; kicker's mana and its sacrifice are still owed.
        eng, p1 = _engine()
        spell = _put(eng, "Dwarven Landslide", zone=HAND)
        land = _put(eng, "Mountain")
        _fund(p1)
        _free(eng, spell)
        before = p1.mana_pool.total()
        eng.cast_spell(p1, spell, free=True, kicked=1, sacrifice_choice=land.instance_id)
        assert land.zone == GY and spell.kicker_count == 1 and p1.mana_pool.total() == before - 3

    def test_a_free_cast_still_allows_buyback(self):
        eng, p1 = _engine()
        spell = _put(eng, "Constant Mists", zone=HAND)
        land = _put(eng, "Forest")
        _fund(p1)
        _free(eng, spell)
        eng.cast_spell(p1, spell, free=True, buyback=True, sacrifice_choices=[land.instance_id])
        assert land.zone == GY and spell.buyback_paid

    def test_the_paid_cast_survives_a_clone(self):
        eng, p1 = _engine()
        spell = _put(eng, "Vicious Offering", zone=HAND)
        victim = _put(eng, "Grizzly Bears")
        _fund(p1)
        eng.cast_spell(p1, spell, kicked=1, targets=None, sacrifice_choice=victim.instance_id)
        clone = eng.state.clone()
        copied = clone.stack[0].obj
        assert copied is not spell and copied.kicker_count == 1  # the record "if this spell was kicked" reads is cloned
        assert clone.player_by_id("p1").life == p1.life
        assert [o.name for o in clone.player_by_id("p1").graveyard] == ["Grizzly Bears"]  # the sacrifice stays paid


class TestActivatedKeywords:
    def test_cycling_for_life(self):
        eng, p1 = _engine()
        card = _put(eng, "Street Wraith", zone=HAND)
        acts = [a for a in eng.legal_actions(p1) if a["type"] == "activate_ability" and a["instance_id"] == card.instance_id]
        assert acts
        eng.activate_ability(p1, card, acts[0]["ability_index"])
        assert p1.life == p1.starting_life - 2
        p1.life = 1
        card2 = _put(eng, "Street Wraith", zone=HAND)
        assert not any(a.get("instance_id") == card2.instance_id for a in eng.legal_actions(p1) if a["type"] == "activate_ability")

    def test_eternalize_discards_a_card_of_the_players_choice(self):
        eng, p1 = _engine()
        card = _put(eng, "Sinuous Striker", zone=GY)
        fodder = _put(eng, "Grizzly Bears", zone=HAND)
        _fund(p1)
        acts = [a for a in eng.legal_actions(p1) if a["type"] == "activate_ability" and a["instance_id"] == card.instance_id]
        assert acts and acts[0]["discard_cost"]["options"][0]["instance_id"] == fodder.instance_id
        eng.activate_ability(p1, card, acts[0]["ability_index"], discard_choices=[fodder.instance_id])
        assert fodder.zone == GY

    def test_eternalize_without_a_card_to_discard_is_not_offered(self):
        eng, p1 = _engine()
        card = _put(eng, "Sinuous Striker", zone=GY)
        _fund(p1)
        assert not any(a.get("instance_id") == card.instance_id for a in eng.legal_actions(p1) if a["type"] == "activate_ability")

    def test_unearth_pays_energy(self):
        eng, p1 = _engine()
        card = _put(eng, "Salvation Colossus", zone=GY)
        _fund(p1)
        p1.counters["energy"] = 7
        assert not any(a.get("instance_id") == card.instance_id for a in eng.legal_actions(p1) if a["type"] == "activate_ability")
        p1.counters["energy"] = 9
        acts = [a for a in eng.legal_actions(p1) if a["type"] == "activate_ability" and a["instance_id"] == card.instance_id]
        assert acts
        eng.activate_ability(p1, card, acts[0]["ability_index"])
        assert p1.counters["energy"] == 1

    def test_madness_pays_the_life(self):
        eng, p1 = _engine()
        card = _put(eng, "Shadowgrange Archfiend", zone=HAND)
        _fund(p1)
        eng.rules.discard_specific(card)
        assert card.zone == Zone.EXILE
        eng.cast_spell(p1, card, alt_cost=True)
        assert p1.life == p1.starting_life - 8


class TestReconfigureAlternatives:
    def test_each_cost_is_its_own_attach_ability_and_energy_is_paid(self):
        eng, p1 = _engine()
        ripper = _put(eng, "Razorfield Ripper")
        host = _put(eng, "Grizzly Bears")
        p1.counters["energy"] = 2
        attach = lambda: [a for a in eng.legal_actions(p1) if a["type"] == "activate_ability" and a["instance_id"] == ripper.instance_id]
        assert not attach()  # neither {2} nor three energy
        p1.counters["energy"] = 3
        offers = attach()
        assert [o["cost_label"] for o in offers] == ["Pay {E}{E}{E}"]
        eng.activate_ability(p1, ripper, offers[0]["ability_index"], targets=[host])
        _resolve(eng)
        assert p1.counters.get("energy", 0) == 0 and ripper.attached_to == host.instance_id


class TestMorph:
    def _face_down(self, name, others=(), hand=()):
        eng, p1 = _engine()
        card = _put(eng, name)
        for other in others:
            _put(eng, other)
        for other in hand:
            _put(eng, other, zone=HAND)
        eng.rules.turn_face_down(card, "morph")
        _fund(p1)
        offers = [a for a in eng.legal_actions(p1) if a["type"] == "turn_face_up" and a["instance_id"] == card.instance_id]
        return eng, p1, card, offers

    @staticmethod
    def _turn_up(eng, p1, card, offer):
        eng.turn_face_up(
            p1, card, offer["option_index"], sacrifice_choice=offer.get("sacrifice_choice"),
            sacrifice_choices=offer.get("sacrifice_choices"), discard_choices=offer.get("discard_choices"),
            hand_card_choices=offer.get("hand_card_choices"),
        )

    def test_the_discard_is_chosen_and_paid(self):
        eng, p1, card, offers = self._face_down("Gathan Raiders", hand=("Forest", "Mountain"))
        assert {o["pick_label"] for o in offers} == {"Forest", "Mountain"}
        self._turn_up(eng, p1, card, offers[0])
        assert not card.face_down and len(p1.graveyard) == 1 and len(p1.hand) == 1

    def test_no_card_to_discard_means_no_offer(self):
        assert self._face_down("Gathan Raiders")[3] == []

    def test_returning_two_islands(self):
        eng, p1, card, offers = self._face_down("Fathom Seer", others=("Island", "Island", "Island"))
        assert len(offers) == 3 and all(len(o["sacrifice_choices"]) == 2 for o in offers)
        self._turn_up(eng, p1, card, offers[0])
        assert not card.face_down and sum(c.name == "Island" for c in p1.hand) == 2

    def test_one_island_is_not_enough(self):
        assert self._face_down("Fathom Seer", others=("Island",))[3] == []

    def test_five_life(self):
        eng, p1, card, offers = self._face_down("Zombie Cutthroat")
        self._turn_up(eng, p1, card, offers[0])
        assert p1.life == p1.starting_life - 5 and not card.face_down

    def test_revealing_a_card_of_the_colour_is_a_cost(self):
        eng, p1, card, offers = self._face_down("Ruthless Ripper", hand=("Grizzly Bears", "Vicious Offering"))
        assert [o["pick_label"] for o in offers] == ["Vicious Offering"]
        self._turn_up(eng, p1, card, offers[0])
        assert not card.face_down
        assert self._face_down("Ruthless Ripper", hand=("Grizzly Bears",))[3] == []

    def test_an_unpayable_pick_is_refused_before_anything_is_paid(self):
        eng, p1, card, offers = self._face_down("Gathan Raiders", hand=("Forest",))
        with pytest.raises(ValueError):
            eng.turn_face_up(p1, card, offers[0]["option_index"], discard_choices=[999999])
        assert card.face_down and len(p1.hand) == 1


# --- the pool-wide guard ---------------------------------------------------------------------------------------------

#: The printed keyword words whose dash cost the guard reads, and the parameter slug each is stored under.
GUARDED_KEYWORDS = {
    "flashback": "flashback", "kicker": "kicker", "multikicker": "kicker", "buyback": "buyback", "cycling": "cycling",
    "eternalize": "eternalize", "embalm": "embalm", "unearth": "unearth", "madness": "madness", "morph": "morph",
    "megamorph": "morph", "ward": "ward", "freerunning": "freerunning", "entwine": "entwine", "replicate": "replicate",
    "reconfigure": "reconfigure", "bestow": "bestow", "warp": "warp",
}
#: Ward's "Waterbend {N}" is read as a plain {N} ward on purpose (`test_par30_waterbend_residue`): the tap-to-help payment has
#: no ward payer, so the mana-only price is the documented simplification, not a dropped cost.
SIMPLIFIED_COST_WORDS = ("waterbend",)

_GUARD_LINE_RE = re.compile(rf"^(?P<word>{'|'.join(GUARDED_KEYWORDS)})\s*[\u2014\u2013-]\s*(?P<cost>[^.\n(]+)(?P<tail>[^\n]*)", re.I | re.M)
_LETTER_RE = re.compile(r"[a-z]", re.I)


def whole_cost_violations(cards, parse=parse_oracle):
    """``(card, line cost, stored costs)`` for every MODELED card that prints a dash cost with more than mana in it for a
    keyword above and does not store that cost whole (RULE 118.8: the keyword would charge less than it prints)."""
    found = []
    for card in cards:
        text = card.oracle_text or ""
        # A ":" later on the line makes it an activated ability that merely starts with the word (Noctis: "Warp--Strike -- {3}: ...").
        printed = [(m.group("word").lower(), m.group("cost").strip()) for m in _GUARD_LINE_RE.finditer(text)
                   if ":" not in m.group("cost") + m.group("tail")]
        printed = [(w, c) for w, c in printed if _LETTER_RE.search(re.sub(r"\{[^}]*\}", "", c))
                   and not any(word in c.lower() for word in SIMPLIFIED_COST_WORDS)]
        if not printed:
            continue
        result = parse(card)
        if not result.modeled:
            continue
        stored = {}
        for spec in result.specs:
            if spec.keyword and spec.keyword.get("cost"):
                stored.setdefault(spec.keyword["name"], []).append(str(spec.keyword["cost"]).strip().lower())
        for word, cost in printed:
            if cost.lower() not in stored.get(GUARDED_KEYWORDS[word], []):
                found.append((card.name, f"{word}: {cost}", stored.get(GUARDED_KEYWORDS[word], [])))
    return found


@pytest.mark.full_cache
def test_every_modeled_card_stores_a_keyword_cost_whole(full_cache_parse):
    """A MODELED card never carries a keyword with less cost than it prints. Fails on the pre-BUG-105 parser (Deep Analysis,
    Constant Mists, Street Wraith ... store the mana only or nothing)."""
    assert whole_cost_violations(full_cache_parse.cards) == []


def test_the_guard_flags_a_cost_stored_without_its_non_mana_part():
    card = _card("Deep Analysis")
    real = parse_oracle(card)

    class Dropped:
        modeled = True
        specs = [type("S", (), {"keyword": {"name": "flashback", "cost": "{1}{U}"}})()]

    assert whole_cost_violations([card], parse=lambda _c: Dropped) != []
    assert whole_cost_violations([card], parse=lambda _c: real) == []
