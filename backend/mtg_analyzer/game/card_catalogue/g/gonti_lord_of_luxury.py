from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: "look at the top four cards of target opponent's library".
_CARDS_LOOKED_AT = 4


def _gonti_lord_of_luxury() -> list[AbilitySpec]:
    """Deathtouch
    When Gonti enters, look at the top four cards of target opponent's library, exile one of them face down, then put the
    rest on the bottom of that library in a random order. You may cast that card for as long as it remains exiled, and mana
    of any type can be spent to cast that spell.

    PAR-353 batch 8. Deathtouch is the keyword's. The enters trigger targets an opponent (RULE 115.1) and is one
    `inspect_top_choose` over *their* library (``library_of: target_opponent``, the hook added with this card: the cards
    looked at are theirs, the choosing stays with Gonti's controller). It is a mandatory pick of exactly one card
    (``action: exile_face_down``, RULE 406.3: the exiler, not the owner, may look at it; the cards are only looked at, so
    only the picked one is ever exiled), and the other three go to the bottom of that library in a random order
    (``library_bottom_random``, RULE 401.4: a card goes to its owner's library). The pick then becomes the previous
    target (``placed_effects``), so `cast_window_exiled_pool` (``from_previous``) gives the controller a ``standing`` ("for as
    long as it remains exiled") permission to *cast* it (``only_spells``: ruling 2016-09-20, a land can't be played) with the
    ``type`` mana wildcard (RULE 609.4: any type of mana, snow excluded by ruling 1). Gonti leaving the battlefield changes
    nothing (ruling 4), and the card can be cast only once since casting moves it out of exile.
    """
    return [
        AbilitySpec(
            "triggered",
            [EffectSpec("inspect_top_choose", {
                "count": _CARDS_LOOKED_AT, "library_of": "target_opponent", "action": "exile_face_down",
                "optional": False, "rest_destination": "library_bottom_random",
                "placed_effects": [{"type": "cast_window_exiled_pool", "params": {
                    "from_previous": True, "standing": True, "only_spells": True, "mana_wildcard": "type"}}],
                "prompt": "Karte verdeckt ins Exil schicken"})],
            trigger={"event": EventType.ENTERS_BATTLEFIELD, "condition": {"subject": "self"}},
        ),
    ]


register("Gonti, Lord of Luxury", _gonti_lord_of_luxury)
