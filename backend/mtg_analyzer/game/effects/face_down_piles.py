"""Face-down piles exiled, shuffled and turned into something (PAR-330, RULE 406.3 / 701.20 / 701.40 / 701.58).

"Exile <cards> in a face-down pile, shuffle that pile, then manifest those cards" (Ghastly Conscription, Jeskai
Infiltrator, Become Anonymous) and "exile it and the top N cards of your library in a face-down pile ... shuffle that
pile and put it back on top of your library" (Triumph of Saint Katherine) are one instruction: gather a pile of cards
into exile face down, randomise its order, and put the whole pile somewhere. ``from_zone`` names where the pile's
cards come from, ``with_source`` adds the resolving object itself, ``destination`` is where the shuffled pile goes
(``battlefield`` / ``battlefield_tapped`` as face-down permanents of ``kind`` manifest or cloak, or ``library_top``).
"""
from __future__ import annotations

from typing import Any, Optional

from ...models.game.game_object import Zone
from ..targeting import TargetSpec
from .core import EffectRegistry, GameContext, GameEffect, _controller_of

#: ``FaceDownPileEffect.from_zone``: the top ``count`` cards of the controller's library, or every card of the
#: targeted player's graveyard that matches ``card_types``.
FROM_LIBRARY, FROM_GRAVEYARD = 'library', 'graveyard'
#: ``FaceDownPileEffect.destination`` words (the shared placement table's).
DEST_BATTLEFIELD, DEST_BATTLEFIELD_TAPPED, DEST_LIBRARY_TOP = 'battlefield', 'battlefield_tapped', 'library_top'
#: ``FaceDownPileEffect.kind``: the two RULE 701 keyword actions that put a card onto the battlefield face down.
KIND_MANIFEST, KIND_CLOAK = 'manifest', 'cloak'


class FaceDownPileEffect(GameEffect):
    """RULE 406.3 / 701.20: exile a pile face down, shuffle it (RULE 701.20, a uniformly random order from the
    session's seeded RNG), then put the pile onto the battlefield face down (RULE 701.40a manifest / RULE 701.58a cloak,
    one at a time in the shuffled order) or onto the top of the library (RULE 401.3, the shuffled order kept).

    ``with_source`` includes the resolving object itself when it can still be found where it was last seen (RULE
    400.7: a source that already left to another zone is a new object and is not part of the pile). A pile with no
    cards does nothing, which also ends an "if you do" tail (Triumph of Saint Katherine).
    """

    resets_exile_pool = True

    def __init__(self, from_zone: str = FROM_LIBRARY, count: int = 0, with_source: bool = False,
                 card_types: Optional[list[str]] = None, destination: str = DEST_BATTLEFIELD,
                 kind: str = KIND_MANIFEST, all_or_nothing: bool = False, target_kind: Optional[str] = None,
                 source: Optional[Any] = None) -> None:
        super().__init__(source)
        #: Become Anonymous: "exile target nontoken creature you own and the top two cards ..." -- the RULE 115 target joins the pile.
        self.target_kind = target_kind
        #: Triumph of Saint Katherine's ruling: with fewer cards than asked for, or without the source, nothing is exiled
        #: (RULE 609.3 "as much as possible" does not apply; the pile is all-or-nothing).
        self.all_or_nothing = bool(all_or_nothing)
        self.from_zone = from_zone
        self.count = int(count)
        self.with_source = bool(with_source)
        self.card_types = [str(t) for t in (card_types or [])]
        self.destination = destination
        self.kind = kind
        if from_zone == FROM_GRAVEYARD:
            self.target_spec = TargetSpec(kind='player')
        elif target_kind:
            self.target_spec = TargetSpec(kind=target_kind)

    def _gather(self, context: GameContext, controller: Any, targets: Optional[list[Any]]) -> list[Any]:
        pile: list[Any] = []
        if self.with_source and self.source is not None:
            # RULE 400.7 / 603.10a: the source is the same object only while it keeps the zone visit the ability saw.
            # A "when ~ is put into your graveyard" ability sees the battlefield visit it left, so the card in the
            # graveyard is the very next visit; anything later is a new object and is not part of the pile.
            seen = context.resolving_source_incarnation
            here = self.source.zone_incarnation
            if seen is None or (here == seen if self.source.zone == Zone.BATTLEFIELD
                                else self.source.zone == Zone.GRAVEYARD and here == seen + 1):
                pile.append(self.source)
            elif self.all_or_nothing:
                return []
        if self.target_kind:
            target = targets[0] if targets else None
            if target is not None and getattr(target, 'zone', None) == Zone.BATTLEFIELD:  # RULE 608.2b
                pile.append(target)
        if self.from_zone == FROM_LIBRARY:
            if self.all_or_nothing and len(controller.library) < self.count:
                return []
            pile.extend(list(reversed(controller.library[-self.count:])) if self.count > 0 else [])
        else:
            owner = targets[0] if targets and hasattr(targets[0], 'graveyard') else None
            if owner is not None and not owner.has_lost:  # RULE 608.2b: an illegal target does nothing
                pile.extend(o for o in owner.graveyard
                            if all(getattr(o, f'is_{t}', False) for t in self.card_types))
        return pile

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        controller = _controller_of(self.source, context)
        if controller is None:
            return
        engine = context.engine
        pile = self._gather(context, controller, targets)
        if not pile:
            return
        before = len(context.exiled_objects)
        with context.state.simultaneous():
            for obj in pile:
                context.exile(obj)
        exiled = [o for o in context.exiled_objects[before:] if o.zone == Zone.EXILE]
        for obj in exiled:
            # Set after the move: leaving a zone clears the flag (RULE 400.7), so entering exile must set it last.
            obj.face_down_in_exile = True
            obj.face_down_exile_viewers = {controller.id}
            obj.face_down_exile_viewers_explicit = True
        if not exiled:
            return
        context.state.note_pile_or_guess(context.resolving_stack_item, self.source)  # Toymaker's tally
        # RULE 701.20: shuffling the pile randomises its order (Fisher-Yates over the seeded, undo-safe RNG).
        for i in range(len(exiled) - 1, 0, -1):
            j = engine.random_int(i + 1)
            exiled[i], exiled[j] = exiled[j], exiled[i]
        for obj in exiled:
            owner = context.state.player_by_id(obj.owner_id)
            engine._remove_from_current_zone(owner, obj)
            if self.destination == DEST_LIBRARY_TOP:
                owner.add_to_zone(obj, Zone.LIBRARY)  # the last card placed is the new top (RULE 401.3, random order)
                continue
            obj.controller_id = controller.id
            engine.turn_face_down(obj, self.kind)
            engine._put_searched_card(controller, obj, self.destination)
            context.created_objects.append(obj)


EffectRegistry.register('face_down_pile', lambda p: FaceDownPileEffect(
    from_zone=p.get('from_zone', FROM_LIBRARY), count=p.get('count', 0), with_source=p.get('with_source', False),
    card_types=p.get('card_types'), destination=p.get('destination', DEST_BATTLEFIELD), kind=p.get('kind', KIND_MANIFEST),
    all_or_nothing=p.get('all_or_nothing', False), target_kind=p.get('target_kind')))
