"""ENG-74 M1 (section 9 rules 2, 6): the words a (context, key) pair carries, narrower than the key's own vocabulary.

`vocabulary.PLAYER_SCOPE_SUBSETS` and `placements.PLACEMENT_KEY_WORDS` are per *key*: the union of the words every
consumer of that key reads.  Two effect types spelling the same key do not read the same words (``optional`` reads
``acting`` only as ``"chooser"``, ``trigger_subject_referent`` reads it as ``controller`` / ``event_player`` /
``active_player``; ``dig_until``'s ``rest_destination`` never reads ``library_top``), so a word the key accepts can be a
word this type's consumer silently ignores: the card claims MODELED and does nothing with the value.  This table is the
per-pair domain, consulted by `vocabulary.vocabulary_violations` after the per-key check, so an out-of-set word fails
closed at parse / validate time (the clause stays unclaimed) instead of at bind or never.

A *context* is the effect type whose params carry the key, or ``"@<param key>"`` for a dict nested under that param key
(``"@condition"``: the ``controller`` of a condition dict; ``"@steps"``: an `inspect_cards` step).  A pair absent here is
judged by the key's own set.  The generic ``per_player`` key (stamped by the binder on every effect type, one consumer),
the ``as`` operand referents (`effect_operands.REFERENT_DERIVATIONS`) and keyword words (the `vocabulary.keyword_slug_ok`
catalogue) are not per-pair.

How a row was fixed: the words the MODELED pool and the hand-authored catalogue emit under the pair (every one of them
bound, resolved and was exercised by its card's tests), each read off the consumer's own literals; a word the key accepts
that no consumer of *this* pair reads is not listed.  Adding a word here means reading the consumer first: the full-cache
invariant (`tests/test_eng74_satisfiability.py`) fails when a pool or catalogue emission falls outside its row, and
`tests/test_eng74_type_key_words.py` pins every row to its key's own set.

Pure data (no imports, no ``game/`` access: the parser may not have any).
"""

from __future__ import annotations

TYPE_KEY_WORDS: dict[tuple[str, str], frozenset[str]] = {
    ('add_counters', 'group_player'): frozenset({'player'}),
    ('amount_payment', 'scope'): frozenset({'starting_with_you', 'you'}),
    ('assimilate_from_library', 'scope'): frozenset({'each_opponent', 'target_opponent'}),
    ('attack_tax', 'defender_scope'): frozenset({'player', 'player_or_planeswalker'}),
    ('become_copy_group_until_eot', 'scope'): frozenset({'all', 'you'}),
    ('blink', 'group_player'): frozenset({'player'}),
    ('cant_attack_defender', 'defender_scope'): frozenset({'player', 'player_or_planeswalker'}),
    ('cast_limit', 'scope'): frozenset({'all', 'opponents', 'you'}),
    ('cast_prohibition', 'scope'): frozenset({'all', 'opponents', 'you'}),
    ('choose_objects', 'player_selector'): frozenset({'active_player', 'defending_player', 'target'}),
    ('choose_objects', 'pool_player_selector'): frozenset({'all', 'chooser', 'defending_player'}),
    ('choose_objects', 'rest_destination'): frozenset({'destroy'}),
    ('control_player', 'scope'): frozenset({'combat', 'turn'}),
    ('cost_reduction', 'payer'): frozenset({'any', 'opponents', 'you'}),
    ('cost_reduction', 'scope'): frozenset({'activation', 'cast_additional', 'keyword_cost'}),
    ('counter', 'destination'): frozenset({'exile', 'hand', 'library_top'}),
    ('create_delayed_trigger', 'scope'): frozenset({'any', 'controller'}),
    ('create_token', 'creators'): frozenset({'chosen_player', 'each_opponent', 'each_player', 'iteration_item_controller', 'previous_target_controller', 'source_controller', 'target', 'trigger_subject_controller', 'trigger_subject_owner'}),
    ('damage', 'group_player'): frozenset({'defending', 'event_player', 'opponent', 'player', 'player_or_planeswalker', 'previous_controller'}),
    ('delay_return_dying_subject', 'scope'): frozenset({'any', 'controller'}),
    ('destroy', 'group_player'): frozenset({'opponent', 'player'}),
    ('dig_until', 'digger'): frozenset({'each_opponent', 'event_player', 'facing', 'iteration_item_controller', 'previous_target_controller'}),
    ('dig_until', 'hit_destination'): frozenset({'battlefield', 'battlefield_attacking', 'battlefield_or_hand', 'battlefield_tapped', 'cast_during_resolution', 'cast_free_window', 'cast_pool_resolution', 'cast_pool_window', 'exile', 'graveyard', 'hand', 'play_window'}),
    ('dig_until', 'rest_destination'): frozenset({'exile', 'graveyard', 'hand', 'library_bottom_order', 'library_bottom_random', 'library_shuffled'}),
    ('discard', 'scope'): frozenset({'each_opponent', 'each_player'}),
    ('each_player_pay_or', 'scope'): frozenset({'active_player', 'controller', 'each_opponent', 'each_player', 'event_player'}),
    ('exile_controller_searches_basic_land', 'destination'): frozenset({'hand'}),
    ('exile_top_of_library', 'player_selector'): frozenset({'active_player', 'controller', 'each_opponent', 'each_player', 'target'}),
    ('floating_combat_tax', 'defender_scope'): frozenset({'player_or_planeswalker'}),
    ('gain_control_until_eot', 'group_player'): frozenset({'event_player', 'opponent', 'player'}),
    ('grant_cant_be_countered', 'scope'): frozenset({'all', 'you'}),
    ('grant_hexproof_ignored_until_eot', 'scope'): frozenset({'creature'}),
    ('grant_search_prohibited', 'scope'): frozenset({'all'}),
    # RULE 702: the keywords a granted spell keyword has an engine consumer for (`game/spell_class.SPELL_KEYWORD_GRANTS`);
    # casualty, conspire and replicate need a granted additional cost the engine cannot announce yet, so they stay open.
    ('grant_spell_keyword', 'keywords'): frozenset({
        'cascade', 'convoke', 'deathtouch', 'delve', 'demonstrate', 'improvise', 'lifelink', 'rebound', 'ripple', 'split_second',
        'storm'}),
    ('grant_triggered_ability', 'recipient_relation'): frozenset({'opponent'}),
    ('graveyard_redirect', 'scope'): frozenset({'any', 'opponent', 'opponent_uncontrolled', 'self', 'you'}),
    ('group_put_from_hand', 'scope'): frozenset({'each_player', 'opponents'}),
    ('hexproof_ignored_permission', 'scope'): frozenset({'creature', 'permanent'}),
    ('impulsive_look', 'hit_destination'): frozenset({'battlefield', 'battlefield_attacking', 'hand'}),
    ('impulsive_look', 'miss_destination'): frozenset({'graveyard', 'library_bottom', 'library_bottom_random'}),
    ('inspect_cards', 'scope'): frozenset({'each_player', 'target', 'you'}),
    ('inspect_top_choose', 'rest_destination'): frozenset({'exile', 'graveyard', 'graveyard_with_treasures', 'hand', 'library_bottom_order', 'library_bottom_random', 'library_shuffled', 'library_top', 'library_unchanged'}),
    ('intuition_search', 'chosen_destination'): frozenset({'graveyard'}),
    ('intuition_search', 'rest_destination'): frozenset({'hand'}),
    ('land_or_free_cast', 'player_selector'): frozenset({'active_player'}),
    ('land_play_prohibition', 'scope'): frozenset({'all', 'you'}),
    ('linked_exile_move', 'destination'): frozenset({'battlefield', 'graveyard', 'hand'}),
    ('look_top_select', 'rest_destination'): frozenset({'graveyard', 'library_bottom', 'library_top', 'library_top_bottom'}),
    ('lose_game', 'players'): frozenset({'attacked_by_source_this_turn', 'trigger_subject_owner'}),
    ('mill_recover_permanent', 'destination'): frozenset({'battlefield'}),
    ('mill_replacement', 'scope'): frozenset({'opponents'}),
    ('optional', 'acting'): frozenset({'chooser'}),
    ('owner_puts_on_top_or_bottom', 'chooser'): frozenset({'controller'}),
    ('pay_cost_then', 'payer'): frozenset({'attached_permanent', 'controller', 'defending_player', 'event_controller', 'event_player', 'previous_target_controller', 'previous_target_owner', 'target', 'target_controller', 'trigger_subject_controller'}),
    ('prevent_all_life_gain', 'scope'): frozenset({'enchanted', 'opponents'}),
    ('pump', 'group_player'): frozenset({'event_player', 'opponent', 'player'}),
    ('put_revealed_card', 'destination'): frozenset({'battlefield', 'battlefield_attacking', 'battlefield_tapped', 'exile', 'graveyard', 'hand'}),
    ('put_revealed_card', 'whose'): frozenset({'defending_player', 'target'}),
    ('return_all_exiled_with', 'destination'): frozenset({'hand'}),
    ('return_dying_subject_to_battlefield', 'destination'): frozenset({'battlefield', 'hand'}),
    ('return_from_graveyard', 'chooser'): frozenset({'chosen_player', 'target'}),
    ('return_from_graveyard', 'destination'): frozenset({'battlefield', 'hand', 'library_bottom', 'library_top'}),
    ('return_from_graveyard', 'else_destination'): frozenset({'hand'}),
    ('return_from_graveyard', 'players'): frozenset({'each_player', 'you'}),
    ('return_linked_exile', 'destination'): frozenset({'hand'}),
    ('return_self_from_graveyard_to_hand', 'destination'): frozenset({'library_top'}),
    ('return_self_from_graveyard_untargeted', 'destination'): frozenset({'battlefield'}),
    ('return_to_hand', 'group_player'): frozenset({'player'}),
    ('return_uncast_exiled', 'destination'): frozenset({'hand'}),
    ('reveal_hand', 'whose'): frozenset({'defending_player'}),
    ('reveal_hand_choose_discard', 'destination'): frozenset({'exile', 'library_third', 'library_top'}),
    ('reveal_split_piles', 'divider'): frozenset({'opponent', 'you'}),
    ('reveal_split_piles', 'fate'): frozenset({'exile_chosen_search_other', 'face_up_pick', 'graveyard_cast_other_rest_hand', 'hand_other_exile', 'pick_one_rest_bottom'}),
    ('reveal_top', 'whose'): frozenset({'defending_player', 'each_player', 'target', 'you'}),
    ('reveal_until', 'hit_destination'): frozenset({'battlefield', 'graveyard', 'library_bottom_random'}),
    ('reveal_until', 'rest_destination'): frozenset({'graveyard', 'library_bottom_order', 'library_bottom_random', 'library_shuffled'}),
    ('reveal_until', 'scope'): frozenset({'each_opponent'}),
    ('sacrifice', 'chooser'): frozenset({'opponent'}),
    ('same_name_search', 'player_role'): frozenset({'controller', 'owner'}),
    ('search', 'destination'): frozenset({'battlefield', 'battlefield_tapped', 'battlefield_tapped_or_hand', 'cast_free', 'exile', 'exile_face_down', 'exile_face_down_standing_cast', 'exile_free_cast', 'graveyard', 'hand', 'library_third', 'library_top'}),
    ('search', 'destinations'): frozenset({'battlefield_tapped', 'graveyard', 'hand'}),
    ('separate_piles', 'chooser'): frozenset({'opponent', 'owner', 'you'}),
    ('separate_piles', 'chosen_fate'): frozenset({'battlefield', 'block_labels', 'destroy', 'destroy_no_regen', 'exile', 'hand', 'only_attack', 'only_block', 'play_free', 'sacrifice'}),
    ('separate_piles', 'other_fate'): frozenset({'battlefield', 'graveyard', 'tap'}),
    ('separate_piles', 'owners'): frozenset({'active_player', 'defending_players', 'each_opponent', 'each_player', 'target_player', 'you'}),
    ('separate_piles', 'separator'): frozenset({'opponent', 'owner', 'you'}),
    ('shuffle_hand_and_graveyard_into_library', 'scope'): frozenset({'each_player', 'target'}),
    ('substitute_token', 'scope'): frozenset({'opponents'}),
    ('tap', 'group_player'): frozenset({'chosen', 'event_player', 'opponent', 'player'}),
    ('timed_player_prohibition', 'scope'): frozenset({'all', 'opponents'}),
    ('trigger_prohibition', 'scope'): frozenset({'opponents'}),
    ('trigger_subject_referent', 'acting'): frozenset({'active_player', 'controller', 'event_player'}),
    ('@active_if', 'scope'): frozenset({'any', 'combat', 'opponents', 'you'}),
    ('@alternatives', 'controller'): frozenset({'not_you', 'opponent', 'you'}),
    ('@alternatives', 'relation'): frozenset({'opponent', 'you'}),
    ('@amount', 'scope'): frozenset({'each_opponent', 'each_player'}),
    ('@attach_host', 'controller'): frozenset({'opponent', 'you'}),
    ('@condition', 'controller'): frozenset({'any', 'enchanted', 'not_you', 'opponent', 'you'}),
    ('@condition', 'holder'): frozenset({'subject', 'you_control'}),
    ('@condition', 'owner'): frozenset({'not_you', 'you'}),
    ('@condition', 'scope'): frozenset({'any', 'combat', 'creature', 'enchanted', 'not_you', 'opponents', 'source', 'token', 'you'}),
    ('@conditions', 'scope'): frozenset({'combat'}),
    ('@count_selector', 'players'): frozenset({'opponents'}),
    ('@destination_if', 'destination'): frozenset({'battlefield', 'battlefield_tapped'}),
    ('@group_condition', 'controller'): frozenset({'any', 'not_you', 'you'}),
    ('@group_condition', 'owner'): frozenset({'you'}),
    ('@if_targets', 'controller'): frozenset({'source_controller'}),
    ('@left', 'scope'): frozenset({'artifacts_and_creatures_you_control'}),
    ('@opponent_split', 'chooser'): frozenset({'target'}),
    ('@opponent_split', 'chosen_destination'): frozenset({'graveyard', 'hand', 'library_shuffled'}),
    ('@opponent_split', 'rest_destination'): frozenset({'battlefield', 'battlefield_tapped', 'graveyard', 'hand'}),
    ('@over', 'players'): frozenset({'defending_player', 'each_opponent', 'each_other_player', 'each_player'}),
    ('@per', 'players'): frozenset({'opponents'}),
    ('@player_condition', 'scope'): frozenset({'you'}),
    ('@player_relation', 'relation'): frozenset({'fewer', 'more'}),
    ('@reduce_if_targets', 'controller'): frozenset({'not_you', 'you'}),
    ('@selector', 'players'): frozenset({'opponents', 'players'}),
    ('@source_filter', 'controller'): frozenset({'not_you', 'opponent', 'target', 'you'}),
    ('@source_group', 'controller'): frozenset({'any', 'opponents', 'you'}),
    ('@steps', 'chooser'): frozenset({'opponent', 'you'}),
    ('@steps', 'destination'): frozenset({'battlefield', 'battlefield_tapped', 'bottom', 'bottom_random', 'discard', 'exile', 'graveyard', 'hand', 'top'}),

    # RULE 702.11b / 702.18b: a player has hexproof or shroud and nothing else (`registry._player_keywords_static` rejects any
    # other word at bind).
    ('player_hexproof', 'keywords'): frozenset({'hexproof', 'shroud'}),
    ('grant_player_hexproof_until_eot', 'keywords'): frozenset({'hexproof', 'shroud'}),
}
