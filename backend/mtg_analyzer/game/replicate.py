"""Announced payments for granted Replicate instances (RULE 702.56)."""
from contextlib import contextmanager
from dataclasses import dataclass
from functools import wraps
from inspect import signature
from typing import Any, Optional

from ..models.mana.mana_cost import ManaCost


@dataclass(frozen=True)
class Instance:
    """One instance of Replicate (RULE 702.56b: each instance is paid and triggers on its own)."""

    mana: ManaCost
    #: The cost beyond its mana ("Tap an untapped Dalek you control", "Pay {E}{E}{E}"), one payment of it, or ``None``.
    extra: Optional[Any]
    #: The cost as shown to the player.
    text: str


def costs_for(engine, player, obj, face="front"):
    """The Replicate instances of the spell being announced, in order: its own printed Replicate (RULE 702.56a, MEC-187), then
    each live granted one (Hugh). A printed cost with more than mana ("Replicate--Tap an untapped Horror you control") keeps
    that part in `Instance.extra`, paid once per replication through the additional-cost payer."""
    from . import continuous, keyword_costs

    card = engine._face_card(obj, face) or obj.card
    instances = []
    printed = (getattr(obj, "parametric_keywords", None) or {}).get("replicate") or {}
    if printed.get("cost"):
        text = str(printed["cost"])
        instances.append(Instance(keyword_costs.keyword_mana_cost(text), keyword_costs.keyword_nonmana_cost(text), text))
    if card.is_artifact:
        instances.extend(
            Instance(ManaCost.parse(ability.params["cost"]), None, str(ability.params["cost"]))
            for ability in continuous._battlefield_static_abilities(engine.state)
            if ability.layer == "grant_replicate"
            and ability.source.controller_id == player.id
            and not continuous._static_ability_ceased(ability))
    return instances


def has_added_cost(obj):
    return any(getattr(obj, name, None) is not None for name in ("_splice_cost", "_replicate_cost"))


@contextmanager
def announced(engine, player, obj, counts, face="front", free=False, alt_cost=False):
    costs = costs_for(engine, player, obj, face)
    if (not isinstance(counts, (list, tuple)) or len(counts) != len(costs)
            or any(type(n) is not int or n < 0 for n in counts)):
        raise ValueError("Choose a nonnegative Replicate payment count for each instance")
    total = ManaCost()
    extras = []
    for instance, count in zip(costs, counts):
        for _ in range(count):
            total = total.add(instance.mana)
            if instance.extra is not None:
                extras.append(instance.extra)  # RULE 702.56a: paid once per replication, picks and energy included
    values = {"_replicate_cost": total, "_replicate_counts": tuple(counts), "_replicate_extra_costs": extras,
              "_replicate_free_mana": free, "_replicate_alternative": alt_cost}
    old = {name: getattr(obj, name) for name in values if hasattr(obj, name)}
    for name, value in values.items():
        setattr(obj, name, value)
    try:
        yield
    finally:
        for name in values:
            if name in old:
                setattr(obj, name, old[name])
            elif hasattr(obj, name):
                delattr(obj, name)


def with_replicate(method):
    """Keep one announcement active through legality, pricing and the cast event."""
    sig = signature(method)

    @wraps(method)
    def wrapped(engine, player, obj, *args, replicate=None, **kwargs):
        if replicate is None:
            return method(engine, player, obj, *args, **kwargs)
        args_by_name = sig.bind_partial(engine, player, obj, *args, **kwargs).arguments
        try:
            with announced(engine, player, obj, replicate, args_by_name.get("face", "front"),
                           args_by_name.get("free", False), args_by_name.get("alt_cost", False)):
                return method(engine, player, obj, *args, **kwargs)
        except ValueError:
            if method.__name__ == "can_cast":
                return False
            raise
    return wrapped


def offer_payments(method):
    sig = signature(method)

    @wraps(method)
    def wrapped(engine, player, obj, *args, **kwargs):
        action = method(engine, player, obj, *args, **kwargs)
        face = sig.bind_partial(engine, player, obj, *args, **kwargs).arguments.get("face", "front")
        costs = costs_for(engine, player, obj, face)
        if costs:
            action["replicate_costs"] = [instance.text for instance in costs]
            # RULE 601.2b: what each replication asks the caster to pick (one payment's worth, in the offer fields the
            # board and the bots already answer); the client scales the counts by the number of times it pays.
            pick_costs = []
            for instance in costs:
                fields: dict = {}
                if instance.extra is not None:
                    engine._additional_cost_choice_fields(player, obj, fields, instance.extra, True)
                pick_costs.append(fields)
            if any(pick_costs):
                action["replicate_pick_costs"] = pick_costs
            if action.get("kicker_variant"):
                action["kicker_variant"]["replicate_costs"] = list(action["replicate_costs"])
                if "replicate_pick_costs" in action:
                    action["kicker_variant"]["replicate_pick_costs"] = action["replicate_pick_costs"]
        return action
    return wrapped
