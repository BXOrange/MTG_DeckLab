from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _charisma() -> list[AbilitySpec]:
    """Enchant creature
    Whenever enchanted creature deals damage to a creature, gain control of the other creature for as long as this Aura remains on the battlefield.

    PAR-342. "Enchant creature" is the keyword catalogue's. The trigger is the attached-creature DAMAGE head with a
    creature recipient (``recipient_filter``, any damage, not only combat). "The other creature" is the damage recipient
    (event field ``target_id``, with its zone-visit check, RULE 400.7), handed to `gain_control_until_eot` as the
    referent; the window (RULE 611.2b) ends when Charisma leaves the battlefield.
    """
    return [
        AbilitySpec("keyword", [], keyword={"name": "enchant", "quality": "creature"}, raw_text="Enchant creature"),
        AbilitySpec(
            "triggered",
            [EffectSpec("trigger_subject_referent", {"referent": "trigger_subject", "event_key": "target_id", "effects": [
                {"type": "gain_control_until_eot", "params": {
                    "duration": "permanent", "haste": False, "untap": False, "while_source": "on_battlefield"}}]})],
            trigger={"event": EventType.DAMAGE, "condition": {"subject": "attached_permanent"},
                     "filter": {"is_player": False}, "recipient_filter": {"card_type": "creature"}},
        ),
    ]


register("Charisma", _charisma)
