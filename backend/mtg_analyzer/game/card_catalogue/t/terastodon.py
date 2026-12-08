from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: "up to three target noncreature permanents": the printed target count.
_PERMANENT_TARGETS = 3


def _terastodon() -> list[AbilitySpec]:
    """When this creature enters, you may destroy up to three target noncreature permanents. For each permanent put into a graveyard this way, its controller creates a 3/3 green Elephant creature token.

    The destroy half is the parser's own reading of "destroy up to three target noncreature permanents" (`choose_targets`
    then a simultaneous `for_each` destroy). The payoff is a `for_each` over the permanents destroyed this way
    (RULE 608.2c: only the ones that actually went to a graveyard, so an indestructible or regenerated one makes none),
    each creating the token for its own controller (``iteration_item_controller``, RULE 608.2h last-known).
    """
    return [
        AbilitySpec(
            "triggered",
            [EffectSpec("seq", {"effects": [
                {"type": "choose_targets", "params": {
                    "kinds": ["permanent"], "count": _PERMANENT_TARGETS, "optional": True,
                    "creature_filter": {"without_card_type": "creature"}}},
                {"type": "for_each", "params": {"over": {"targets": True, "simultaneous": True}, "effects": [
                    {"type": "destroy", "params": {"target_kind": {"pools": [{
                        "object": "permanent", "zone": "battlefield", "honours": ["color", "mana_value", "creature_filter"],
                        "emit_controller": True, "attach_host": True}]}}}]}},
                {"type": "for_each", "params": {"over": {"this_way": "destroyed"}, "effects": [
                    {"type": "create_token", "params": {
                        "count": 1, "power": 3, "toughness": 3, "colors": ["G"], "subtypes": ["Elephant"],
                        "token_name": "Elephant", "creators": "iteration_item_controller"}}]}},
            ]})],
            trigger={"event": EventType.ENTERS_BATTLEFIELD, "condition": {"subject": "self"}},
            optional=True,
        ),
    ]


register("Terastodon", _terastodon)
