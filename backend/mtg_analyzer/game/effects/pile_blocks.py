"""Camouflage (PAR-330, RULE 509.1a / 700.3): "This turn, instead of declaring blockers, each defending player chooses any
number of creatures they control and divides them into piles ..." -- the turn switches the declare-blockers step from
a declaration to block piles (`GameEngine.declare_block_piles`), which replace it for every defending player.
"""
from .core import EffectRegistry, GameEffect


class BlockByPilesThisTurnEffect(GameEffect):
    def apply(self, context, targets=None):
        context.state.pile_blocks_this_turn = True
        context.state.note_pile_or_guess(context.resolving_stack_item, self.source)  # Toymaker's tally: groups creatures into piles


EffectRegistry.register('block_by_piles_this_turn', lambda p: BlockByPilesThisTurnEffect())
