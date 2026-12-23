"""PAR-354: the compositional slot-frame fallback.

A *frame* reads one verb's sentence shape as role slots (agent, patient, source/destination zone, amount, condition,
chooser, rider) and fills each slot from a closed sub-grammar that already exists (`inspection.parse_criteria` for the
card filter, the destination tables below for zones). A frame emits only effect types and params that other rows already
emit, so it adds no vocabulary; a slot it cannot fill from its closed vocabulary, or a combination whose timing, chooser
or simultaneity is unclear, makes the whole frame return ``None`` and the sentence stays unclaimed (§9 of the grammar
design: fail closed).

The stage runs only after the plain grammar and the rewrites have declined a body (`segmenter/effect_body`,
`_parse_effect_body_unstamped`), so it can never shadow an existing claim; the claims it makes are the ones the
whole-sentence rows were too narrow for. Frames are tried in order; the first that fills every slot wins.

Frame 1 (verb family "put", PAR-354 spike): sorting the top card of the library --
    <lead: look at | reveal> the top card of your library.
    <branch: if it's a <kind> card, [you may] [reveal it and] put it <destination>.>
    [<rest: otherwise, put it <zone>. | if you don't put it <destination>, put it <zone>.>]
"""
from __future__ import annotations

import re
from typing import Callable, Optional

from ..spec import EffectSpec
from .inspection import parse_criteria

#: The slot "destination" of the branch's put, as the `inspect_top_choose` action that performs it from the library
#: (the same spellings `dig._ACTION_BY_DEST` uses for the whole-sentence rows).
_BRANCH_ACTION = {
    "onto the battlefield": "library_to_battlefield",
    "onto the battlefield tapped": "library_to_battlefield_tapped",
    "into your hand": "library_to_hand",
}
#: "you may reveal it and put it into your hand": the pick alone is revealed as it moves (RULE 701.20a), the action
#: `chosen_object_actions_mixin` spells the same way (`dig.REVEAL_PICK_TO_HAND_ACTION`).
_REVEAL_PICK_TO_HAND = "reveal_library_to_hand"
#: The slot "rest zone": where a card that was not put by the branch goes (`inspect_top_choose.rest_destination`).
#: A single card on the bottom has no ordering to choose (RULE 401.4 applies to several cards), so the random-order
#: spelling is the exact one.
_REST_ZONE = {
    "into your hand": "hand", "into your graveyard": "graveyard", "on the bottom of your library": "library_bottom_random",
}
_REST_ZONE_WORDS = r"into your hand|into your graveyard|on the bottom of your library"
#: With no rest slot a card the branch did not take stays where it was (RULE 401.5: a looked-at card is not moved).
_UNTOUCHED_REST = "library_top"

_LEAD = re.compile(r"(?P<verb>look at|reveal) the top card of your library")
_BRANCH = re.compile(
    r"if it(?:'s| is) an? (?P<kind>[a-z' -]+?) card, (?P<may>you may )?(?P<reveal>reveal it and )?"
    r"put (?:it|that card) (?P<dest>onto the battlefield(?: tapped)?|into your hand)"
)
_REST_OTHERWISE = re.compile(
    rf"otherwise, (?P<may>you may )?put (?:it|that card) (?P<zone>{_REST_ZONE_WORDS})"
)
_REST_NEGATED = re.compile(
    r"if you don't put (?:it|the card) (?P<dest>onto the battlefield(?: tapped)?|into your hand), "
    rf"(?P<may>you may )?put (?:it|that card) (?P<zone>{_REST_ZONE_WORDS})"
)
_SENTENCE_BREAK = re.compile(r"\.\s+")


def top_card_sort(body: str) -> Optional[list[EffectSpec]]:
    """One looked-at or revealed top card, a conditional put, and where the others go (RULE 701.20, 401.5).

    Chooser: the controller, who owns every choice in the frame ("you may"). The rest slot is read only where the node
    can say it exactly. "Otherwise" after a forced put routes only the missed card. "Otherwise" after an optional put
    would route a missed card while a declined hit stays on top, so it is read only with an optional rest, where the
    official ruling (Aid from the Cowl) says a declined hit may be moved too. An optional rest ("you may put it into
    your graveyard") is the node's own second choice, ``rest_optional`` (MEC-201, RULE 608.2d); declining it leaves the
    card on top."""
    sentences = _SENTENCE_BREAK.split(body.strip().rstrip("."))
    if not 2 <= len(sentences) <= 3:
        return None
    lead = _LEAD.fullmatch(sentences[0])
    branch = _BRANCH.fullmatch(sentences[1])
    if lead is None or branch is None:
        return None
    criteria = parse_criteria(f"{branch['kind']} card")
    if not criteria:
        return None  # an unreadable (or empty) kind would turn "if it's a creature" into "always"
    looked = lead["verb"] == "look at"
    optional = bool(branch["may"])
    if branch["reveal"] and not (looked and optional and branch["dest"] == "into your hand"):
        return None  # "reveal it and put it" is a reveal only for the hand; elsewhere the lead's own reveal is the rule
    action = _REVEAL_PICK_TO_HAND if branch["reveal"] else _BRANCH_ACTION[branch["dest"]]
    params: dict = {
        "count": 1, "action": action, "max_picks": 1, "optional": optional, "criteria": criteria,
        "reveal": not looked,  # RULE 701.20a: only a clause that opens with "reveal" reveals the card it inspects
    }
    if len(sentences) == 2:
        params.update(rest_destination=_UNTOUCHED_REST, decline_leaves_untouched=True)
        return [EffectSpec("inspect_top_choose", params)]
    negated = _REST_NEGATED.fullmatch(sentences[2])
    otherwise = _REST_OTHERWISE.fullmatch(sentences[2])
    if negated is not None:
        if negated["dest"] != branch["dest"] and not (
            branch["dest"].startswith(negated["dest"]) and branch["dest"] == f'{negated["dest"]} tapped'
        ):
            return None  # "if you don't put it into your hand" after a battlefield put names a different move
        # ("if you don't put the card onto the battlefield" after "onto the battlefield tapped" is the same put)
        rest = negated
    elif otherwise is not None and (not optional or otherwise["may"]):
        rest = otherwise
    else:
        return None
    params["rest_destination"] = _REST_ZONE[rest["zone"]]
    if rest["may"]:
        params["rest_optional"] = True
    return [EffectSpec("inspect_top_choose", params)]


#: Frames in the order they are tried (verb family by candidate count; see PAR-354 in the backlog).
FRAMES: tuple[Callable[[str], Optional[list[EffectSpec]]], ...] = (top_card_sort,)


def slot_frame_specs(body: str) -> Optional[list[EffectSpec]]:
    """The first frame that fills all its slots from ``body``, else ``None`` (the sentence stays unclaimed)."""
    for frame in FRAMES:
        specs = frame(body)
        if specs is not None:
            return specs
    return None
