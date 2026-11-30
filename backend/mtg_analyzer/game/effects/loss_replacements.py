"""RULE 614/704.7: replace losing with an ordered, resumable recovery."""
from .core import GameEffect, ReplacementEffect, _apply_effects_partitioned
from .life_sacrifice import SetLifeEffect
from .exile_control import ShuffleGraveyardIntoLibraryEffect
from ...models.game.events import EventType


class FinishLossRecoveryEffect(GameEffect):
    """Finish the payload before another simultaneous loss/priority window."""
    def apply(self, context, targets=None):
        player = context.state.player_by_id(self.source.controller_id)
        if player is not None:
            # RULE 122: remove poison only; unrelated counters are unchanged.
            context.add_player_counters(player, -player.poison, "poison")
            emblem = next((e for e in player.emblems if e.instance_id == self.source.instance_id), None)
            if emblem is not None:
                player.emblems.remove(emblem)
        context.engine._finish_loss_replacement_payload()


class RecoverInsteadOfLosingEffect(ReplacementEffect):
    """Puresteel's payload; the source is the consumed command-zone emblem."""
    def __init__(self, source=None, life_total=20):
        self.life_total = max(0, int(life_total))
        super().__init__(EventType.PLAYER_WOULD_LOSE, self._replace,
                         condition=self._matches, source=source,
                         description="Leben zurücksetzen, Friedhof mischen, Gift und dieses Emblem verlieren")

    def _matches(self, event, context):
        if self.source is None or event.get("player_id") != self.source.controller_id:
            return False
        player = context.state.player_by_id(self.source.controller_id)
        return player is not None and any(e is self.source for e in player.emblems)

    def _replace(self, event, context):
        batch = context.state.player_loss_batch
        if batch is not None:
            batch["payload_pending"] = True
            batch["recovery_source_id"] = self.source.instance_id
        # RULE 119.5: becoming 20 is real life gain/loss, with its own
        # replacements. Nested choices suspend every later instruction.
        _apply_effects_partitioned([
            SetLifeEffect(self.life_total, target_kind=None, source=self.source),
            ShuffleGraveyardIntoLibraryEffect(source=self.source),
            FinishLossRecoveryEffect(source=self.source),
        ], context, None, None, source=self.source)
        return None


class FinishLossPayloadEffect(GameEffect):
    """Close the loss event once a replacement's body has fully run (RULE 614.6)."""
    def apply(self, context, targets=None):
        context.engine._finish_loss_replacement_payload()


class LoseGameInsteadReplacement(ReplacementEffect):
    """"If you would lose the game, instead <body>" (RULE 104.3 / 614.1a).

    ``body`` is the parsed instruction list (spec dicts, built when the replacement applies). The loss event is
    always cancelled (RULE 614.5: the replacement applies once to this event and the player does not lose); the
    body runs through the ordinary resumable effect pipeline, so a nested choice or replacement suspends every
    later instruction (RULE 616.1) and the loss batch resumes only after it. Concession and another player's
    victory never reach a replacement (RULE 104.3a / 104.1, `RulesEngine._player_loses`).

    ``one_shot`` is "the next time you would lose the game this turn" (Stunning Reversal): a floating player effect
    owned by ``owner_id`` that removes itself the first time it applies and expires at end of turn (RULE 611.2).
    """

    #: `durations.is_expired` window name for "this turn" (RULE 514.2 cleanup sweep).
    TURN_DURATION = "end_of_turn"

    def __init__(self, body=None, one_shot=False, owner_id=None, source=None):
        self.body = [dict(spec) for spec in (body or [])]
        self.one_shot = bool(one_shot)
        self.owner_id = owner_id
        super().__init__(EventType.PLAYER_WOULD_LOSE, self._replace, condition=self._matches, source=source,
                         description="Statt zu verlieren: Ersatzeffekt")
        if self.one_shot:
            self.duration = self.TURN_DURATION

    def _owner(self):
        return self.owner_id if self.owner_id is not None else getattr(self.source, "controller_id", None)

    def _matches(self, event, context):
        return self._owner() is not None and event.get("player_id") == self._owner()

    def _replace(self, event, context):
        from .composition import _build
        if self.one_shot:
            # Used up: "the next time" is exactly one loss event.
            player = context.state.player_by_id(self._owner())
            if player is not None and self in player.player_effects:
                player.player_effects.remove(self)
        batch = context.state.player_loss_batch
        if batch is not None:
            batch["payload_pending"] = True
            batch["recovery_source_id"] = getattr(self.source, "instance_id", None)
        instructions = _build(self.body, self.source) + [FinishLossPayloadEffect(source=self.source)]
        _apply_effects_partitioned(instructions, context, None, None, source=self.source)
        return None


class InstallNextLossReplacementEffect(GameEffect):
    """"The next time you would lose the game this turn, instead <body>." Parks the one-shot replacement."""
    def __init__(self, body=None, source=None):
        super().__init__(source)
        self.body = body or []

    def apply(self, context, targets=None):
        player = context.state.player_by_id(self.source.controller_id)
        if player is not None:
            player.player_effects.append(LoseGameInsteadReplacement(
                self.body, one_shot=True, owner_id=player.id, source=self.source))
