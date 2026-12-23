from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: Lore counters at which Ifrit's chapters II and III flip it back ("three or more lore counters").
_LORE_FLIP_THRESHOLD = 3
#: {R} added by chapters II and III ("Add {R}{R}{R}{R}").
_BRIMSTONE_RED = ["R", "R", "R", "R"]


def _clive() -> list[AbilitySpec]:
    """When Clive enters, you may discard your hand, then draw cards equal to your devotion to red.
    {4}{R}{R}, {T}: Exile Clive, then return it to the battlefield transformed under its owner's control. Activate only
    as a sorcery.

    PAR-353 batch 6. Both abilities are the parser's own claims, reproduced: the optional discard-then-draw by devotion
    (RULE 700.5) and the sorcery-speed `blink` with ``transformed`` (RULE 701.27, 712.6).
    """
    return [
        AbilitySpec(
            "triggered",
            [EffectSpec("discard", {"whole_hand": True}), EffectSpec("bind", {
                "name": "n", "amount": {"kind": "count_selector", "selector": "devotion_to_red"},
                "effects": [{"type": "draw", "params": {"count": "$n"}}]})],
            trigger={"event": EventType.ENTERS_BATTLEFIELD, "condition": {"subject": "self"}},
            optional=True,
        ),
        AbilitySpec(
            "activated",
            [EffectSpec("blink", {"subject": "source", "transformed": True}), EffectSpec("sorcery_speed_marker", {})],
            cost={"text": "{4}{r}{r}, {t}"},
        ),
    ]


def _ifrit_warden_of_inferno() -> list[AbilitySpec]:
    """(As this Saga enters and after your draw step, add a lore counter.)
    I — Lunge — Ifrit fights up to one other target creature.
    II, III — Brimstone — Add {R}{R}{R}{R}. If Ifrit has three or more lore counters on it, exile it, then return it to the
    battlefield (front face up).

    PAR-353 batch 6. The back face of Clive (a 9/9 Saga creature, reached by his transform ability). I is a `fight` whose
    fighter is the Saga itself and whose optional target is another creature (``excludes_source``, RULE 109.5). II and III
    add four red mana, then a `blink` of the source (a card returning from exile is a new object front face up, RULE 400.7,
    712.11a) gated on the Saga's own lore counters (RULE 714.2, the counter added this turn is already counted).
    """
    return [
        AbilitySpec(
            "triggered",
            [EffectSpec("fight", {
                "fighter_kind": None, "other_kind": "creature", "optional": True, "excludes_source": True,
            })],
            trigger={"event": EventType.SAGA_CHAPTER, "chapter": [1]},
        ),
        AbilitySpec(
            "triggered",
            [
                EffectSpec("add_mana", {"colors": _BRIMSTONE_RED}),
                EffectSpec("blink", {"subject": "source"},
                           condition={"kind": "source_counters", "counter": "lore", "min": _LORE_FLIP_THRESHOLD}),
            ],
            trigger={"event": EventType.SAGA_CHAPTER, "chapter": [2, 3]},
        ),
    ]


register("Clive, Ifrit's Dominant // Ifrit, Warden of Inferno", _clive)
register("Clive, Ifrit's Dominant", _clive)
register("Ifrit, Warden of Inferno", _ifrit_warden_of_inferno)
