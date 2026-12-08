from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _the_skullspore_nexus() -> list[AbilitySpec]:
    """This spell costs {X} less to cast, where X is the greatest power among creatures you control.
    Whenever one or more nontoken creatures you control die, create a green Fungus Dinosaur creature token with base power and toughness each equal to the total power of those creatures.
    {2}, {T}: Double target creature's power until end of turn.

    — PAR-336. The cost reduction and the doubling are the parser's own claim. The dies line is the parser's batch head
    (`EVENT_BATCH` of `DIES`, nontoken creatures you control, RULE 603.2 -- one trigger for the whole simultaneous
    batch) over a `create_token` whose base power and toughness are the batch's total power: the binder's batch capture
    records ``matching_power`` (each member's last-known power, RULE 603.10a / 608.2h) and ``pt_from_trigger_event``
    reads it for both stats.
    """
    return [
        AbilitySpec(
            "static",
            [EffectSpec("cost_reduction", {
                "affects": "self", "generic": 1,
                "per": {"zone": "battlefield", "of": "you", "filter": {"card_type": "creature"},
                        "aggregate": "max", "value": "power"},
            })],
            raw_text="this spell costs {x} less to cast, where x is the greatest power among creatures you control.",
        ),
        AbilitySpec(
            "triggered",
            [EffectSpec("create_token", {
                "count": 1, "colors": ["G"], "subtypes": ["Fungus", "Dinosaur"], "token_name": "Fungus Dinosaur",
                "pt_from_trigger_event": "matching_power",
            })],
            trigger={
                "event": "EVENT_BATCH",
                "condition": {"subject": "group", "controller": "you", "other": False,
                              "filter": {"nontoken": True, "card_type": "creature"}},
                "batch": {"of": "DIES", "min": 1},
            },
            raw_text="whenever 1 or more nontoken creatures you control die, create a green fungus dinosaur creature "
                     "token with base power and toughness each equal to the total power of those creatures.",
        ),
        AbilitySpec(
            "activated",
            [EffectSpec("pump", {
                "target_kind": {"pools": [{
                    "object": "permanent", "zone": "battlefield",
                    "honours": ["color", "mana_value", "creature_filter"], "emit_controller": True,
                    "terms": [{"types": ["creature"]}]}]},
                "self_multiplier": 2, "self_multiplier_stat": "power",
            })],
            cost={"text": "{2}, {t}"},
            raw_text="{2}, {t}: double target creature's power until end of turn.",
        ),
    ]


register("The Skullspore Nexus", _the_skullspore_nexus)
