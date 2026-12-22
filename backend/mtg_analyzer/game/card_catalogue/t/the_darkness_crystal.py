from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: "two additional +1/+1 counters" the returned creature enters with (RULE 122.6a).
RETURN_ENTRY_COUNTERS = {"kind": "+1/+1", "count": 2}
#: "you gain 2 life" that rides on the die-to-exile replacement.
EXILE_LIFE_GAIN = 2


def _the_darkness_crystal() -> list[AbilitySpec]:
    """Black spells you cast cost {1} less to cast.
    If a nontoken creature an opponent controls would die, instead exile it and you gain 2 life.
    {4}{B}{B}, {T}: Put target creature card exiled with The Darkness Crystal onto the battlefield tapped under your
    control with two additional +1/+1 counters on it.

    -- PAR-353. The cost reduction is the parser's own spec. The replacement is `die_to_exile` over opponents'
    creatures, ``nontoken_only`` (a token just dies and goes to the graveyard, ruling 2025-06-06), with
    ``track_exiled_with`` (RULE 607.2a, links the card to the Crystal) and the new ``life`` rider: the life gain is
    part of the replacement (RULE 614.1a), so it happens with the exile and once per replaced creature. The activated
    ability is `linked_exile_move` in its targeted mode: the target kind ``creature_card_exiled_with_source``
    (`target_frames.RELATION_EXILED_WITH_SOURCE`) is chosen on activation (RULE 601.2c) and rechecked on resolution
    (RULE 608.2b); it enters tapped under the activator's control with the extra counters (RULE 614.12 entry).
    """
    return [
        AbilitySpec(
            'static',
            [EffectSpec('cost_reduction', {"spell_filter": {'color': 'B'}, "increase": False, "generic": 1})],
            raw_text='black spells you cast cost {1} less to cast.',
        ),
        AbilitySpec(
            "replacement",
            [EffectSpec("die_to_exile", {"subject": "opponents_control", "nontoken_only": True,
                                          "track_exiled_with": True, "life": EXILE_LIFE_GAIN})],
            raw_text="if a nontoken creature an opponent controls would die, instead exile it and you gain 2 life.",
        ),
        AbilitySpec(
            "activated",
            [EffectSpec("linked_exile_move", {
                "destination": "battlefield", "target_kind": "creature_card_exiled_with_source",
                "under_your_control": True, "tapped": True, "entry_counters": RETURN_ENTRY_COUNTERS})],
            cost={"mana": "{4}{B}{B}", "taps_self": True},
            raw_text="{4}{b}{b}, {t}: put target creature card exiled with ~ onto the battlefield tapped under your "
                     "control with 2 additional +1/+1 counters on it.",
        ),
    ]


register('The Darkness Crystal', _the_darkness_crystal)
