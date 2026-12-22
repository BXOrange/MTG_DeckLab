from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _gathering_stone() -> list[AbilitySpec]:
    """As this artifact enters, choose a creature type.
    Spells you cast of the chosen type cost {1} less to cast.
    When this artifact enters and at the beginning of your upkeep, look at the top card of your library. If it's a card of
    the chosen type, you may reveal it and put it into your hand. If you don't put the card into your hand, you may put it
    into your graveyard.

    PAR-353: the choice and the discount are the parser's claimed specs (Herald's Horn's shapes). The look is the PAR-144 dig
    `inspect_top_choose` over one card: ``reveal_library_to_hand`` (a real reveal, RULE 701.20) offered only for a card of the
    chosen type (the ``chosen_type`` criteria sentinel), optional. Its ``else_effects`` run when nothing went to the hand
    (nothing matched, or the pick was declined, RULE 608.2c) and are a second look at that same top card with an optional
    `library_to_graveyard` pick, so the card is only ever put into the graveyard if it was not put into the hand."""
    look = EffectSpec("inspect_top_choose", {
        "count": 1, "action": "reveal_library_to_hand", "max_picks": 1, "optional": True,
        "decline_leaves_untouched": True, "rest_destination": "library_top",
        "criteria": {"all_types": ["chosen_type"]},
        "else_effects": [{"type": "inspect_top_choose", "params": {
            "count": 1, "action": "library_to_graveyard", "max_picks": 1, "optional": True,
            "decline_leaves_untouched": True, "rest_destination": "library_top",
        }}],
    })
    return [
        AbilitySpec(
            "enter_replacement",
            [EffectSpec("choose_creature_type_on_enter", {})],
            raw_text="as ~ enters, choose a creature type.",
        ),
        AbilitySpec(
            "static",
            [EffectSpec("cost_reduction", {"spell_filter": {"subtype_from_source": True}, "increase": False, "generic": 1})],
            raw_text="spells you cast of the chosen type cost {1} less to cast.",
        ),
        AbilitySpec(
            "triggered", [look],
            trigger={"event": EventType.ENTERS_BATTLEFIELD, "condition": {"subject": "self"}},
        ),
        AbilitySpec(
            "triggered", [look],
            trigger={"event": EventType.STEP_BEGIN, "filter": {"step": "upkeep"}, "phase_relation": "you"},
        ),
    ]


register("Gathering Stone", _gathering_stone)
