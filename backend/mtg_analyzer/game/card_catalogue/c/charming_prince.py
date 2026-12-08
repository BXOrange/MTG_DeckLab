from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: "Scry 2" / "You gain 3 life": the printed numbers of the first two modes.
_SCRY_COUNT = 2
_LIFE_GAINED = 3


def _charming_prince() -> list[AbilitySpec]:
    """When this creature enters, choose one —
    • Scry 2.
    • You gain 3 life.
    • Exile another target creature you own. Return it to the battlefield under your control at the beginning of the next end step.

    RULE 603.3c: the mode is chosen as the trigger is put on the stack. The third mode is the `blink` the parsed
    "flicker until the next end step" cards use over the owner-scoped ``other_creature_you_own`` frame (RULE 108.3), and
    it returns under its owner's control, which is the printed "under your control" for a card the caster owns.
    """
    return [
        AbilitySpec(
            "triggered", [],
            trigger={"event": EventType.ENTERS_BATTLEFIELD, "condition": {"subject": "self"}},
            modes={
                "choose": 1,
                "options": [
                    [EffectSpec("scry", {"count": _SCRY_COUNT})],
                    [EffectSpec("gain_life", {"amount": _LIFE_GAINED})],
                    [EffectSpec("blink", {"target_kind": "other_creature_you_own", "return_step": "end"})],
                ],
                "descriptions": [
                    "Erkunde 2.",
                    "Du erhältst 3 Leben.",
                    "Exiliere eine andere Kreatur, die du besitzt; sie kehrt zu Beginn des nächsten Endsegments zurück.",
                ],
            },
        ),
    ]


register("Charming Prince", _charming_prince)
