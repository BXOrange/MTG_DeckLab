"""ENG-72 M3c (S0b, section 9 rules 2-3): the placement frame -- where, and in what manner, a card or permanent ends up.

``destination``, ``rest_destination``, ``hit_destination``, ``chosen_fate`` and their siblings (``miss_destination``,
``else_destination``, ``chosen_destination``, ``other_fate``, ``destinations``) were left open by ENG-70 because a value
mixes zones with verbs (``library_bottom_random``, ``battlefield_tapped``, ``cast_free_window``, ``destroy``).  Every
word the specs carry decomposes into a `Placement`:

* a **zone** (RULE 400.1; the ENG-70 `vocabulary.ZONES` vocabulary, pinned by a test because this leaf may not import
  it) the object ends up in, with an optional **position** (RULE 401.4, 401.7) and **order** inside a library, and
  **modifiers** (RULE 110.2 enters tapped, RULE 508.4 and attacking, RULE 406.3 face down, a cast permission while
  exiled, a Treasure per card);
* or a **verb** the engine performs on the object (destroy, sacrifice, tap, discard, cast, play) with the **timing** of
  a cast or play (during the resolution of the instruction, or in a window after it).

The spec form stays the word: a closed table (`PLACEMENTS`) maps each word to its decomposition, and
`PLACEMENT_KEY_WORDS` says which words each key may carry (the words its consumers read, united with what the pool and
the hand-authored catalogue emit).  A word outside the table, or outside its key's set, fails closed
(`vocabulary.KEY_CHECKS` -> `AbilitySpec.validate` and the coverage gate).

Why strings validated against a table rather than a rewritten structure (the M3b trade-off): about 60 engine readers
compare the word (``destination == "library_bottom_random"``, ``hit_destination.startswith("battlefield")``,
``rest_destination in ("graveyard", "graveyard_with_treasures")``) and the parser's own composition reads it too, so a
structural spec form would need a lowering at every effect class for the same closure and the same fail-closed guarantee.
The table is the decomposition; it is what a structural form would be generated from.

Pure data: no imports, no ``game/`` access (the parser may not have any).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

#: Where inside a library a card goes.  ``third_from_top`` is RULE 401.7's "third from the top"; ``top_or_bottom`` is a
#: per-card choice of either end; ``unchanged`` is "leave it where it is" (the card does not move).
POSITIONS: frozenset[str] = frozenset({"top", "bottom", "third_from_top", "top_or_bottom", "unchanged"})
#: In what order several cards enter a library: ``random`` (RULE 401.3, nobody orders them), ``chosen`` ("in any
#: order": the owner orders them, RULE 401.4) or ``shuffled`` (RULE 701.19: shuffled into the library, no position).
ORDERS: frozenset[str] = frozenset({"random", "chosen", "shuffled"})
#: What else happens to the object as it arrives.
MODIFIERS: frozenset[str] = frozenset({
    "tapped",            # RULE 110.2 / 614.12: enters the battlefield tapped
    "attacking",         # RULE 508.4: enters tapped and attacking
    "face_down",         # RULE 406.3: exiled face down
    "free",              # RULE 118.9: cast / played without paying its mana cost
    "permission",        # a standing permission to cast the exiled card (RULE 400.7, 601.3)
    "pool",              # the verb applies to a pool of cards (any number of them), not a single card
    "treasure_each",     # RULE 111: a Treasure token is created for each card that arrives
})
#: Verb-like fates: an action the engine performs on the object rather than a zone it is put into.
VERBS: frozenset[str] = frozenset({"destroy", "destroy_no_regen", "sacrifice", "tap", "discard", "cast", "play", "attack", "block"})
#: When a cast or play happens: ``resolution`` (RULE 608.2g, during the resolution of the instruction that offers it) or
#: ``window`` (the card stays exiled under a permission for the rest of the turn or until cast).
TIMINGS: frozenset[str] = frozenset({"resolution", "window"})


@dataclass(frozen=True)
class Placement:
    """One decomposed placement word.  Exactly one of ``zone`` (a placement), ``verb`` (a fate) or ``alternatives`` (a
    choice between two other words) is the head; ``discard`` is a verb whose arrival zone is the graveyard."""

    zone: Optional[str] = None
    position: Optional[str] = None
    order: Optional[str] = None
    modifiers: frozenset[str] = frozenset()
    verb: Optional[str] = None
    timing: Optional[str] = None
    alternatives: tuple[str, ...] = ()


def _p(zone: Optional[str] = None, *mods: str, **fields) -> Placement:
    return Placement(zone=zone, modifiers=frozenset(mods), **fields)


#: word -> decomposition.  Every word any spec emits is here; `tests/test_eng72_m3c.py` pins the table against the
#: inventory, the zone vocabulary and the engine literals.
PLACEMENTS: dict[str, Placement] = {
    # -- a zone, nothing else
    "hand": _p("hand"),
    "battlefield": _p("battlefield"),
    "graveyard": _p("graveyard"),
    "exile": _p("exile"),
    # -- the battlefield with a state on arrival
    "battlefield_tapped": _p("battlefield", "tapped"),
    "battlefield_attacking": _p("battlefield", "tapped", "attacking"),
    # -- the graveyard with a rider; "discard" is the same arrival reached by the discard action
    "graveyard_with_treasures": _p("graveyard", "treasure_each"),
    "discard": _p("graveyard", verb="discard"),
    # -- exile with a state or a permission to cast the card from there
    "exile_face_down": _p("exile", "face_down"),
    "exile_free_cast": _p("exile", "permission", "free"),
    "exile_face_down_standing_cast": _p("exile", "face_down", "permission"),
    # -- a library: position and order
    "library_top": _p("library", position="top"),
    "library_bottom": _p("library", position="bottom"),
    "library_third": _p("library", position="third_from_top"),
    "library_bottom_random": _p("library", position="bottom", order="random"),
    "library_bottom_order": _p("library", position="bottom", order="chosen"),
    "library_shuffled": _p("library", order="shuffled"),
    "library_unchanged": _p("library", position="unchanged"),
    "library_top_bottom": _p("library", position="top_or_bottom"),
    # -- the same library placements as an inspection step spells them (the pool is the library by construction)
    "top": _p("library", position="top"),
    "bottom": _p("library", position="bottom"),
    "bottom_random": _p("library", position="bottom", order="random"),
    # -- a choice of two placements ("put it onto the battlefield tapped or into your hand")
    "battlefield_tapped_or_hand": Placement(alternatives=("battlefield_tapped", "hand")),
    # RULE 608.2d: "you may put that card onto the battlefield. If you don't, put it into your hand" (Songbirds' Blessing)
    "battlefield_or_hand": Placement(alternatives=("battlefield", "hand")),
    # -- verbs the engine performs on the object
    "destroy": Placement(verb="destroy"),
    "destroy_no_regen": Placement(verb="destroy_no_regen"),
    "sacrifice": Placement(verb="sacrifice"),
    "tap": Placement(verb="tap"),
    # PAR-330: the chosen pile alone may attack / block this turn (RULE 508.1a / 509.1a)
    "only_attack": Placement(verb="attack"),
    "only_block": Placement(verb="block"),
    # PAR-330 (Raging River): each attacker is labelled with one of the two piles, which alone (and flyers) may block it
    "block_labels": Placement(verb="block"),
    "cast_free": _p(None, "free", verb="cast"),
    "cast_during_resolution": _p(None, verb="cast", timing="resolution"),
    "cast_free_window": _p(None, "free", verb="cast", timing="window"),
    "play_window": _p(None, verb="play", timing="window"),
    "play_free": _p(None, "free", verb="play", timing="resolution"),
    "cast_pool_resolution": _p(None, "free", "pool", verb="cast", timing="resolution"),
    "cast_pool_window": _p(None, "free", "pool", verb="cast", timing="window"),
}

# -- which words each key carries: what its consumers read united with what the pool and the catalogue emit ------------------------

#: ``destination`` (and ``else_destination``, ``destinations`` entries, the ``destination_if`` rules): the one card a
#: search, return, put or counter-redirect places.  The inspection-step spellings (``top``, ``bottom``, ``bottom_random``,
#: ``discard``) ride the same key inside ``inspect_cards`` steps.
_DESTINATION = frozenset({
    "hand", "battlefield", "battlefield_tapped", "battlefield_attacking", "battlefield_tapped_or_hand", "graveyard",
    "exile", "exile_face_down", "exile_free_cast", "exile_face_down_standing_cast", "library_top", "library_bottom",
    "library_third", "library_shuffled", "cast_free", "top", "bottom", "bottom_random", "discard",
})
#: ``rest_destination``: what becomes of the cards a look / dig / inspect did not take.
_REST = frozenset({
    "library_bottom_random", "library_bottom_order", "library_bottom", "library_top", "library_shuffled",
    "library_unchanged", "library_top_bottom", "graveyard", "graveyard_with_treasures", "exile", "hand", "destroy",
    "battlefield", "battlefield_tapped",
})
#: ``hit_destination``: what becomes of the card a dig / reveal-until stopped on.
_HIT = frozenset({
    "battlefield", "battlefield_tapped", "battlefield_attacking", "battlefield_or_hand", "hand", "graveyard", "exile",
    "library_bottom_random", "cast_during_resolution", "cast_free", "cast_free_window", "cast_pool_resolution", "cast_pool_window", "play_window",
})
#: ``chosen_fate`` / ``other_fate``: what happens to a pile (`effects.piles`: ``FATE_*``).
_FATE = frozenset({
    "destroy", "destroy_no_regen", "sacrifice", "exile", "battlefield", "hand", "graveyard", "tap", "play_free",
    "only_attack", "only_block", "block_labels",
})

PLACEMENT_KEY_WORDS: dict[str, frozenset[str]] = {
    "destination": _DESTINATION,
    "else_destination": _DESTINATION,
    "destinations": _DESTINATION,
    "rest_destination": _REST,
    "hit_destination": _HIT,
    "miss_destination": frozenset({"library_bottom_random", "library_bottom", "graveyard"}),
    "chosen_destination": frozenset({"graveyard", "library_shuffled", "hand", "exile", "battlefield"}),
    "chosen_fate": _FATE,
    "other_fate": _FATE,
}
PLACEMENT_KEYS: frozenset[str] = frozenset(PLACEMENT_KEY_WORDS)


def placement_of(word: str) -> Optional[Placement]:
    """The decomposition of ``word``, or ``None`` for a word outside the closed table."""
    return PLACEMENTS.get(word)


def placement_ok(key: str, value: object) -> bool:
    """``value`` is a word ``key`` may carry (a non-string is not a placement: a flag riding the key is not one)."""
    words = PLACEMENT_KEY_WORDS.get(key)
    return words is not None and isinstance(value, str) and value in words


def table_problems() -> list[str]:
    """Self-consistency of the table (a test runs it): one head per word, vocabulary members only, alternatives resolve."""
    found: list[str] = []
    for word, p in PLACEMENTS.items():
        heads = sum(bool(x) for x in (p.zone, p.verb, p.alternatives))
        # a discard is a verb whose arrival zone is the graveyard: the only word with both
        if heads != 1 and not (p.zone and p.verb == "discard"):
            found.append(f"{word}: not exactly one head")
        if p.position is not None and p.position not in POSITIONS:
            found.append(f"{word}: position {p.position!r}")
        if p.order is not None and p.order not in ORDERS:
            found.append(f"{word}: order {p.order!r}")
        if not p.modifiers <= MODIFIERS:
            found.append(f"{word}: modifiers {sorted(p.modifiers - MODIFIERS)}")
        if p.verb is not None and p.verb not in VERBS:
            found.append(f"{word}: verb {p.verb!r}")
        if p.timing is not None and (p.timing not in TIMINGS or p.verb not in ("cast", "play")):
            found.append(f"{word}: timing {p.timing!r}")
        if (p.position or p.order) and p.zone != "library":
            found.append(f"{word}: position/order outside a library")
        found.extend(f"{word}: alternative {a!r} is no word" for a in p.alternatives if a not in PLACEMENTS)
    for key, words in PLACEMENT_KEY_WORDS.items():
        found.extend(f"{key}: {w!r} is no word" for w in sorted(words - PLACEMENTS.keys()))
    return found
