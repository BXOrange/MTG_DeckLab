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

    def __init__(self, replacement, params, source=None, until_your_next_turn=False, recipient_from_trigger=False):
        super().__init__(source)
        self.replacement = replacement
        self.params = dict(params or {})
        #: "…until your next turn" (RULE 611.2b): the replacement lasts until this effect's controller's next turn begins
        #: (`player_effects` sweep by ``until_next_turn_of``) instead of the end of this turn.
        self.until_your_next_turn = bool(until_your_next_turn)
        #: "…damage to **that player** or a permanent that player controls": the player the firing trigger's DAMAGE
        #: event hit, read now (RULE 611.2c) into the replacement's ``recipient_player_id``.
        self.recipient_from_trigger = bool(recipient_from_trigger)

    def apply(self, context, targets=None):
        from .replacements import ReplacementRegistry
        player = context.state.player_by_id(self.source.controller_id)
        if player is None:
            return
        params = dict(self.params)
        if self.recipient_from_trigger:
            hit = (context.trigger_event or {}).get("target_id")
            if hit is None:
                return
            params["recipient_player_id"] = hit
        effect = ReplacementRegistry.create(self.replacement, params)
        effect.source = self.source
        if self.until_your_next_turn:
            effect.until_next_turn_of = player.id
        else:
            effect.duration = self.TURN_DURATION
        player.player_effects.append(effect)
