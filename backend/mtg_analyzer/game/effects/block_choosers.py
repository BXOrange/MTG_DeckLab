"""Odric, Master Tactician / Brutal Hordechief (MEC-182, RULE 509.1): "you choose which creatures block this combat and how
those creatures block" -- for the rest of the turn the effect's controller, not the defending player, makes every
opponent's block declaration. The declaration itself is the ordinary one (`GameEngine.declare_blockers`), so RULE 509.1a-c
restrictions and requirements apply to it unchanged; only the declarer's seat moves (`GameEngine.block_declaration_chooser`).
"""
from .core import EffectRegistry, GameEffect, _controller_of


class ChooseBlocksThisTurnEffect(GameEffect):
    def apply(self, context, targets=None):
        controller = _controller_of(self.source, context)
        if controller is None:
            return
        for player in context.state.players:
            if player.id != controller.id and not player.has_lost:
                context.state.block_choosers_this_turn[player.id] = controller.id


EffectRegistry.register('choose_blocks_this_turn', lambda p: ChooseBlocksThisTurnEffect())
