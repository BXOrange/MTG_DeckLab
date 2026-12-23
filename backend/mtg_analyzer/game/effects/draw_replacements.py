"""RULE 614.1a: replace a card draw with a parsed body ("if you would draw a card, instead <body>")."""
from .core import GameEffect, ReplacementEffect, _apply_effects_partitioned
from ...models.game.events import EventType


class DrawInsteadReplacement(ReplacementEffect):
    """"If you would draw a card, <body> instead." (Eruth, Tomorrow, Azami's Familiar) and the one-shot "the next time
    you would draw a card this turn, <body> instead" (the Words cycle).

    ``body`` is the parsed instruction list (spec dicts, built when the replacement applies). The draw event is always
    cancelled (RULE 614.5: the replacement applies once to this event and the card is not drawn); the body runs
    through the ordinary resumable effect pipeline, so a nested choice suspends every later instruction. The body
    never contains a draw (the parser rejects one), so a standing replacement cannot re-apply to its own payload.

    ``one_shot`` is the "next time ... this turn" form: a floating player effect owned by ``owner_id`` that removes
    itself the first time it applies and expires at end of turn (RULE 611.2b / 514.2).
    """

    #: `durations.is_expired` window name for "this turn" (RULE 514.2 cleanup sweep).
    TURN_DURATION = "end_of_turn"

    def __init__(self, body=None, one_shot=False, owner_id=None, source=None, optional=False):
        self.body = [dict(spec) for spec in (body or [])]
        #: "If you would draw a card, you may <body> instead" (Parallel Thoughts): the rules engine offers the choice
        #: through the optional-draw replacement flow (`RulesEngine._offer_optional_draw_dig`); declining draws normally.
        self.optional = bool(optional)
        self.one_shot = bool(one_shot)
        self.owner_id = owner_id
        super().__init__(EventType.DRAW, self._replace, condition=self._matches, source=source,
                         description="Statt zu ziehen: Ersatzeffekt")
        if self.one_shot:
            self.duration = self.TURN_DURATION
        if self.optional:
            self.optional_draw_dig = {'body': self.body, 'random_order': False, 'categories': 'body'}

    def _owner(self):
        return self.owner_id if self.owner_id is not None else getattr(self.source, "controller_id", None)

    def _matches(self, event, context):
        return self._owner() is not None and event.get("player_id") == self._owner()

    def _replace(self, event, context):
        from .composition import _build
        if self.one_shot:
            # Used up: "the next time" is exactly one draw event.
            player = context.state.player_by_id(self._owner())
            if player is not None and self in player.player_effects:
                player.player_effects.remove(self)
        _apply_effects_partitioned(_build(self.body, self.source), context, None, None, source=self.source)
        return None


class InstallNextDrawReplacementEffect(GameEffect):
    """"The next time you would draw a card this turn, <body> instead." Parks the one-shot replacement."""
    def __init__(self, body=None, source=None, player=None):
        super().__init__(source)
        self.body = body or []
        #: Whose draw is replaced: a player operand (`effect_operands`), default the ability's controller. Urabrask,
        #: Heretic Praetor: "at the beginning of each opponent's upkeep, the next time THEY would draw a card this turn".
        self.player = player

    def apply(self, context, targets=None):
        if self.player is not None:
            from ..effect_operands import player_for  # function-scoped: effect_operands imports this package

            player = player_for(self.player, context, self.source, targets)
        else:
            player = context.state.player_by_id(self.source.controller_id)
        if player is not None:
            player.player_effects.append(DrawInsteadReplacement(
                self.body, one_shot=True, owner_id=player.id, source=self.source))
