from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: The printed counter kind (RULE 122.1: a counter kind is named by its text; "stash" has no other effect).
_STASH = "stash"


def _tinybones_bauble_burglar() -> list[AbilitySpec]:
    """Whenever an opponent discards a card, exile it from their graveyard with a stash counter on it.
    During your turn, you may play cards you don't own with stash counters on them from exile, and mana of any type can be spent to cast those spells.
    {3}{B}, {T}: Each opponent discards a card. Activate only as a sorcery.

    — PAR-353 batch 5. The discard trigger exiles the very card the DISCARD_CARD event names (RULE 400.7; it must still be
    in the graveyard) and puts a stash counter on it (counters on the exiled object). The static is a standing
    `linked_exile_permission` (RULE 611.3) that names its cards by property, not by link (``unlinked``): exiled cards you do
    not own that carry a stash counter (``has_counter_kind``), playable only during your turn (``active_if`` your_turn),
    with the ``type`` mana wildcard (RULE 609.4) for the spells. The activated ability is a sorcery-speed
    ``each_opponent`` discard.
    """
    return [
        AbilitySpec(
            "triggered",
            [EffectSpec("exile", {"target_kind": "trigger_subject"}),
             EffectSpec("add_counters", {"kind": _STASH, "amount": 1, "previous_subject": True})],
            trigger={"event": EventType.DISCARD_CARD, "condition": {"subject": "group", "controller": "not_you"}},
            raw_text="whenever an opponent discards a card, exile it from their graveyard with a stash counter on it.",
        ),
        AbilitySpec("static", [EffectSpec("linked_exile_permission", {
            "unlinked": True, "mana_wildcard": "type", "active_if": {"kind": "your_turn"},
            "card_filter": {"not_owned_by_you": True, "has_counter_kind": _STASH},
        })]),
        AbilitySpec("activated", [EffectSpec("discard", {"count": 1, "scope": "each_opponent"})],
                    cost={"text": "{3}{B}, {T}", "sorcery_speed_only": True}),
    ]


register("Tinybones, Bauble Burglar", _tinybones_bauble_burglar)
