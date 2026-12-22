from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _biotransference() -> list[AbilitySpec]:
    """Creatures you control are artifacts in addition to their other types. The same is true for creature spells you control and creature cards you own that aren't on the battlefield.
    Whenever you cast an artifact spell, you lose 1 life and create a 2/2 black Necron Warrior artifact creature token.

    MEC-192. RULE 613.1d layer 4, with the same ``cards_you_own`` off-battlefield half Arcane Adaptation uses (creature
    cards by default, so an artifact creature spell cast from hand already is an artifact when it is cast: RULE 601.2e,
    the trigger sees it as such). The trigger is the parser's own reading.
    """
    return [
        AbilitySpec("static", [EffectSpec("type_change", {
            "affects": {"zone": "battlefield", "of": "you", "filter": {"card_type": "creature"}},
            "add_types": ["artifact"],
            "off_battlefield": "cards_you_own",
        })]),
        AbilitySpec(
            "triggered",
            [EffectSpec("lose_life", {"amount": 1}),
             EffectSpec("create_token", {"count": 1, "power": 2, "toughness": 2, "colors": ["B"],
                                         "subtypes": ["Necron", "Warrior"], "keywords": [], "is_artifact": True,
                                         "token_name": "Necron Warrior"})],
            trigger={"event": EventType.SPELL_CAST, "condition": {"subject": "you"},
                     "spell_filter": {"card_type": "artifact"}},
            raw_text="whenever you cast an artifact spell, you lose 1 life and create a 2/2 black necron warrior artifact creature token.",
        ),
    ]


register("Biotransference", _biotransference)
