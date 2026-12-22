
from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _the_eternal_wanderer() -> list[AbilitySpec]:
    """No more than one creature can attack The Eternal Wanderer each combat.\n+1: Exile up to one target artifact or creature. Return that card to the battlefield under its owner's control at the beginning of that player's next end step.\n0: Create a 2/2 white Samurai creature token with double strike.\n−4: For each player, choose a creature that player controls. Each player sacrifices all creatures they control not chosen this way.

    PAR-353. The static and the 0 are the parser's own claims. +1: `blink` (RULE 701.15/400.7: a token ceases to exist,
    the card returns as a new object under its owner's control) with ``return_scope: owner``, the delayed trigger waiting
    for the *owner's* next end step (RULE 603.7), and it does not depend on the Wanderer staying (ruling 2023-02-04).
    -4: `choose_player_objects` ``sacrifice_rest`` over every player, one creature kept each, chosen without targeting
    (ruling 2023-02-04), all sacrifices at once.
    """
    return [
        AbilitySpec(
            'static',
            [EffectSpec('combat_restriction', {"affects": 'self', "count": 1, "kind": 'max_attackers', "defender_kind": 'planeswalker'})],
            raw_text='no more than 1 creature can attack ~ each combat.',
        ),
        AbilitySpec(
            'activated',
            [EffectSpec('create_token', {"count": 1, "power": 2, "toughness": 2, "colors": ['W'], "subtypes": ['Samurai'], "keywords": ['double_strike'], "token_name": 'Samurai'})],
            cost={"loyalty": 0},
            raw_text='0: create a 2/2 white samurai creature token with double strike.',
        ),
        AbilitySpec(
            'activated',
            [EffectSpec('blink', {
                "target_kind": "artifact_or_creature", "optional": True, "target_count": 1,
                "return_step": "end", "return_scope": "owner",
            })],
            cost={"loyalty": 1},
            raw_text="+1: exile up to 1 target artifact or creature. return that card to the battlefield under its "
                     "owner's control at the beginning of that player's next end step.",
        ),
        AbilitySpec(
            'activated',
            [EffectSpec('choose_player_objects', {
                "action": "sacrifice_rest", "player_scope": "each_player", "keep_count": 1,
                "permanent_filter": {"card_type": "creature"},
            })],
            cost={"loyalty": -4},
            raw_text='-4: for each player, choose a creature that player controls. each player sacrifices all '
                     'creatures they control not chosen this way.',
        ),
    ]


register('The Eternal Wanderer', _the_eternal_wanderer)
