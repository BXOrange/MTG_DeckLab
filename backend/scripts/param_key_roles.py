"""Role / modifier class of every param key (ENG-71 M4, section 9 rule 2), hand-maintained.

Every key of `frames.KEYS` has exactly one class: an `isa.ROLES` role (agent, patient, source_zone, dest_zone, amount,
duration) or a modifier class (filter, condition, selector, rider, presentation).  `scripts/build_param_frames.py`
fails the build on a key that is missing here (there is no default), so a new key is classified by a human.  The class
is the key's role in the instruction it appears under; a key that plays two roles under different types is filed
under the one the majority of its emitters use.  `rider` is reserved for genuine riders: a flag or payload that changes
how the instruction applies (a nested body, a granted characteristic, a cost, an optionality or ordering switch).
"""

from __future__ import annotations

ROLE_KEYS: dict[str, frozenset[str]] = {
    "agent": frozenset("""
        acting activator all_players any_number_of_players any_player attack_iteration_player
        attacks_event_player beneficiary caster chooser controller controller_from_trigger_event controller_id
        controller_target_active controller_target_kind counts_by_player creators damaged_player defender_scope
        defending_player defending_player_of_source digger divider each_opponent each_player from_player_id
        group_and_players group_controller group_player library_of mass_of_target_player measure_per_player
        exiler holder new_controller of_controller opponent opponent_id original_placer other_opponents owner_of_source owners payer
        per_opponent per_player player player_from_target player_from_trigger_event player_id player_ids
        player_index player_relation player_role player_scope players previous_group_scope protected_scope
        protects_controller recipient_creatures_scope recipient_is_activator recipient_relation recipient_scope
        remove_counters_scope return_scope revealer scope searched_by_controller separator step_player
        target_any_player target_chooser target_chooser_controls target_chooser_slots to_player_id voter_ids
        whose
    """.split()),
    "patient": frozenset("""
        acceptor_is_target affects named_token attach_host attach_kind attach_target_kind attach_to_creature_you_control
        attach_to_previous attach_to_trigger_subject attached attached_host attached_subject chosen_ids
        chosen_incarnations controller_from_target copy_ids copy_target_kind created_subject creature_kind dealer_event_key
        dealer_group dealer_kind dealer_subject declined_ids defender_kind dest_is_self dest_target_kind
        effect_targets exact_visit exile_else_target exiled_this_way fighter_kind first_target_kind from_group
        from_previous from_self from_target_kind grantor_subject graveyard_incarnations group group_other
        group_relation group_word hand_ids host_target ids instance_ids kept_ids mover mover_kind object_ids
        other other_instance_id other_kind other_than pending_ids per_target permanent_target_kind
        discarded_pool previous_group previous_pool previous_subject from_cost_exiled protected protected_target_kind recipient recipient_from_trigger recipient_group recipient_player_id
        recipient_subject recipient_target_kind recipient_union recipient_visits redirect_to redirect_to_source
        reference referent referent_ids sacrifice_what self_source self_subject self_target single_target source
        source_affects source_group source_id source_incarnation source_instance_id source_is_self
        source_target_kind source_visit subject target target_controller_chooses target_count_max
        target_creature_kind target_from_trigger_event target_group_index target_instance_id target_kind
        target_operand target_optional target_searches targets_source to to_kind to_self to_source to_subject
        tokens trigger_related trigger_subject trigger_subject_key visits what what_kind
    """.split()),
    "source_zone": frozenset("""
        any_graveyard from_command_zone from_exile from_graveyard from_hand from_stack
        from_latest_exiled from_linked_exile from_zone graveyard include_graveyard not_from_hand off_battlefield
        outside_battlefield_self outside_game own_graveyard pool_zone pool_zones previous_zone
    """.split()),
    "dest_zone": frozenset("""
        chosen_destination destination destinations else_destination exile_if_would_be_put_into_graveyard
        exile_instead exile_instead_of_leaving grant_zone hit_destination miss_destination position
        rest_destination rest_to_bottom return_to_battlefield
    """.split()),
    "amount": frozenset("""
        activations piles amount amount_from_context amount_from_defending_player_hand_size
        amount_from_noncreature_spells_cast_this_turn amount_from_source_counters amount_from_spells_cast_this_turn amount_from_subject
        amount_from_target_mana_value amount_from_trigger_event amount_if_bargained amount_if_cast_from_exile
        amount_if_full_party amount_if_kicked amount_if_mana_color_spent amount_if_raid amount_if_source_subtype
        amount_if_target_color amount_if_teamwork amount_multiplier amount_multiplier_if_kicked
        amount_per_attacker_counter amount_per_counter amount_per_recipient announced_amount announced_total
        any_amount any_amount_from_context any_amount_from_trigger_event any_amount_multiplier any_number
        at_least base budget cap_to cast_limit chosen_count collect_evidence color_count count count_amount
        count_from_context count_from_subject count_from_trigger_event count_from_trigger_event_counter
        count_if_kicked count_mana_value_minus count_max count_per_artifact_mana count_per_treasure_mana count_plus         damage_per_card damage_per_hand_card dealer_count dealer_count_max delayed_removal_count depth
        discard_count double_at draw draw_if_neither_controlled draw_per_discard draw_per_removed draw_that_many
        dynamic_amount exact_count exile_from_graveyard exile_graveyard_cards extra_counters_from_x fixed_amount
        floor fraction_of_starting generic generic_per_card group_amount half hand_fraction ignore_highest
        ignore_lowest keep keep_bottom keep_count level life life_cost life_from_target_creature lose_life
        lose_life_equal_mv mana_value_minus max max_amount max_casts max_count max_mana_value_amount
        max_per_turn max_picks max_picks_if_teamwork max_total max_total_pt maximum mill mill_random_max min
        min_amount min_count min_generic min_total min_turn_offset minimum minus modifier_amount multiplier n
        number opponent_count own_count owner_play_permission_tax pay_energy pay_life_equal_mv pay_life_x per
        per_recipient_stat per_target_value per_turn_limit pips plus pool_fraction power power_count
        power_if_bargained power_if_kicked pre_exile pt_amount pt_from_trigger_event quantity recipient_count
        recipient_count_max reduce_generic sacrifice_count sacrifice_fraction select_count self_multiplier
        self_multiplier_stat set_loyalty set_power set_toughness sides spell_discount suspend_instead
        suspend_time_counters target_count then_draw then_that_many tie_index time_counters_from_mana_value
        times times_from_trigger_event token_dies_gain_life top_depth total_mana_value total_mana_value_budget
        total_mana_value_max total_power_max toughness toughness_count toughness_if_bargained
        toughness_if_kicked up_to what_count x_cap_from_trigger_event x_from_trigger_event x_multiplier
    """.split()),
    "duration": frozenset("""
        until_turned_face_down
        after_current_phase after_second_main duration during_next_turn keep_until return_step until_end_of_turn
        until_lose until_nonland until_opponent_monarch until_source_leaves until_your_next_turn
    """.split()),
    "filter": frozenset("""
        target_color excluded_new_words colorless_only
        attach_host_kind active_player_only and_dealt_by any_color any_color_choices any_controller any_land_type artifact_creature
        attached_only attacker_filter attacking blocking by_sources_only card_criteria card_filter card_type card_types
        card_types_any cast_only chosen_type_creature_only color color_any color_from_source colors_from_source
        color_from_source_chosen_color color_from_source_noted_color colored colors combat_only controlled_only
        controller_only controllers_turn_only counter counter_for_phased counter_kind counter_on_regeneration
        any_mana_type creature_abilities_only creature_filter creature_only criteria criteria_each cycling_type
        defender_planeswalker distinct distinct_card_types distinct_controllers distinct_from_others
        distinct_keys distinct_mana_values distinct_names enters_with_counter entry_counters_by_type escape_only
        even_mana_value event_type exact_group exact_mana_value exclude_card_types
        exclude_chosen exclude_created exclude_creature exclude_existing_dest exclude_land exclude_legendary
        exclude_loyalty exclude_previous expose_source_types exclude_sacrificed exclude_subtype
        excludes_source excluding_trigger_subject excluding_trigger_subject_key exempt_own_attachment
        fighter_exclude_source fighter_filter filter from_any_tokens from_artifact_tokens from_color
        from_creature_filter from_creature_tokens from_spell_filter from_token graveyard_filtered hand_criteria
        hand_only has_counter_kind include_card_type include_required_source include_source instant_sorcery_only
        is_artifact is_enchantment is_land is_spell keep_types keyword keyword_options keywords played_only kind_options
        kinds land_criteria lands_only legendary legendary_only level_counter loyalty_only main_phase_only
        mana_abilities_only mana_value mana_value_below mana_value_from mana_value_from_subject
        mana_value_from_trigger mana_value_from_trigger_event max_mana_value max_mana_value_counter
        max_mana_value_from max_mana_value_from_mana_spent max_mana_value_from_trigger max_power
        max_power_or_toughness max_toughness min_card_types min_mana_value min_mana_value_for_counter min_power
        mana_cost_has_x min_toughness minimum_card_types name_first_letter named_card next_only non_color nonartifact nonbasic
        noncombat_only noncreature noncreature_effects noncreature_only nonland nonland_only nontoken
        nontoken_only not_legendary object_filter off_battlefield_filter of_chosen_type only_artifact only_creature only_first
        only_lands only_missing only_reduce only_spells only_to_you only_token only_types only_your_turn
        opponent_effects_only opponents_only own_effects_only other_equipment other_exact_mana_value other_filter other_only
        other_spells own own_only owned_cards pair_relation payment_filter per_permanent_type
        per_recipient_controller_counter permanent permanent_filter permanent_only players_only
        power_less_than_source protection_from_chosen_color protection_from_chosen_type
        protection_from_previous_target_colors protection_from_trigger_spell_colors recipient_filter reference_filter related_filter related_to_source
        remove_counter_kind_for_x requires_counter resolve_if_color restrict_to_source sacrifice_type
        saddlers_only same_graveyard same_turn_only second_creature_filter select_filter self_only
        share_land_type shared_creature_type shares shares_type shares_type_with shares_type_with_trigger snow
        basic_lands_only sorcery_speed_only source_filter source_only spell_cast_from spell_not_owned spell_criteria
        spell_filter spell_or_ability spell_or_permanent spell_shares_creature_type_with_source
        spell_shares_type_with_imprinted spell_type_from_source_mode spell_types subject_type subtype
        subtype_any subtype_from_source subtypes tapped_attacking tapped_if_types this_turn_only
        to_opponent_only type type_filter type_from_source_mode types victim_filter with_opponent with_source
        without_card_types without_subtype x_color your_effects_only your_sources_only zone zones
    """.split()),
    "condition": frozenset("""
        active_if any_turn add_keywords_if_target_lacks arrived_not_from_battlefield_this_turn artifact_mana_spent
        attacked_player_has_lowest_life attacker_you_control blocked_by_self blocking_self check_control cmp
        condition controls_none_matching damaged_this_way destination_if double_if_bargained draw_if_missed
        draw_if_none during_resolution during_your_turn except_caster_own_turn except_first_in_draw_step
        except_mana_abilities except_same_controller_as first_each_turn first_matching_each_turn
        first_targeting_own_creature group_condition if_empty_library if_targets if_you_do_from life_at_most
        life_difference_at_most mana_value_less_than_trigger max_level min_level once once_each_turn
        once_per_game once_per_turn once_per_turn_ability phase_relation reduce_if_targets require_bargained
        require_exiled_trigger_subject require_source_incarnation require_untapped required requires_attached
        requires_source_permanent requires_untapped return_if_successful sacrifice_self_if_no_exchange
        second_not_greater shuffle_condition shuffle_if_none source_exiled_as_cost strictly_less_than_trigger
        subject_min_life_lost then_if_commander then_specs_if_none then_trigger_condition threshold
        treasures_below trigger_active_if unblocked unless unless_discard unless_flag unless_pays
        unless_pays_generic unless_previous_turn_activity unpreventable_if untap_if_lands_at_least
        untap_if_yours watched_source_is_self while_hand_empty while_source while_target_filter
        win_if_count_at_least_library
    """.split()),
    "selector": frozenset("""
        word_classes
        amount_count_selector amount_from_count_selector amount_from_count_selector_axis
        amount_from_count_selector_negative amount_plus_count_selector amount_selector color_selector
        count_from_count_selector count_selector count_selector_multiplier grant_selector greatest
        greatest_power kind least match max_mana_value_selector min_count_selector player_selector
        pool_player_selector power_gt_selector power_lt_selector previous_selector pt_selector
        recipient_count_selector selector selector_filter selector_params target_count_selector
        times_from_count_selector unless_pays_extra_selector x_cap_selector
    """.split()),
    "presentation": frozenset("""
        categories description descriptions labels note prompt reason result_name template
    """.split()),
    "rider": frozenset("""
        any_order attaches_item
        unlinked permanent_grants ward_suppressed host_is_subject
        as_turned_face_up bottom_if_not_cast include_lands
        fixed_new_word granted_statics
        keyword_options_removed
        colored_only others_only_as_colorless
        abilities ability ability_from_trigger_event ability_kind ability_line act_on_chosen action
        add_ability_lines add_colors add_counters add_keywords add_subtypes add_subtypes_from_source add_supertypes add_types
        additional_cost after all_cards all_counters all_or_nothing allow_colorless allow_partial_division card_type_choice
        allow_planeswalker alternatives answer arm_all as_permission at_random attach_target_optional
        avoid_last_attacked bake_previous_objects bake_source_object before bend_kind bounce_owner by_item
        can_be_regenerated to_player_only cant_be_countered cant_have capture capture_milled capture_previous card_name
        card_name_from_source carry_referent cast_cost cast_spells casts cause characteristic choose
        choose_delta choose_existing_kind choose_kind choose_name choose_new_targets choose_one
        choose_opponent_draw choose_tap_or_untap choose_zones chosen_fate contributors convoked copy_amounts
        copy_counters copy_for_other_players copy_of_revealed copy_of_sacrificed cost cost_override
        counter_choices_on_return counter_group counter_if_creature counter_source counters_on create_token
        creature_effects cumulative_upkeep_cost dealer_optional decline_leaves_untouched delayed departing_copy rest_optional
        designation destroy_auras_if_exchanged destroy_own dies_this_turn_effects dig divided divided_evenly division
        division_required donor_subtype dungeon each_kind each_player_pick each_target_if_mana_color_spent
        effects effects_as_payer else else_effects else_simultaneous else_specs enchant_quality enter_counters
        entries entry_characteristics entry_choices entry_counters entry_options entry_specs event
        event_key event_player_events excess_then_trigger excess_to_controller excess_to_controller_if_trample
        exclusive exile_counters exile_effects exile_rest exile_standing_free_cast exile_then_cast_free
        extra_counter_if_creature extra_counter_if_planeswalker extra_counters extra_qualities extra_statics
        extra_temp_keywords face_choice face_down face_down_as face_down_kind face_down_pool failure fate
        fighter_optional fights_source flash free from_activation_cost from_damage grant_effects
        grant_extra_turn_after grant_free_cast_window grant_kind grant_mana_option grant_owner_play_permission
        grant_self_anthem grant_suspend grant_suspend_cast granted granted_mana_cost grants_flash has_x_cost
        haste heal hit_effect_specs hit_grant_keywords hit_rider incarnation increase keep_creature
        keep_own_abilities keep_state keep_up_to key kind_if_flag land_plays landwalk landwalk_of_cost_referent library_choice
        life_payment linked linked_source lock_casting lock_group lock_or_unlock locked_group_tag
        locks_group_tag look look_at_opponent_hand lose_all_abilities lose_effects lose_trigger main_phase_too
        majority_specs mana mana_any_combination mana_cost mana_cost_is_mv mana_restriction mana_source_kind
        mana_wildcard mark_no_sacrifice mass may_shuffle measure miss_effect_specs mode modifier
        modifier_subtract move_all_kinds moved_pool mover_optional name name_from_source name_reference
        new_oracle_text new_type_line on_pay_effect_specs one_each opponent_split option_a option_b optional
        optional_cast optional_look options oracle_text other_fate outcome outcomes outlast_cost over
        owner_play_permission_cost owner_play_permission_tax_all paid_effects parametric_keywords params parity
        partner_name payment per_vote_specs pick pick_mode pick_slots placed_effects play_lands play_permission
        plays_lands policy pool positional_top_creature printing_override protection_from_chosen_name
        protection_from_colors_among protection_from_colors_not_in_commanders_identity protection_from_mana_values_among_artifacts
        protections quality random random_missing_kind random_order random_pick record_excess record_referent
        records reflexive_spell release remember remember_attached_controller remember_counters
        remember_trigger_stack_id remember_trigger_subject removal remove_allocated_at remove_from_combat
        remove_keywords remove_kind remove_land_types remove_supertypes remove_types removed_keywords repeat repeat_while replace
        replacement resolution_local resource rest_action rest_order restricted_name restriction
        retain_trigger_index return_effects return_source_transformed reveal reveal_hand reveal_then reversed
        rider ring_bearer round_index round_up sacrifice sacrifice_or_discard sacrifice_source search_optional
        select_optional selection_kind set set_codes set_colors set_creature_types set_land_types
        set_land_types_from_source set_name set_subtypes set_subtypes_from_source set_to_zero set_types
        shrink_subtype shuffle shuffle_after simultaneous simultaneous_creators source_cant_be_beamed_up
        source_hand_mana_cost source_mode spell_from_exile spell_from_trigger_event spell_stack_id stage
        standing start_with_next_opponent static static_specs step steps success sweep_time_counters
        take_control_on_regeneration tap_cost tap_fighters tap_lands_empty_pool_if_unpaid tap_on_return
        tap_target_if_colorless tapped then then_add_mana then_draw_discarded then_draw_hand_size then_effects then_opponent
        then_specs then_trigger then_trigger_exiled_power then_trigger_modes to_library_top_if_clash_won
        to_optional token token_add_subtypes token_name token_set_colors track_exiled_with tracked transformed
        trigger trigger_attacks trigger_contributors trigger_event trigger_event_key turn_face_up
        typed_entry_counters unable_effects unblockable uncast_hit under_your_control unpreventable untap
        untap_at_beginning untap_attacked_this_turn untap_first variable vehicle verb ward_cost what_optional
        whole_hand win_effects win_trigger winner_specs zero_mana
    """.split()),
}


def class_of(key: str) -> str | None:
    """The class of ``key``, or ``None`` when no one classified it."""
    return _CLASS_BY_KEY.get(key)


_CLASS_BY_KEY: dict[str, str] = {key: role for role, keys in ROLE_KEYS.items() for key in keys}
assert sum(map(len, ROLE_KEYS.values())) == len(_CLASS_BY_KEY), "a key is classified twice"
