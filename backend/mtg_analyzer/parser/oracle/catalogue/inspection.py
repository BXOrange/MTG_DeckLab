"""Composable bounded inspections: a lead, selections and destinations (PAR-213)."""
from __future__ import annotations

import re
from typing import Callable

from ..spec import EffectSpec
from .dig import parse_criteria as _parse_criteria
from .characteristic_phrase import parse_head

_LIBRARY = r"(?:your library|target (?P<target>player|opponent)'s library|(?P<each_library>each player's) library)"
_LEAD = re.compile(
    rf"(?:(?P<may_look>you may )(?=look))?(?P<verb>look at|reveal) the top (?:(?P<count>\d+) cards|card) of {_LIBRARY}"
    r"|target (?P<hand_target>player|opponent) reveals their hand"
    r"|target (?P<library_target>player|opponent) reveals the top (?:(?P<target_count>\d+) cards|card) of their library"
    r"|(?P<each>each player) reveals the top card of their library", re.I,
)
_DEST = {
    'into your hand': 'hand', 'into your graveyard': 'graveyard',
    'onto the battlefield': 'battlefield', 'onto the battlefield tapped': 'battlefield_tapped',
    "into that player's graveyard": 'graveyard', 'into their graveyard': 'graveyard',
    'on the bottom of your library in a random order': 'bottom_random',
    'on the bottom of your library in any order': 'bottom',
    'on top of your library in any order': 'top',
    'back on top of your library in any order': 'top',
    'on top of their library in any order': 'top',
    'on the bottom of your library': 'bottom',
    # RULE 401.4: the same piles with "of your library" implied after a "from among them" pick (Fertile Thicket, Munda).
    'on top of your library': 'top', 'on the bottom in any order': 'bottom',
    'on the bottom in a random order': 'bottom_random',
    # RULE 400.3: a card put into a library or graveyard goes to its *owner's*, whoever owns the library it was
    # looked at in ("on the bottom of that player's library" after "look at the top card of target player's library").
    "on the bottom of that player's library": 'bottom', 'on the bottom of their library': 'bottom',
    # PAR-354: the same two piles spelled with "that library" / "the library" (Ransack), and the bare "back" that
    # returns a looked-at card to where it was (Dimir Machinations, Sealed Fate): RULE 401.4, the controller orders.
    'on the bottom of that library in any order': 'bottom', 'on top of the library in any order': 'top',
    'back in any order': 'top', "back on top of that player's library in any order": 'top',
    'back on top of that library in any order': 'top',
}
_REF = r"(?:it|them|that card|those cards|the chosen cards|the revealed cards)"
_FROM = r"(?:from among (?:them|the revealed cards)|from it|of (?:them|those cards)|revealed this way)"
_PICK = re.compile(
    rf"(?P<may>you may )?(?:(?P<opponent>an opponent) |you )?"
    rf"(?P<verb>choose|chooses|reveal|put|exile) "
    rf"(?P<quant>an?|1|\d+|up to \d+|any number of|all) "
    rf"(?:(?P<criteria>(?:.+? )?cards?) )?{_FROM}"
    rf"(?: and put {_REF})?(?: (?P<dest>.+))?", re.I,
)


#: "(You may) put that card into their graveyard / on the bottom of that player's library" after a one-card look.
_LONE_PUT = re.compile(r"(?P<may>you may )?put (?:that card|it) (?P<dest>.+)", re.I)
_LONE_PUT_DESTINATIONS = frozenset({'graveyard', 'bottom', 'top'})


def parse_criteria(phrase: str) -> dict | None:
    """Dig criteria with the shared, closed characteristic vocabulary."""
    criteria = _parse_criteria(phrase)
    def known(node):
        if isinstance(node, dict):
            for key, value in node.items():
                if key in ('type', 'all_types', 'without_type'):
                    if any(parse_head(word) is None for word in (value if isinstance(value, list) else [value])):
                        return False
                elif not known(value):
                    return False
        elif isinstance(node, list):
            return all(known(value) for value in node)
        return True
    return criteria if criteria is not None and known(criteria) else None


def parse_inspection(text: str, parse_tail: Callable) -> list[EffectSpec] | None:
    """Read each step independently; an unknown step rejects the complete sequence.

    Existing whole-block handlers keep precedence. X and measured counts are
    deliberately outside this bounded grammar (PAR-144's safety boundary).
    """
    parts = [s.strip().rstrip('.') for s in re.split(r'\.\s+', text.strip().rstrip('.'))]
    lead = _LEAD.fullmatch(parts[0])
    if lead is None:
        return None
    target = lead['target'] or lead['hand_target'] or lead['library_target']
    params = {'zone': 'hand' if lead['hand_target'] else 'library',
              'count': int(lead['count'] or lead['target_count'] or 1), 'reveal': lead['verb'] == 'reveal' or bool(lead['hand_target'] or lead['library_target'] or lead['each']),
              # "each player's library" (Case the Joint): one top card per library.
              'scope': 'each_player' if lead['each'] or lead['each_library'] else 'target' if target else 'you'}
    if target:
        params['target_kind'] = target
    if lead['may_look']:
        # RULE 701.20 / 608.2d: "you may look at ..." is its own yes/no; "if you do" then only repeats that it was taken.
        params['optional_look'] = True
    steps = []
    markers = []
    selected = False
    # Coordinated steps share exactly the same inspected pool.
    sentences = []
    for part in parts[1:]:
        # Coordinated quantified selections reuse the same source pool.
        part = re.sub(r' and (?=up to \d+ .+? from among)', '. put ', part)
        # Ellipsis repeats the selection's object and verb (Moment of Truth).
        part = re.sub(r', (?:and )?(\d+) (into your (?:hand|graveyard)|on the bottom of your library)',
                      r'. put \1 of them \2', part)
        part = re.sub(r' and the rest ', '. put the rest ', part)
        # PAR-354: "exile 1 of them and put the other into your hand": the other card is the one pick's rest.
        part = re.sub(r' and (?=put the other )', '. ', part)
        # PAR-354: "any number of them / of those cards" names the same pool as "any number of cards from among them".
        part = re.sub(r'\bany number of (?:them|those cards)\b', 'any number of cards from among them', part)
        # PAR-292 M29: "reveal ... from among them, then put those cards on top of your library": the put is its own step.
        part = re.sub(r', then (?=put (?:that card|those cards|them) on top of your library)', '. ', part)
        sentences.extend(re.split(r'\. |,? (?:and |then )?(?=(?:put|exile) the rest\b)', part))
    for sentence in sentences:
        sentence = re.sub(r'^then ', '', sentence)
        if params.get('optional_look') and not steps and not selected:
            sentence = re.sub(r"^if you do,\s*", "", sentence)
        conditional = re.fullmatch(r"if you (?:(?P<negative>don't|didn't|do not)|do),\s*(?P<body>.+)", sentence)
        condition = None
        if conditional:
            if not selected:
                return None
            condition = 'not_chosen' if conditional['negative'] else 'chosen'
            sentence = conditional['body']
        if condition:
            # A guarded step is parsed recursively through the same step grammar,
            # then attached to the already established selection.
            nested = parse_inspection(parts[0] + '. choose a card from among them. ' + sentence, parse_tail)
            if not nested or len(nested) != 1:
                return None
            guarded = nested[0].params['steps'][1:]
            steps.extend({**step, 'condition': condition} for step in guarded)
            continue
        if sentence in ('that player shuffles', 'shuffle', 'shuffle your library'):
            steps.append({'op': 'shuffle', 'owners': sentence == 'that player shuffles'})
            continue
        rest = re.fullmatch(r'(?:put (?:the rest(?: of (?:the cards revealed this way|the revealed cards|them))?|the other) (.+)|exile the rest)', sentence)
        if rest:
            dest = 'exile' if sentence == 'exile the rest' else _DEST.get(rest[1])
            if dest is None:
                return None
            steps.append({'op': 'move', 'pool': 'rest', 'destination': dest})
            continue
        pick = _PICK.fullmatch(sentence)
        if pick:
            # PAR-354: "put a random creature card from among them": the engine draws the card, the player does not
            # choose (RULE 701.19 style random selection, `choose.random`).
            at_random_pick = bool(pick['criteria']) and pick['criteria'].startswith('random ')
            criteria = parse_criteria((pick['criteria'][len('random '):] if at_random_pick else pick['criteria']) or 'card')
            if criteria is None:
                return None
            quant = pick['quant']
            count = 'all' if quant in ('all', 'any number of') else int(quant.split()[-1]) if quant.split()[-1].isdigit() else 1
            optional = bool(pick['may']) or quant.startswith('up to') or quant == 'any number of'
            random_pick = pick['dest'] == 'at random' or at_random_pick
            dest = 'exile' if pick['verb'] == 'exile' else _DEST.get(pick['dest'] or '')
            if pick['dest'] and (dest is None or pick['verb'] == 'exile' and not random_pick):
                return None
            if pick['verb'] in ('put', 'reveal') and dest is None and pick['verb'] != 'reveal':
                return None
            steps.append({'op': 'choose', 'criteria': criteria, 'count': count, 'optional': optional,
                          'chooser': 'opponent' if pick['opponent'] else 'you',
                          'all': quant == 'all', 'random': random_pick})
            selected = True
            if pick['verb'] == 'reveal':
                steps.append({'op': 'reveal', 'pool': 'chosen'})
            if dest:
                steps.append({'op': 'move', 'pool': 'chosen', 'destination': dest})
            continue
        # RULE 701.20: a lone looked-at card is the pool a bare "put that card ..." picks from, so the decision is the
        # looker's own optional one-card choice (Eye Spy, Precognition); the card goes to its owner's zone (RULE 400.3).
        lone = _LONE_PUT.fullmatch(sentence)
        if lone and not selected and params['count'] == 1 and params['zone'] == 'library' and params['scope'] != 'each_player':
            dest = _DEST.get(lone['dest'])
            if dest not in _LONE_PUT_DESTINATIONS:
                return None
            steps.append({'op': 'choose', 'criteria': parse_criteria('card'), 'count': 1, 'optional': bool(lone['may']),
                          'chooser': 'you', 'all': False, 'random': False})
            steps.append({'op': 'move', 'pool': 'chosen', 'destination': dest})
            selected = True
            continue
        move = re.fullmatch(rf'(?:put {_REF} (.+)|(?:that player |they )?discards? {_REF}|exile {_REF})', sentence)
        if move and selected:
            dest = 'discard' if 'discard' in sentence else 'exile' if sentence.startswith('exile') else _DEST.get(move[1])
            if dest is None:
                return None
            steps.append({'op': 'move', 'pool': 'chosen', 'destination': dest})
            continue
        # A payoff counts the original per-player revealed set, not the rest.
        payoff = re.fullmatch(r'for each (?P<criteria>.+? cards?) revealed this way, (?P<body>.+)', sentence)
        if payoff:
            criteria = parse_criteria(payoff['criteria'])
            effects = parse_tail(re.sub(r'^you ', '', payoff['body']))
            if criteria is None or not effects:
                return None
            steps.append({'op': 'payoff', 'criteria': criteria, 'effects': [s.to_dict() for s in effects]})
            continue
        if sentence in ('put those cards into their owners\' hands', 'each player puts the card they revealed this way into their hand'):
            steps.append({'op': 'move', 'pool': 'all', 'destination': 'hand'})
            continue
        # A free tail must not announce targets hidden inside this resolution-only sequence.
        if re.search(r'\btarget\b', sentence):
            return None
        single_reveal_condition = (params['count'] == 1 and params['zone'] == 'library' and params['reveal']
                                   and re.match(r"if (?:it's|it is|that card is) ", sentence))
        if not single_reveal_condition and re.search(r"\b(?:it|its|them|they|that card|those cards|revealed this way)\b", sentence):
            return None
        effects = parse_tail(sentence)
        if effects and single_reveal_condition:
            def revealed(node):
                if isinstance(node, dict):
                    return {**{k: revealed(v) for k, v in node.items()}, **({'of': 'revealed'} if node.get('kind') in ('is_card_type', 'is_color', 'is_subtype') and 'of' not in node else {})}
                if isinstance(node, list):
                    return [revealed(v) for v in node]
                return node
            effects = [EffectSpec(e.type, revealed(e.params), condition=revealed(e.condition)) for e in effects]
            # "If it's a land card, untap this creature and it gets +1/+1": the leading "if" gates the whole
            # sentence, but the shared tail attaches it to the first effect only. Gate the compound as one unit.
            gate = effects[0].condition
            if gate is None or any(e.condition not in (None, gate) for e in effects):
                return None
            if len(effects) > 1:
                effects = [EffectSpec('seq', {'effects': [EffectSpec(e.type, e.params).to_dict() for e in effects]},
                                      condition=gate)]
        if effects is None:
            return None
        markers.extend(e for e in effects if e.type.endswith('_marker'))
        executable = [e for e in effects if not e.type.endswith('_marker')]
        if executable:
            steps.append({'op': 'effects', 'effects': [s.to_dict() for s in executable]})
    params['steps'] = steps
    return [EffectSpec('inspect_cards', params), *markers]


def starts_inspection(text: str) -> bool:
    return _LEAD.fullmatch(re.split(r"\.\s+", text.strip().rstrip('.'))[0]) is not None


_PRONOUN_FOLLOW_UP = re.compile(r"\b(?:it|its|them|they|that card|those cards|the revealed cards?)\b", re.I)


#: "equal to its / that card's mana value" after a lone "reveal the top card of your library" measures that revealed
#: card (RULE 701.20), which `InspectCardsEffect` leaves as `GameContext.revealed_card`; it is not a dangling pronoun.
_REVEALED_AMOUNT_FOLLOW_UP = re.compile(
    r"\b(?:equal to|where x is) (?:its|that card's|the revealed card's) (?:mana value|power|toughness)\b", re.I,
)


def leaves_dangling_reference(specs: list, follow_up: str) -> bool:
    """True if ``specs`` end in a bare lead (no steps) and ``follow_up`` refers back to what it inspected.

    A bare lead is a legitimate whole ability ("look at the top card of your library"), but as the first half of
    "Reveal the top card. If it's a creature card, put it into your hand." the pronoun would otherwise bind to the
    ability's source (RULE 608.2c). Such a pair belongs to the whole-block Dig grammar or stays unclaimed."""
    def bare_lead(node) -> bool:
        if isinstance(node, dict):
            if node.get('type') == 'inspect_cards' and not (node.get('params') or {}).get('steps'):
                return True
            return any(bare_lead(v) for v in node.values())
        return isinstance(node, list) and any(bare_lead(v) for v in node)
    if _REVEALED_AMOUNT_FOLLOW_UP.search(follow_up):
        return False
    return bool(specs) and bare_lead([e.to_dict() for e in specs[-1:]]) and _PRONOUN_FOLLOW_UP.search(follow_up) is not None


def reads_revealed_amount(body: str) -> bool:
    """A lone "reveal the top card of your library" lead whose later sentence measures that card ("where X is that
    card's mana value"): the whole-block inspection grammar declines it (its tail may not use pronouns), but the clause
    sequencer reads it as lead + referent amount (RULE 701.20), so the sequencer's result must survive."""
    parts = re.split(r"\.\s+", body.strip().rstrip("."))
    lead = _LEAD.fullmatch(parts[0])
    # Exactly lead + one measuring sentence: a conditional or a move of the card ("If it's a creature card, ... put it
    # into your hand", Sapling of Colfenor) is the inspection grammar's own business and must not be half-read.
    return (lead is not None and lead["verb"] == "reveal" and not lead["target"] and not lead["count"]
            and len(parts) == 2 and _REVEALED_AMOUNT_FOLLOW_UP.search(parts[1]) is not None
            and not re.search(r"\b(?:if|put|then|exile|return)\b", parts[1]))
