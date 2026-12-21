"""RULE 608.2d: variable payments and their resolution-local referents."""
import re
from collections.abc import Callable

from ..spec import EffectSpec

PAID_AMOUNT = "$paid"
PAID_BY_PLAYER = "$paid_by_player"

_SCOPE = {
    "you": "you", "each player": "apnap",
    "starting with you, each player": "starting_with_you",
    "each player starting with you": "starting_with_you",
}
_PAYMENT = re.compile(
    r"(?P<scope>starting with you, each player|each player starting with you|each player|you) may "
    r"(?:pay any amount of (?P<resource>mana|life|\{e\})|(?P<discard>discard any number of cards))"
)
_ENERGY_PREFIX = re.compile(r"(?P<target>choose target spell\. )?(?P<gain>you get (?:x \{e\}|(?:\{e\})+)), then ")
_TOTAL = re.compile(r"(?P<effect>.+), where x is the total amount of (?P<resource>mana|life|\{e\}) paid this way")
_PER_PLAYER = re.compile(r"(each player creates .+) for each 1 life they paid this way")
_WIPE = re.compile(
    r"destroy each (?P<types>(?:artifact|creature|enchantment)(?:, (?:artifact|creature|enchantment))*"
    r"(?:,? and (?:artifact|creature|enchantment))?) with mana value less than or equal to the amount of \{e\} paid this way"
)
#: "each player searches their library for up to X basic land cards, where X is the total amount of mana paid this way, puts them
#: onto the battlefield tapped, then shuffles" (Collective Voyage): the where-clause sits mid-sentence, so `_TOTAL` cannot split it.
_SEARCH_TOTAL = re.compile(
    r"each player searches their library for up to x (?P<what>basic land) cards, where x is the total amount of mana "
    r"paid this way, puts them onto the battlefield tapped, then shuffles"
)
#: A stand-in count the per-player search sentence is parsed with before the paid amount replaces it (RULE 608.2d).
_PROBE_SEARCH_COUNT = 2
_REPEAT_LIFE = "repeat this process until no 1 pays life. "


def _total_payoff(effect, parse_clause):
    if effect == "each player draws x cards":
        return EffectSpec("draw", {"count": PAID_AMOUNT, "selector": "each_player"})
    if effect == "each player mills x cards":
        return EffectSpec("mill", {"count": PAID_AMOUNT, "selector": "each_player"})
    if re.fullmatch(r"~ gets \+x/\+0 until end of turn", effect):
        return EffectSpec("pump", {"power": PAID_AMOUNT})
    if effect.startswith("each player creates x "):
        return _token_payoff(effect.replace("creates x ", "creates 1 ", 1), parse_clause, "count", PAID_AMOUNT)
    return None


def _paid_count(node):
    """``node`` with every ``count`` equal to the probe stand-in replaced by the paid amount, at any depth."""
    if isinstance(node, dict):
        return {k: PAID_AMOUNT if k == "count" and v == _PROBE_SEARCH_COUNT else _paid_count(v) for k, v in node.items()}
    if isinstance(node, list):
        return [_paid_count(v) for v in node]
    return node


def _search_total_payoff(parse_clause):
    specs = parse_clause(
        f"each player searches their library for up to {_PROBE_SEARCH_COUNT} basic land cards, "
        "puts them onto the battlefield tapped, then shuffles"
    )
    if not specs or len(specs) != 1 or specs[0].type != "for_each":
        return None
    return EffectSpec("for_each", _paid_count(specs[0].params))


def _token_payoff(text, parse_clause, key, value):
    specs = parse_clause(text)
    # Shared entry uses the plain token definition; leave token riders to their own grammar.
    fields = {"count", "power", "toughness", "colors", "subtypes", "keywords", "token_name", "creators"}
    if (specs and len(specs) == 1 and specs[0].type == "create_token"
            and specs[0].params.get("creators") == "each_player" and specs[0].params.keys() <= fields):
        return EffectSpec("create_token", {**specs[0].params, key: value, "simultaneous_creators": True})
    return None


def amount_payment_specs(
    body: str, parse_clause: Callable[[str], list[EffectSpec] | None],
) -> list[EffectSpec] | None:
    head, _, payoff = body.strip().rstrip(".").partition(". ")
    if not payoff and head.startswith("discard any number of cards, then "):
        head, payoff = head.split(", then ", 1)
    prefix = _ENERGY_PREFIX.match(body.strip())
    target = prefix and prefix["target"]
    if target:
        head, _, payoff = body.strip()[len(target):].rstrip(".").partition(". ")
    if prefix:
        head = head.removeprefix(prefix["gain"] + ", then ")
    if head == "discard any number of cards":
        head = "you may " + head
    payment = _PAYMENT.fullmatch(head)
    if not payment:
        return None
    resource = payment["resource"] or "discard"
    repeat = resource == "life" and payoff.startswith(_REPEAT_LIFE)
    if repeat:
        payoff = payoff.removeprefix(_REPEAT_LIFE)
    total = _TOTAL.fullmatch(payoff)
    per_player = _PER_PLAYER.fullmatch(payoff)
    wipe = _WIPE.fullmatch(payoff)
    search_total = _SEARCH_TOTAL.fullmatch(payoff)
    result = None
    if search_total and resource == "mana" and not target:
        result = _search_total_payoff(parse_clause)
    elif total and resource == total["resource"] and not target:
        result = _total_payoff(total["effect"], parse_clause)
    elif resource in {"life", "discard"} and not target and payment["scope"] == "you" and payoff in {
        "draw that many cards", "if you do, draw that many cards",
    }:
        result = EffectSpec("draw", {"count": PAID_AMOUNT})
    elif resource == "discard" and not target and payment["scope"] == "you" and payoff == "draw that many cards plus 1":
        # RULE 608.2d: "that many cards plus 1" (Brass's Tunnel-Grinder) is the paid amount, then one more card, drawn even
        # when the player discarded nothing (0 + 1).
        result = [EffectSpec("draw", {"count": PAID_AMOUNT}), EffectSpec("draw", {"count": 1})]
    elif per_player and resource == "life" and not target:
        result = _token_payoff(per_player[1], parse_clause, "counts_by_player", PAID_BY_PLAYER)
    elif wipe and resource == "{e}" and not target:
        types = re.findall(r"artifact|creature|enchantment", wipe["types"])
        result = EffectSpec("destroy", {
            "group": {"zone": "battlefield", "of": "any", "filter": {"card_type_any": types}},
            "filter": {"max_mana_value": PAID_AMOUNT},
        })
    elif target and resource == "{e}" and payoff == "counter that spell unless its controller pays {1} for each {e} paid this way":
        result = EffectSpec("counter_unless_pay", {"target_kind": "spell", "unless_pays_generic": PAID_AMOUNT})
    if result is None and payoff:
        return None
    if (repeat or prefix) and result is None:
        return None
    specs = []
    if prefix:
        if resource != "{e}":
            return None
        gain = prefix["gain"]
        specs.append(EffectSpec("add_player_counters", {
            "kind": "energy", "amount": "x" if gain.startswith("you get x") else gain.count("{e}"),
        }))
    specs.append(EffectSpec("amount_payment", {
        "resource": "energy" if resource == "{e}" else resource,
        "scope": _SCOPE[payment["scope"]], "repeat": repeat,
        "effects": [r.to_dict() for r in (result if isinstance(result, list) else [result])] if result is not None else [],
    }))
    return specs
