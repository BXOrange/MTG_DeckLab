"""Patriarch's Bidding's resolution-time choices: every player names a creature type, then all of them return."""
from ...effects.core import EffectRegistry, GameEffect
from ...continuations import choice, ANSWER_STR
from ....models.cards.creature_types import CREATURE_SUBTYPES
from ....models.game.game_object import Zone


def _ask(rules, frame):
    """RULE 101.4: open the next player's pick, in APNAP order; once every living player chose, resolve the return."""
    while frame["cursor"] < len(frame["players"]):
        player = rules.state.player_by_id(frame["players"][frame["cursor"]])
        if not player.has_lost:
            options = rules._named_choice_options(player, "creature_type", [], None)
            if not options:
                # Nothing on the board names a type: any RULE 205.3m type is still a legal pick.
                options = [{"id": t.capitalize(), "label": t.capitalize()} for t in sorted(CREATURE_SUBTYPES)]
            rules.open_choice({**frame, "kind": "each_player_creature_type", "player_id": player.id,
                               "prompt": "Kreaturentyp wählen", "options": options, "free_text": True})
            return
        frame["cursor"] += 1
    _return_all(rules, frame)


def _return_all(rules, frame):
    """RULE 608.2c: each player returns all creature cards of any type chosen this way from their own graveyard."""
    from ... import continuous  # function-scoped: continuous imports the effects package at load

    chosen = {t.lower() for t in frame["chosen"]}
    with rules.state.simultaneous():
        for player in rules.state.living_players_apnap():
            for obj in list(player.graveyard):
                if obj.zone == Zone.GRAVEYARD and obj.is_creature and any(
                        continuous.has_subtype(obj, t) for t in chosen):
                    rules.return_from_graveyard(obj, "battlefield", put_by_player_id=player.id)


@choice("each_player_creature_type", answer=ANSWER_STR, rule="608.2d")
def _resume_each_player_creature_type(rules, frame, answer):
    options = {str(o["id"]).lower(): str(o["id"]) for o in frame["options"]}
    raw = "" if answer is None or answer == "decline" else str(answer).lower()
    if raw in options:
        picked = options[raw]
    elif raw in CREATURE_SUBTYPES:
        picked = raw.capitalize()
    else:
        picked = next(iter(options.values()), None)  # a mandatory pick falls back to the first offer
    chosen = list(frame["chosen"]) + ([picked] if picked else [])
    _ask(rules, {"players": frame["players"], "cursor": frame["cursor"] + 1, "chosen": chosen,
                 "source_id": frame.get("source_id")})


class EachPlayerChoosesTypeReturnAllEffect(GameEffect):
    def apply(self, context, targets=None):
        players = [p.id for p in context.state.living_players_apnap()]
        _ask(context.engine, {"players": players, "cursor": 0, "chosen": [],
                              "source_id": getattr(self.source, "instance_id", None)})


EffectRegistry.register("each_player_chooses_type_return_all", lambda p: EachPlayerChoosesTypeReturnAllEffect())
