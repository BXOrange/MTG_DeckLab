from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: "two additional combat phases".
_ADDITIONAL_COMBATS = 2


def _full_throttle() -> list[AbilitySpec]:
    """After this main phase, there are two additional combat phases.
    At the beginning of each combat this turn, untap all creatures that attacked this turn.

    RULE 500.8: each additional combat is an `extra_combat_phase` inserted directly after the current (main) phase.
    The second sentence is World at War's own rider (``untap_attacked_this_turn``): a respondable untap trigger that
    belongs to each added combat (RULE 603.7), over every creature that attacked this turn. The turn's original combat,
    when this resolves in the first main phase, is not given that trigger: nothing has attacked yet at its beginning, so
    the untap would find no creature, which keeps the two readings identical.
    """
    return [
        AbilitySpec("spell_effect", [
            EffectSpec("extra_combat_phase", {"after_current_phase": True, "untap_attacked_this_turn": True})
            for _ in range(_ADDITIONAL_COMBATS)
        ]),
    ]


register("Full Throttle", _full_throttle)
