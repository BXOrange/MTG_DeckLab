from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: RULE 706.3: the printed results table of the d20.
_D20 = 20
_RETURN_MAX, _LIBRARY_MAX = 9, 19


def _power_of_persuasion() -> list[AbilitySpec]:
    """Choose target creature an opponent controls, then roll a d20.
    1-9 | Return it to its owner's hand.
    10-19 | Its owner puts it on their choice of the top or bottom of their library.
    20 | Gain control of it until the end of your next turn.

    RULE 601.2c: the creature is chosen (targeted) as the spell is cast; RULE 706.3: the roll happens as it resolves, and
    "it" in every row is that creature (RULE 608.2c, the previous clause's pick -- never the spell itself). The
    creature's owner, not its controller, picks the library position (RULE 401.4)."""
    return [
        AbilitySpec(
            "spell_effect",
            [
                EffectSpec("choose_targets", {"kinds": ["creature_you_dont_control"], "optional": False}),
                EffectSpec("roll_die", {"sides": _D20, "outcomes": [
                    {"min": 1, "max": _RETURN_MAX,
                     "effects": [EffectSpec("return_to_hand", {"previous_subject": True}).to_dict()]},
                    {"min": _RETURN_MAX + 1, "max": _LIBRARY_MAX,
                     "effects": [EffectSpec("owner_puts_on_top_or_bottom", {"previous_subject": True}).to_dict()]},
                    {"min": _D20, "max": _D20, "effects": [EffectSpec("trigger_subject_referent", {
                        "referent": "previous_subject",
                        "effects": [EffectSpec("gain_control_until_eot", {
                            "target_kind": "permanent", "duration": "end_of_your_next_turn",
                            "haste": False, "untap": False,
                        }).to_dict()],
                    }).to_dict()]},
                ]}),
            ],
            raw_text="choose target creature an opponent controls, then roll a d20.",
        ),
    ]


register("Power of Persuasion", _power_of_persuasion)
