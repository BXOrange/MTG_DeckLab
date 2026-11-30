"""RULE 614.1a: turn-long "if a creature would die this turn, exile it instead" installed by a resolving spell."""
from .core import GameEffect
from .replacements import _die_to_exile_replacement


class InstallDieToExileThisTurnEffect(GameEffect):
    """Parks the standing die-to-exile replacement on the controller until the cleanup step (RULE 514.2).

    The replacement itself is the one a permanent's printed static uses (`_die_to_exile_replacement`), so its scope
    (``subject``: any / opponents_control / you_control, read off the dying creature's controller against this
    effect's source) and its exile side effect are shared. Hosting it in `Player.player_effects` keeps it alive after
    the spell has left the stack, and the duration sweep removes it with the turn (RULE 611.2b).
    """

    #: `durations.is_expired` window name for "this turn" (RULE 514.2 cleanup sweep).
    TURN_DURATION = "end_of_turn"

    def __init__(self, subject="any", source=None):
        super().__init__(source)
        self.subject = subject

    def apply(self, context, targets=None):
        player = context.state.player_by_id(self.source.controller_id)
        if player is None:
            return
        replacement = _die_to_exile_replacement({"subject": self.subject, "description": "Statt zu sterben: Exil"})
        replacement.source = self.source
        replacement.duration = self.TURN_DURATION
        player.player_effects.append(replacement)


class InstallDamageReplacementThisTurnEffect(GameEffect):
    """Parks a damage replacement ("if a source would deal damage this turn, it deals double that damage instead") on the
    controller until the cleanup step (RULE 514.2, 611.2b), after the resolving spell/ability has left the stack.

    ``replacement`` names a `ReplacementRegistry` damage replacement (`double_damage`, `additional_damage`,
    `reduce_damage`) and ``params`` its scope, identical to the standing static of the same wording; "a source you
    control" reads the controller of this effect's source (RULE 109.5)."""

    TURN_DURATION = InstallDieToExileThisTurnEffect.TURN_DURATION

    def __init__(self, replacement, params, source=None):
        super().__init__(source)
        self.replacement = replacement
        self.params = dict(params or {})

    def apply(self, context, targets=None):
        from .replacements import ReplacementRegistry
        player = context.state.player_by_id(self.source.controller_id)
        if player is None:
            return
        effect = ReplacementRegistry.create(self.replacement, self.params)
        effect.source = self.source
        effect.duration = self.TURN_DURATION
        player.player_effects.append(effect)
