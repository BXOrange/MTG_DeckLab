"""Replacement-clause recognition (RULE 614/616) — a permanent's standing

"if X would Y, Z instead" sentence, docs/09's Phase 1 "static-shaped"
family. The binder side (`game/effects/core.py`'s `ReplacementRegistry`) has
long supported `prevent_damage`/`double_damage`/`additional_damage`/
`double_counters`/`double_tokens`; this module supplies the *recognition*
half for all five — the ones with a single, fixed real-card
phrasing (Doubling Season/Anointed Procession's token- and
counter-doubling lines, Torbran/Mechanized Warfare's "plus N damage" line,
Furnace of Rath/Dictate of the Twin Gods/Gratuitous Violence/Fiery
Emancipation's damage-multiplying lines, and — MEC-30 — the Sphere cycle/
Urza's Armor/Shield of the Realm family's "if a `<source qualifier>` would
deal damage to `<recipient>`, prevent `<amount>` of that damage" line below).
`prevent_damage_shield`'s real cards (Riot Control/Thought Lash) are a
different, *one-shot spell effect* shape ("Prevent all/the next N damage
that would be dealt to you this turn" grants a temporary shield, it isn't
itself a standing permanent ability) and aren't covered here — nor is the
"a source **of your choice**" one-shot family (Circle of Protection/Rune of
Protection and ~25 siblings): a *choice* isn't a plain replacement clause,
and the family's real per-card variety (ETB-chosen colours/artists,
sacrifice costs, "if damage is prevented this way" riders) is hand-authored
in `game/card_catalogue` instead (MEC-30's own documented choice,
not a gap — see that batch's `Done_Backend.md` entry).

RULE 616.1's full "if X would Y, Z instead" grammar has many more real
formulations (further target/duration variants) than the ones covered so
far — deliberately not attempted exhaustively here; see
`docs/implementation-state/BACKLOG.md` (PAR tickets) for the remaining open scope.

Pure regex + data — **no `game/` imports** (front-end security boundary).
"""

from __future__ import annotations

import re
from typing import Optional

from ..spec import EffectSpec
from .clause_primitives import EXCLUDES_SOURCE_PARAM
from .counter_replacement_statics import counter_modifier_specs, damage_to_counters_specs
from .life_replacement_statics import opponent_life_change_specs, state_conditioned_replacement_specs
from .damage_modifier_statics import damage_modifier_specs
from .die_exile_statics import die_to_exile_then_specs
from .draw_replacement_statics import draw_instead_specs
from .loss_replacement_statics import lose_game_instead_specs
from .prevention_statics import prevention_static_specs
from .subgrammars import COLOR_LETTERS

#: Colour words → their WUBRG symbol (`additional_damage`'s single-colour
#: filter). PAR-63: this module imported *nothing* from `subgrammars` before —
#: the first cross-module reuse `14_` S5 asks for.
_COLOR_WORDS = COLOR_LETTERS

#: Doubling Season's/Anointed Procession's token-doubling line — identical
#: phrasing on every real card that prints it.
_DOUBLE_TOKENS_RE = re.compile(
    r"if an effect would create 1 or more tokens under your control, "
    r"it creates twice that many of those tokens instead",
    re.IGNORECASE,
)
#: PAR-104: "If 1 or more tokens would be created under your control, those tokens plus a Mutagen token are
#: created instead." (Donatello, the Brains; Peregrin Took's Food is the hand-authored original) — one extra
#: named token alongside every creation (`additional_named_token`). The names are `effect_rows.shared.NAMED_TOKEN_WORDS`'
#: closed set: a name outside it would synthesize a blank token.
_ADDITIONAL_NAMED_TOKEN_RE = re.compile(
    r"if 1 or more tokens would be created under your control, those tokens plus an? (?:additional )?"
    r"(?P<name>treasure|clue|food|blood|mutagen) token are created instead",
    re.IGNORECASE,
)
#: "If you would create 1 or more [Treasure] tokens, instead create those tokens plus an additional
#: Treasure token." (Xorn, Jolene, Tippy-Toe Terrific Partner) — the same extra named token, but only
#: alongside a creation of the *named* kind (``only_token``) or, with no kind, of any token.
_ADDITIONAL_NAMED_TOKEN_INSTEAD_RE = re.compile(
    r"if you would create 1 or more (?P<only>treasure |clue |food |blood )?tokens, "
    r"instead create those tokens plus an? additional (?P<name>treasure|clue|food|blood|mutagen) token",
    re.IGNORECASE,
)
#: "If 1 or more tokens would be created under your control, twice that many of those tokens are created instead."
#: (Mondrak, Glory Dominus; Bard, King of Dale; Adrix and Nev; Elspeth, Storm Slayer; Exalted Sunborn) — the same
#: RULE 614.1/111.5 token doubler as Doubling Season, worded as a creation event rather than "an effect".
_DOUBLE_TOKENS_TWICE_RE = re.compile(
    r"if 1 or more tokens would be created under your control, twice that many of those tokens are created instead",
    re.IGNORECASE,
)
#: "If you would create a Food token, instead create a Food token and a Treasure token." (Bilbo, Fellow Conspirator):
#: the original creation stands and one extra named token joins it, i.e. `additional_named_token` scoped to the kind.
_NAMED_TOKEN_PLUS_ANOTHER_RE = re.compile(
    r"if you would create an? (?P<only>treasure|clue|food|blood) token, instead create an? (?P=only) token "
    r"and an? (?P<name>treasure|clue|food|blood) token",
    re.IGNORECASE,
)
#: "If 1 or more tokens would be created under your control, those tokens plus a 1/1 green Frog creature token are
#: created instead." (Quina, Qu Gourmet) — one extra creature token per creation (`additional_creature_tokens`,
#: ``fixed_amount`` 1), unlike Chatterfang's "that many".
_ADDITIONAL_CREATURE_TOKEN_RE = re.compile(
    r"if 1 or more tokens would be created under your control, those tokens plus an? (?P<p>\d+)/(?P<t>\d+) "
    r"(?P<color>white|blue|black|red|green) (?P<sub>[a-z]+) creature token are created instead",
    re.IGNORECASE,
)
#: "If 1 or more artifact tokens would be created under your control, that many 5/5 red Dragon creature tokens with
#: flying are created instead." (Draconic Visitor) — `substitute_token` from every artifact token.
_SUBSTITUTE_ARTIFACT_TOKENS_RE = re.compile(
    r"if 1 or more artifact tokens would be created under your control, that many (?P<p>\d+)/(?P<t>\d+) "
    r"(?P<color>white|blue|black|red|green) (?P<sub>[a-z]+) creature tokens with (?P<kw>flying) are created instead",
    re.IGNORECASE,
)
#: "If an opponent would create a Clue, they create a Blood instead." (Bloodspatter Vampire) — an opponent's
#: creation of the named token is replaced by the other named token (`substitute_token`, ``scope`` opponents).
_OPPONENT_NAMED_TOKEN_SWAP_RE = re.compile(
    r"if an opponent would create an? (?P<frm>treasure|clue|food|blood)(?: token)?, they create an? "
    r"(?P<to>treasure|clue|food|blood)(?: token)? instead",
    re.IGNORECASE,
)
#: Doubling Season's counter-doubling line ("a permanent you control" —
#: the real card's own wording; engine-side unscoped by ``kind``, but this
#: specific sentence is target-controller-scoped in its own text).
_DOUBLE_COUNTERS_RE = re.compile(
    r"if an effect would put 1 or more counters on a permanent you control, "
    r"it puts twice that many of those counters on that permanent instead",
    re.IGNORECASE,
)
#: Innkeeper's Talent's differently-scoped counter-doubling line: "if
#: **you** would put counters on a permanent or player" — a *causer*-scoped
#: sentence (whoever's effect places the counters), not Doubling Season's
#: *recipient*-scoped "on a permanent you control" — see
#: `_double_counters_replacement`'s ``your_effects_only`` docstring for the
#: distinction. Its "or player" half needs no special-casing here: the
#: engine's `EventType.COUNTER` handling is already recipient-agnostic
#: (`RulesEngine.add_player_counters` fires the same event shape for a
#: player recipient as `add_counters` does for a permanent).
_DOUBLE_COUNTERS_YOUR_EFFECTS_RE = re.compile(
    r"if you would put 1 or more counters on a permanent or player, "
    r"put twice that many of each of those kinds of counters on that "
    r"permanent or player instead",
    re.IGNORECASE,
)
#: Torbran, Thane of Red Fell's "plus N damage" line — one or two source
#: qualifiers joined by "or", each either a WUBRG colour word or a type word
#: (currently only "artifact" — Mechanized Warfare's "a red or artifact
#: source"; extend the word list as a real card needs another, mirroring
#: `_additional_damage_replacement`'s own "extend as needed" note).
_SOURCE_QUALIFIER_WORD = r"white|blue|black|red|green|artifact"
_ADDITIONAL_DAMAGE_RE = re.compile(
    rf"if a (?P<q1>{_SOURCE_QUALIFIER_WORD})(?: or (?P<q2>{_SOURCE_QUALIFIER_WORD}))? "
    r"source you control would deal damage to "
    r"an opponent or a permanent an opponent controls, it deals that much damage plus "
    r"(?P<n>\d+) instead",
    re.IGNORECASE,
)


#: The damage-multiplying family (RULE 616.1) — Furnace of Rath/Dictate of
#: the Twin Gods's unscoped "a source" line, Gratuitous Violence's narrower
#: "a *creature* you control" line (no "combat" qualifier despite the
#: card's own flavor — note its tail doesn't repeat "to that permanent or
#: player" the way the other two do, hence the trailing phrase below is
#: optional rather than assumed present), and Fiery Emancipation's "triple"
#: sibling of the unscoped line, scoped to "a source *you control*" (any
#: permanent, not creature-only). One regex parameterized over
#: {scope, multiplier} rather than three near-identical literals.
_DAMAGE_MULTIPLIER_RE = re.compile(
    r"if a (?P<scope>source|creature you control|source you control) would deal damage to a "
    r"permanent or player, it deals (?P<mult>double|triple) that damage"
    r"(?P<tail> to that permanent or player)? instead",
    re.IGNORECASE,
)

#: The exact three (scope, multiplier, has-trailing-phrase) combinations the
#: three original literals covered — kept as an explicit whitelist rather
#: than accepting the regex's full cross product, since e.g. "a source you
#: control ... double ... to that permanent or player instead" (Angrath's
#: Marauders) is a real, un-modeled printed shape the original three
#: literals never happened to cover; recognizing it is real new coverage,
#: not a side effect of this refactor, so it's deliberately left out here.
_DAMAGE_MULTIPLIER_SHAPES: dict[tuple[str, str, bool], dict] = {
    ("source", "double", True): {},
    ("creature you control", "double", False): {"creature_only": True, "your_sources_only": True},
    ("source you control", "triple", True): {"your_sources_only": True, "multiplier": 3},
}


def _damage_multiplier_spec(m: re.Match[str]) -> Optional[EffectSpec]:
    key = (m.group("scope"), m.group("mult"), m.group("tail") is not None)
    params = _DAMAGE_MULTIPLIER_SHAPES.get(key)
    if params is None:
        return None
    return EffectSpec("double_damage", dict(params))


#: Life-gain replacement, "if you would gain life, ... instead" (RULE
#: 119.3/616.1). Two real shapes: additive "that much life plus N" (Angel of
#: Vitality) and multiplicative "twice that much life" (Boon Reflection/
#: Alhammarret's Archive/Rhox Faithmender). Always self-scoped ("if **you**
#: would gain life") — every real card is a permanent whose controller is
#: the gaining player, so the engine's `_gain_life_replacement` reads the
#: `LIFE_GAIN` event's `player_id` against the effect's own controller.
_GAIN_LIFE_PLUS_RE = re.compile(
    r"if you would gain life, you gain that much life plus (?P<n>\d+) instead",
    re.IGNORECASE,
)
_GAIN_LIFE_DOUBLE_RE = re.compile(
    r"if you would gain life, you gain twice that much life instead",
    re.IGNORECASE,
)

#: PAR-263: "if you would draw a card[ except the first one you draw in each of your draw steps], draw N cards
#: instead" (Mr. Spock, Thought Reflection, Alhammarret's Archive, Teferi's Ageless Insight) — RULE 614.1a.
_DRAW_MULTIPLIER_RE = re.compile(
    r"if you would draw a card"
    r"(?P<except> except the first (?:one|1) you draw in each of your draw steps)?, "
    r"draw (?P<n>\d+) cards instead",
    re.IGNORECASE,
)

#: "+1/+1 counters on a creature/permanent you control" replacement (RULE
#: 616.1) — the recipient-scoped counter family, distinct from Doubling
#: Season's unscoped `_DOUBLE_COUNTERS_RE` above. Additive "that many plus N"
#: (Hardened Scales/Conclave Mentor for a creature, Kami of Whispered Hopes
#: for any permanent) or multiplicative "twice that many" (Branching
#: Evolution/Corpsejack Menace). The recipient noun in the tail
#: ("it"/"that creature"/"that permanent") is along for the ride.
#: PAR-109: "If 1 or more counters would be put on an artifact or creature you control, that many plus 1 of each
#: of those kinds of counters are put on that permanent instead." (Winding Constrictor), "If you would put 1 or
#: more counters on a permanent you control, put that many plus 1 of each of those kinds of counters on that
#: permanent instead." (Doc Samson), and Winding Constrictor's player half "If you would get 1 or more counters,
#: you get that many plus 1 of each of those kinds of counters instead." — `double_counters` with ``plus`` and no
#: ``kind`` (every kind is raised by one, RULE 616.1).
_COUNTERS_PLUS_ONE_OF_EACH_RE = re.compile(
    r"if (?:1 or more counters would be put on (?P<who>a permanent you control|a permanent your team controls|"
    r"an artifact or creature you control), "
    r"that many plus 1 of each of those kinds of counters are put on that permanent instead"
    r"|(?P<doc>you would put 1 or more counters on a permanent you control, put that many plus 1 of each of those "
    r"kinds of counters on that permanent instead)"
    r"|(?P<get>you would get 1 or more counters, you get that many plus 1 of each of those kinds of counters instead)"
    r"|(?P<laezel>you would put 1 or more counters on a creature or planeswalker you control or on yourself, put "
    r"that many plus 1 of each of those kinds of counters on that permanent or player instead))",
    re.IGNORECASE,
)


def _counters_plus_one_of_each_spec(m: "re.Match[str]") -> EffectSpec:
    if m.group("get"):
        return EffectSpec("double_counters", {"plus": 1, "recipient": "you_player"})
    if m.group("laezel"):
        return EffectSpec("double_counters", {
            "plus": 1, "recipient": "creature_planeswalker_or_you", "your_effects_only": True,
        })
    if m.group("doc"):
        return EffectSpec("double_counters", {
            "plus": 1, "recipient": "permanent_you_control", "your_effects_only": True,
        })
    who = m.group("who").lower()
    return EffectSpec("double_counters", {
        "plus": 1,
        "recipient": "artifact_or_creature_you_control" if who.startswith("an artifact") else "permanent_you_control",
    })


_COUNTERS_YOU_CONTROL_PLUS_RE = re.compile(
    r"if 1 or more \+1/\+1 counters would be put on a (?P<who>creature|permanent) you control, "
    r"that many plus (?P<n>\d+) \+1/\+1 counters are put on (?:it|that (?:creature|permanent)) instead",
    re.IGNORECASE,
)
_COUNTERS_YOU_CONTROL_DOUBLE_RE = re.compile(
    r"if 1 or more \+1/\+1 counters would be put on a (?P<who>creature|permanent) you control, "
    r"twice that many \+1/\+1 counters are put on (?:it|that (?:creature|permanent)) instead",
    re.IGNORECASE,
)

#: PAR-264: the creature-/artifact-scoped counter replacements that are not "+1/+1" and not "a permanent":
#: Dr. Joseph M'Benga's "If you would put 1 or more counters on a creature you control, put twice that many of each of
#: those kinds of counters on that creature instead." (causer-scoped, every kind), Lt. Cmdr. Geordi La Forge's "If you would
#: put 1 or more charge counters on an artifact you control, put twice that many charge counters on that artifact
#: instead." and Optimization Annex's "If 1 or more charge counters would be put on an artifact you control, that many plus
#: 1 charge counters are put on it instead." (recipient-scoped). RULE 614.1a / 616.1; the named kind is one counter word.
_COUNTERS_ON_RECIPIENT_RE = re.compile(
    r"if (?:"
    r"you would put 1 or more (?P<kind_a>[a-z]+ )?counters on (?P<who_a>a creature|an artifact) you control, "
    r"put twice that many (?:of each of those kinds of |(?P=kind_a))counters on that (?:creature|artifact) instead"
    r"|1 or more (?P<kind_b>[a-z]+) counters would be put on (?P<who_b>an artifact) you control, "
    r"that many plus 1 (?P=kind_b) counters are put on it instead)",
    re.IGNORECASE,
)


def _counters_on_recipient_spec(m: "re.Match[str]") -> EffectSpec:
    plus = m.group("kind_b") is not None
    kind = (m.group("kind_b") if plus else m.group("kind_a") or "").strip().lower()
    who = (m.group("who_b") if plus else m.group("who_a")).lower()
    params: dict = {"recipient": "artifact_you_control" if who == "an artifact" else "creature_you_control"}
    if kind:
        params["kind"] = kind
    if plus:
        params["plus"] = 1
    else:
        params["your_effects_only"] = True  # "if **you** would put" is causer-scoped (Doc Samson's sibling)
    return EffectSpec("double_counters", params)


#: PAR-264 (Dr. McCoy, Surly Surgeon): "If another creature you control with a +1/+1 counter on it would be destroyed,
#: instead remove all +1/+1 counters from it and all damage already dealt to it is healed." -- a RULE 614.1a DESTROY
#: replacement (`destroy_remove_counters`); the heal is RULE 701.69a.
_DESTROY_REMOVE_COUNTERS_RE = re.compile(
    r"if another creature you control with an? \+1/\+1 counter on it would be destroyed, "
    r"instead remove all \+1/\+1 counters from it and all damage already dealt to it is healed",
    re.IGNORECASE,
)

#: "If ~ would die, exile it instead" (RULE 616.1) — a creature's
#: battlefield→graveyard move redirected to exile. ``subject`` scopes it:
#: "this creature"/"~" (Gloomshrieker — self), "a creature you control", "a
#: creature an opponent controls" (Corpseweaver Prodigy), or a bare "a
#: creature" (any). The trailing referent ("it") is along for the ride.
_DIE_TO_EXILE_RE = re.compile(
    r"if (?P<subject>this creature|~|a creature you control|"
    r"a creature an opponent controls|"
    # MEC-49: "a creature/permanent dealt damage by ~ / enchanted creature
    # this turn" (Kumano, Master Yamabushi / Kumano's Blessing) — scoped by
    # damage history, checked against
    # `GameState.creatures_damaged_by_source_this_turn`.
    r"a (?:creature|permanent) dealt damage by (?:~|enchanted creature) this turn|"
    r"a creature) would die(?: this turn)?, exile (?:it|that creature|that permanent) instead",
    re.IGNORECASE,
)
_DIE_SUBJECT_MAP = {
    "this creature": "self",
    "~": "self",
    "a creature you control": "you_control",
    "a creature an opponent controls": "opponents_control",
    "a creature dealt damage by ~ this turn": "damaged_by_source_this_turn",
    "a permanent dealt damage by ~ this turn": "damaged_by_source_this_turn",
    "a creature dealt damage by enchanted creature this turn": "damaged_by_attached_this_turn",
    "a permanent dealt damage by enchanted creature this turn": "damaged_by_attached_this_turn",
    "a creature": "any",
}

#: The alternative-win-condition family (Jace, Wielder of Mysteries/
#: Laboratory Maniac-shaped, RULE 104.3a/120-adjacent) — "If you would draw
#: a card while your library has no cards in it, you win the game instead."
#: A recurring exact phrasing across several real cards (Elixir of
#: Immortality-adjacent effects use a different shape, not this one).
_WIN_INSTEAD_OF_EMPTY_DRAW_RE = re.compile(
    r"if you would draw a card while your library has no cards? in it, "
    r"you win the game instead",
    re.IGNORECASE,
)

#: MEC-30: the standing "if a `<source qualifier>` would deal damage to
#: `<recipient>`, prevent `<amount>` of that damage" family — the Sphere
#: cycle (Duty/Grace/Law/Purity/Reason/Truth), Urza's Armor/Orbs of
#: Warding/Protection of the Hekma/Heart-Shaped Herb/Guardian Seraph,
#: Daunting Defender/Djeru, With Eyes Open/Temple Altisaur, and Shield of
#: the Realm/Avatar. Two regexes (a literal ``\d+``/"all but N" amount, and
#: Shield of the Avatar's own "X … where X is the number of creatures you
#: control" count-selector amount) rather than one, since the trailing
#: "where X is …" clause changes the sentence shape rather than just one
#: word within it — the same "don't force one regex to swallow a
#: structurally different tail" call `_DAMAGE_MULTIPLIER_RE`'s own
#: ``tail`` group already makes.
_PREVENT_QUALIFIER_ALT = (
    r"a white source|a blue source|a black source|a red source|a green source|"
    r"an artifact|a creature|a source an opponent controls|a source"
)
#: The qualifier text (lower-cased) → `_prevent_damage_replacement`'s own
#: ``source_filter`` shape, or ``None`` for the unqualified "a source".
_PREVENT_QUALIFIER_MAP: dict[str, Optional[dict]] = {
    "a white source": {"color": "W"},
    "a blue source": {"color": "U"},
    "a black source": {"color": "B"},
    "a red source": {"color": "R"},
    "a green source": {"color": "G"},
    "an artifact": {"card_type": "artifact"},
    "a creature": {"is_creature": True},
    "a source an opponent controls": {"controller": "opponent"},
    "a source": None,
}
_PREVENT_RECIPIENT_ALT = (
    r"you|equipped creature|a planeswalker you control|"
    r"a \w+ creature you control|another \w+ you control"
)
_STANDING_PREVENT_RE = re.compile(
    rf"if (?P<qualifier>{_PREVENT_QUALIFIER_ALT}) would deal damage to "
    rf"(?P<recipient>{_PREVENT_RECIPIENT_ALT}), "
    r"prevent (?P<amount>\d+|all but \d+) of that damage",
    re.IGNORECASE,
)
_STANDING_PREVENT_COUNT_RE = re.compile(
    rf"if (?P<qualifier>{_PREVENT_QUALIFIER_ALT}) would deal damage to "
    rf"(?P<recipient>{_PREVENT_RECIPIENT_ALT}), "
    r"prevent x of that damage, where x is the number of creatures you control",
    re.IGNORECASE,
)


#: The Phantom cycle (Phantom Centaur / Phantom Flock / Phantom Nantuko /
#: Phantom Nishoba / Phantom Nomad / Phantom Tiger / Phantom Wurm): "If
#: damage would be dealt to ~, prevent that damage. Remove a +1/+1 counter
#: from ~." — a self-shield that pays one +1/+1 counter per damage event
#: rather than a numeric budget. `_prevent_damage_replacement`'s ``rider``
#: with the new ``remove_self_counter`` kind (`RulesEngine.
#: apply_prevent_rider`); these creatures are printed 0/0, so once the last
#: counter goes the RULE 704.5g SBA finishes them.
#: RULE 706.3-adjacent advantage / disadvantage — "If you would roll one or
#: more dice, instead roll that many dice plus one and ignore the lowest
#: roll." (Pixie Guide, Barbarian Class level 1, Wilhelt-adjacent) and its
#: "ignore the highest roll" disadvantage mirror. The "Grant an Advantage —"
#: / "Grant a Disadvantage —" ability-word label (RULE 207.2c, no rules
#: meaning) is stripped here since the segmenter's permanent-static fallback
#: doesn't peel it. Engine side: `_roll_dice_modifier_replacement` rewrites
#: the pre-roll `ROLL_DICE` event's ``count``/``ignore_lowest``/
#: ``ignore_highest``.
_ROLL_DICE_MODIFIER_RE = re.compile(
    r"(?:grant (?:an advantage|a disadvantage) [—–-] )?"
    r"if you would roll 1 or more dice, instead roll that many dice "
    r"plus (?P<plus>1|one|\d+) and ignore the (?P<extreme>lowest|highest) roll",
    re.IGNORECASE,
)

#: RULE 705.3 / 706 "ignore one": Krark's Thumb ("flip 2 coins and ignore 1"),
#: Krark's Other Thumb ("roll 2 of those dice and ignore 1 of those results")
#: and Ichor Elixir (planar dice plus 1, ignore 1) — `_ignore_one_replacement`
#: (`ignore_one`, ``kind`` coin / die / planar).
_IGNORE_ONE_RE = re.compile(
    r"if you would (?:"
    r"(?P<coin>flip a coin), instead flip 2 coins"
    r"|(?P<die>roll a die), instead roll 2 of those dice"
    r"|(?P<planar>roll 1 or more planar dice), instead roll that many planar dice plus 1"
    r") and ignore 1(?: of those results)?",
    re.IGNORECASE,
)

#: RULE 701.69a + Wolverine, Fierce Fighter: "If damage would be dealt to ~,
#: instead that damage is dealt, but all other damage already dealt to
#: (it|him|her|them) is healed." A replacement that leaves the damage
#: unchanged and, as a side effect, heals ~'s previously-marked damage —
#: `_heal_others_on_damage_replacement` (`heal_others_on_damage`).
_HEAL_OTHERS_ON_DAMAGE_RE = re.compile(
    r"if damage would be dealt to ~, instead that damage is dealt, "
    r"but all other damage already dealt to (?:it|him|her|them) is healed",
    re.IGNORECASE,
)

#: Unbreathing Horde's one-sentence form ("If ~ would be dealt damage, prevent that damage and remove a +1/+1
#: counter from it.") is the same shield: the alternation covers both printings.
_PHANTOM_PREVENT_RE = re.compile(
    r"if (?:damage would be dealt to ~, prevent that damage\.\s*|~ would be dealt damage, prevent that damage and )"
    r"remove a (?P<counter>\+1/\+1|-1/-1) counter from (?:~|it)\.?",
    re.IGNORECASE,
)


def _prevent_recipient_params(recipient: str) -> Optional[dict]:
    """``recipient`` (already lower-cased) → `_prevent_damage_replacement`'s
    own ``to``/``recipient_filter`` params, or ``None`` if unrecognized."""
    if recipient == "you":
        return {"to": "controller"}
    if recipient in ("equipped creature", "enchanted creature"):
        return {"to": "attached_permanent"}
    if recipient in ("~", "this creature", "this permanent"):
        return {"to": "self"}
    if recipient == "creatures":
        return {"to": "all_creatures"}
    if recipient == "creatures you control":
        return {"to": "creatures_you_control"}
    if recipient == "attacking creatures you control":
        return {"to": "creatures_you_control", "recipient_filter": {"attacking": True}}
    if recipient == "creature tokens you control":
        return {"to": "creatures_you_control", "recipient_filter": {"token": True}}
    if recipient == "a planeswalker you control":
        return {"to": "controlled_permanent", "recipient_filter": {"card_type": "planeswalker"}}
    if recipient == "another creature you control":
        # PAR-139 (Vigor): any *other* creature — a card type, not the subtype word the rows below read.
        return {
            "to": "controlled_permanent",
            "recipient_filter": {"card_type": "creature", EXCLUDES_SOURCE_PARAM: True},
        }
    if recipient.startswith("a ") and recipient.endswith(" creature you control"):
        subtype = recipient[len("a "):-len(" creature you control")]
        return {"to": "controlled_permanent", "recipient_filter": {"subtype": subtype}}
    if recipient.startswith("another ") and recipient.endswith(" you control"):
        subtype = recipient[len("another "):-len(" you control")]
        return {
            "to": "controlled_permanent",
            "recipient_filter": {"subtype": subtype, EXCLUDES_SOURCE_PARAM: True},
        }
    return None


#: PAR-139: "If [noncombat|combat] damage would be dealt to `<recipient>`, prevent that damage. `<rider keyed on
#: the amount prevented>`" — Phyrexian Hydra / Stormwild Capridor ("Put a -1/-1 [+1/+1] counter on ~ for each 1
#: damage prevented this way"), Vigor ("… on that creature …"), Purity ("You gain life equal to the damage
#: prevented this way"). A standing `prevent_damage` shield whose ``rider`` (`apply_prevent_rider`) reads the
#: prevented amount; "combat" narrows by the DAMAGE event's own flag (``source_filter["combat"]``).
_COUNTER_KIND = r"[+\-]\d+/[+\-]\d+"
_PREVENT_THEN_RIDER_RE = re.compile(
    r"if (?:(?P<combat>noncombat |combat )?damage would be dealt to "
    r"(?P<recipient>~|you|another creature you control|equipped creature)"
    r"(?: while it has an? (?P<while_kind>" + _COUNTER_KIND + r") counter on it)?"
    # Ironscale Hydra: the damage source is "a creature", the recipient the permanent itself.
    r"|a creature would deal (?P<creature_combat>combat) damage to (?P<recipient2>~)"
    # Panther Habit: the host named as the one dealt damage.
    r"|(?P<recipient3>equipped creature) would be dealt damage)"
    r", prevent that damage(?:\.\s*|,? and )"
    r"(?:put an? (?P<kind>" + _COUNTER_KIND + r") counter on (?P<on>~|that creature) for each 1 damage prevented this way"
    r"|(?P<life>you gain life equal to the damage prevented this way)"
    r"|put that many (?P<many_kind>" + _COUNTER_KIND + r") counters on (?:it|~|him)"
    r"|put an? (?P<one_kind>" + _COUNTER_KIND + r") counter on ~"
    r"|remove (?P<rm_n>an?|that many) (?P<rm_kind>" + _COUNTER_KIND + r") counters? from (?:it|~)"
    r"|mill (?P<mill_twice>twice )?that many cards"
    r"|(?P<exile_top>exile that many cards from the top of your library)"
    # Phyrexian Vindicator: a reflexive trigger sized by the amount prevented.
    r"|(?P<reflexive>when damage is prevented this way, ~ deals that much damage to any other target))",
    re.IGNORECASE,
)


def _prevent_then_rider_spec(m: "re.Match[str]") -> Optional[EffectSpec]:
    recipient_text = (m.group("recipient") or m.group("recipient2") or m.group("recipient3")).lower()
    params = _prevent_recipient_params(recipient_text)
    if params is None:
        return None
    on = (m.group("on") or "").lower()
    rider: dict
    if m.group("life"):
        rider = {"kind": "gain_life", "recipient": "you"}
    elif m.group("kind"):
        if on == "~":
            rider = {"kind": "add_scaled_counters", "on": "self", "counter": m.group("kind")}
        elif recipient_text == "another creature you control":
            rider = {"kind": "add_scaled_counters", "on": "recipient", "counter": m.group("kind")}
        else:
            return None  # "that creature" only names the recipient of a "another creature" shield
    elif m.group("many_kind"):
        # "put that many +1/+1 counters on it": the shield's own permanent for "~", the host for "equipped".
        if recipient_text == "~":
            rider = {"kind": "add_scaled_counters", "on": "self", "counter": m.group("many_kind")}
        elif recipient_text == "equipped creature":
            rider = {"kind": "add_scaled_counters", "on": "recipient", "counter": m.group("many_kind")}
        else:
            return None
    elif m.group("one_kind"):
        if recipient_text != "~":
            return None
        rider = {"kind": "add_self_counter", "counter": m.group("one_kind")}
    elif m.group("rm_kind"):
        if recipient_text != "~":
            return None
        rider = {"kind": "remove_self_counter", "counter": m.group("rm_kind"),
                 **({"scaled": True} if m.group("rm_n").lower() == "that many" else {"count": 1})}
    elif m.group("mill_twice") is not None or re.search(r"\bmill\b", m.group(0), re.IGNORECASE):
        # "your library" is the shield's controller's, whoever the damage was headed for.
        rider = {"kind": "mill", "recipient": "you", "factor": 2 if m.group("mill_twice") else 1}
    elif m.group("exile_top"):
        rider = {"kind": "exile_top_of_library_scaled", "recipient": "you"}
    elif m.group("reflexive"):
        if recipient_text != "~":
            return None
        # "any other target" (RULE 109.5): the shield's own permanent is not a legal choice of the reflexive trigger.
        rider = {"kind": "reflexive_damage", EXCLUDES_SOURCE_PARAM: True}
    else:
        return None
    spec_params = {**params, "amount": "all", "rider": rider}
    source_filter: dict = {}
    if m.group("combat"):
        source_filter["combat"] = m.group("combat").strip().lower() == "combat"
    if m.group("creature_combat"):
        source_filter.update({"combat": True, "is_creature": True})
    if source_filter:
        spec_params["source_filter"] = source_filter
    if m.group("while_kind"):
        spec_params["requires_counter"] = m.group("while_kind")
    return EffectSpec("prevent_damage", spec_params)


def _standing_prevent_spec(m: "re.Match[str]") -> Optional[EffectSpec]:
    qualifier = m.group("qualifier").lower()
    if qualifier not in _PREVENT_QUALIFIER_MAP:
        return None
    recipient_params = _prevent_recipient_params(m.group("recipient").lower())
    if recipient_params is None:
        return None
    params: dict = dict(recipient_params)
    source_filter = _PREVENT_QUALIFIER_MAP[qualifier]
    if source_filter is not None:
        params["source_filter"] = source_filter
    amount = m.group("amount").lower()
    if amount.startswith("all but "):
        params["amount"] = {"all_but": int(amount[len("all but "):])}
    else:
        params["amount"] = int(amount)
    return EffectSpec("prevent_damage", params)


#: PAR-78: the *imperative* sentence shape — "Prevent all damage that
#: would be dealt to `<recipient>`[ by `<source filter>`]." (Cho-Manno,
#: Revolutionary/Argothian Pixies/Bubble Matrix/Inner Sanctum/…) — a bare
#: permanent's own un-triggered "Prevent all damage…" line is a standing
#: replacement effect (RULE 613), not a one-shot resolve-time grant (see
#: `catalogue.handlers`'s own one-shot ``"prevent_damage_shield"`` family,
#: which only ever fires through a trigger/activated-cost/spell-effect
#: wrapper — `segmenter.segment_line`'s ``allow_spell_effect`` gate leaves
#: a bare permanent imperative unclaimed for that family on purpose).
#: `ReplacementRegistry`'s existing ``"prevent_damage"`` factory (Sphere/
#: absorb/Shield of the Realm family, MEC-30) already has everything this
#: needs; only the recognition was missing. A plural-noun ``by <filter>``
#: vocabulary distinct from `_PREVENT_QUALIFIER_MAP`'s singular ``if <X>
#: would deal damage…`` qualifier (different real-card grammar, same
#: underlying ``source_filter`` shape).
_PREVENT_ALL_SOURCE_FILTER_PHRASES: dict[str, dict] = {
    "creatures": {"is_creature": True},
    "artifact creatures": {"is_creature": True, "card_type": "artifact"},
    "artifact sources": {"card_type": "artifact"},
    "sources you control": {"controller": "you"},
    "sources you don'?t control": {"controller": "opponent"},
    "creatures with first strike": {"is_creature": True, "keyword": "first_strike"},
    "deserts": {"subtype": "desert"},
    "enchanted creatures": {"is_creature": True, "enchanted": True},
}
_PREVENT_ALL_SOURCE_FILTER_ALT = "|".join(
    sorted(_PREVENT_ALL_SOURCE_FILTER_PHRASES, key=len, reverse=True)
)
_PREVENT_ALL_RECIPIENT_ALT = (
    r"~|this creature|this permanent|you|enchanted creature|"
    r"attacking creatures you control|creature tokens you control|"
    r"creatures you control|creatures"
)
_PREVENT_ALL_DAMAGE_RE = re.compile(
    rf"prevent all damage that would be dealt to (?P<recipient>{_PREVENT_ALL_RECIPIENT_ALT})"
    rf"(?: by (?P<filter>{_PREVENT_ALL_SOURCE_FILTER_ALT}))?",
    re.IGNORECASE,
)


def _prevent_all_damage_standing_spec(m: "re.Match[str]") -> Optional[EffectSpec]:
    recipient_params = _prevent_recipient_params(m.group("recipient").lower())
    if recipient_params is None:
        return None
    params: dict = dict(recipient_params)
    params["amount"] = "all"
    filt = m.group("filter")
    if filt:
        text = filt.strip().lower()
        source_filter = next(
            (dict(v) for k, v in _PREVENT_ALL_SOURCE_FILTER_PHRASES.items() if re.fullmatch(k, text)),
            None,
        )
        if source_filter is None:
            return None
        params["source_filter"] = source_filter
    return EffectSpec("prevent_damage", params)


def _standing_prevent_count_spec(m: "re.Match[str]") -> Optional[EffectSpec]:
    qualifier = m.group("qualifier").lower()
    if qualifier not in _PREVENT_QUALIFIER_MAP:
        return None
    recipient_params = _prevent_recipient_params(m.group("recipient").lower())
    if recipient_params is None:
        return None
    params: dict = dict(recipient_params)
    source_filter = _PREVENT_QUALIFIER_MAP[qualifier]
    if source_filter is not None:
        params["source_filter"] = source_filter
    params["amount_count_selector"] = "creatures_you_control"
    return EffectSpec("prevent_damage", params)


#: Effect types `replacement_clause_specs` can emit -- they bind through `ReplacementRegistry`, never `EffectRegistry`.
REPLACEMENT_CLAUSE_EFFECT_TYPES: frozenset[str] = frozenset({
    "additional_creature_tokens", "additional_damage", "damage_to_counters", "opponent_life_change", "additional_named_token", "destroy_remove_counters", "die_to_exile", "double_counters",
    "double_damage", "reduce_damage",
    "double_tokens", "draw_instead", "draw_multiplier", "lose_game_instead", "optional_draw_dig", "gain_life_replacement", "heal_others_on_damage", "ignore_one", "prevent_damage",
    "redirect_damage", "roll_dice_modifier", "substitute_token", "win_instead_of_empty_draw",
})


def standing_ability_kind(specs: list[EffectSpec]) -> str:
    """``"replacement"`` when a standing clause's specs are all replacement effects, else ``"static"``.

    RULE 614.1 / 615: "prevent all damage ..." (also behind an "as long as ..."/"during your turn" gate) is a
    replacement/prevention effect, not a RULE 613 continuous effect, so it binds via `build_replacements`.
    """
    if specs and all(spec.type in REPLACEMENT_CLAUSE_EFFECT_TYPES for spec in specs):
        return "replacement"
    return "static"


# RULE 614.1a: the entire two-sentence replacement is one ability.
_OPTIONAL_DRAW_DIG_RE = re.compile(
    r"if you would draw a card, you may instead choose land or nonland and reveal cards "
    r"from the top of your library until you reveal a card of the chosen kind\. "
    r"put that card into your hand and put all other cards revealed this way on the bottom "
    r"of your library in (?P<order>any order|a random order)", re.IGNORECASE,
)


def replacement_clause_specs(clause: str) -> Optional[list[EffectSpec]]:
    """`EffectSpec`s for a standing replacement-effect ``clause``, or ``None``.

    Full-matches the clause, mirroring `static_handlers.static_effect_specs`
    (its sibling in `segmenter.segment_line`'s permanent-only fallback) —
    a partial/differently-worded match stays unclaimed rather than guessed.
    """
    text = clause.strip().rstrip(".").strip()

    m = _OPTIONAL_DRAW_DIG_RE.fullmatch(text)
    if m is not None:
        return [EffectSpec("optional_draw_dig", {"random_order": m.group("order") == "a random order"})]

    if _DOUBLE_TOKENS_RE.fullmatch(text):
        return [EffectSpec("double_tokens", {})]

    m = _ADDITIONAL_NAMED_TOKEN_RE.fullmatch(text)
    if m is not None:
        return [EffectSpec("additional_named_token", {"token_name": m.group("name").capitalize()})]

    m = _ADDITIONAL_NAMED_TOKEN_INSTEAD_RE.fullmatch(text)
    if m is not None:
        params = {"token_name": m.group("name").capitalize()}
        if m.group("only"):
            params["only_token"] = m.group("only").strip().capitalize()
        return [EffectSpec("additional_named_token", params)]

    if _DOUBLE_TOKENS_TWICE_RE.fullmatch(text):
        return [EffectSpec("double_tokens", {})]

    m = _NAMED_TOKEN_PLUS_ANOTHER_RE.fullmatch(text)
    if m is not None and m.group("only").lower() != m.group("name").lower():
        return [EffectSpec("additional_named_token", {
            "token_name": m.group("name").capitalize(), "only_token": m.group("only").capitalize()})]

    m = _ADDITIONAL_CREATURE_TOKEN_RE.fullmatch(text)
    if m is not None:
        sub = m.group("sub").capitalize()
        return [EffectSpec("additional_creature_tokens", {
            "token_name": sub, "power": int(m.group("p")), "toughness": int(m.group("t")),
            "colors": [_COLOR_WORDS[m.group("color").lower()]], "subtypes": [sub], "fixed_amount": 1})]

    m = _SUBSTITUTE_ARTIFACT_TOKENS_RE.fullmatch(text)
    if m is not None:
        sub = m.group("sub").capitalize()
        return [EffectSpec("substitute_token", {
            "from_artifact_tokens": True,
            "to": {"token_name": sub, "power": int(m.group("p")), "toughness": int(m.group("t")),
                   "colors": [_COLOR_WORDS[m.group("color").lower()]], "subtypes": [sub],
                   "keywords": [m.group("kw").lower()]}})]

    m = _OPPONENT_NAMED_TOKEN_SWAP_RE.fullmatch(text)
    if m is not None and m.group("frm").lower() != m.group("to").lower():
        return [EffectSpec("substitute_token", {
            "from_token": m.group("frm").capitalize(), "scope": "opponents",
            "to": {"token_name": m.group("to").capitalize(), "named_token": True}})]

    if _DOUBLE_COUNTERS_RE.fullmatch(text):
        return [EffectSpec("double_counters", {})]

    if _DOUBLE_COUNTERS_YOUR_EFFECTS_RE.fullmatch(text):
        return [EffectSpec("double_counters", {"your_effects_only": True})]

    m = _ADDITIONAL_DAMAGE_RE.fullmatch(text)
    if m is not None:
        quals = [m.group("q1")] + ([m.group("q2")] if m.group("q2") else [])
        colors = sorted({_COLOR_WORDS[q.lower()] for q in quals if q.lower() in _COLOR_WORDS})
        types = sorted({q.lower() for q in quals if q.lower() not in _COLOR_WORDS})
        params: dict = {
            "amount": int(m.group("n")), "your_sources_only": True, "to_opponent_only": True,
        }
        if len(colors) == 1 and not types:
            # The single-colour shape (Torbran) — kept as the pre-existing
            # ``color`` singular param for backward compatibility.
            params["color"] = colors[0]
        else:
            if colors:
                params["colors"] = colors
            if types:
                params["types"] = types
        return [EffectSpec("additional_damage", params)]

    if _WIN_INSTEAD_OF_EMPTY_DRAW_RE.fullmatch(text):
        return [EffectSpec("win_instead_of_empty_draw", {})]

    m = _DAMAGE_MULTIPLIER_RE.fullmatch(text)
    if m is not None:
        spec = _damage_multiplier_spec(m)
        if spec is not None:
            return [spec]

    m = _COUNTERS_PLUS_ONE_OF_EACH_RE.fullmatch(text)
    if m is not None:
        return [_counters_plus_one_of_each_spec(m)]

    m = _GAIN_LIFE_PLUS_RE.fullmatch(text)
    if m is not None:
        return [EffectSpec("gain_life_replacement", {"plus": int(m.group("n"))})]

    m = _DRAW_MULTIPLIER_RE.fullmatch(text)
    if m is not None:
        return [EffectSpec("draw_multiplier", {
            "multiplier": int(m.group("n")), "except_first_in_draw_step": bool(m.group("except")),
        })]

    if _GAIN_LIFE_DOUBLE_RE.fullmatch(text):
        return [EffectSpec("gain_life_replacement", {})]  # multiplier defaults to 2

    m = _COUNTERS_YOU_CONTROL_PLUS_RE.fullmatch(text)
    if m is not None:
        recipient = "creature_you_control" if m.group("who") == "creature" else "permanent_you_control"
        return [EffectSpec("double_counters", {
            "kind": "+1/+1", "plus": int(m.group("n")), "recipient": recipient,
        })]

    m = _COUNTERS_YOU_CONTROL_DOUBLE_RE.fullmatch(text)
    if m is not None:
        recipient = "creature_you_control" if m.group("who") == "creature" else "permanent_you_control"
        return [EffectSpec("double_counters", {"kind": "+1/+1", "recipient": recipient})]

    m = _COUNTERS_ON_RECIPIENT_RE.fullmatch(text)
    if m is not None:
        return [_counters_on_recipient_spec(m)]

    if _DESTROY_REMOVE_COUNTERS_RE.fullmatch(text):
        return [EffectSpec("destroy_remove_counters", {"kind": "+1/+1", "other": True, "heal": True})]

    m = _DIE_TO_EXILE_RE.fullmatch(text)
    if m is not None:
        return [EffectSpec("die_to_exile", {"subject": _DIE_SUBJECT_MAP[m.group("subject").lower()]})]

    if _HEAL_OTHERS_ON_DAMAGE_RE.fullmatch(text):
        return [EffectSpec("heal_others_on_damage", {})]

    m = _IGNORE_ONE_RE.fullmatch(text)
    if m is not None:
        kind = "coin" if m.group("coin") else "die" if m.group("die") else "planar"
        return [EffectSpec("ignore_one", {"kind": kind})]

    m = _ROLL_DICE_MODIFIER_RE.fullmatch(text)
    if m is not None:
        plus_raw = m.group("plus").lower()
        plus = 1 if plus_raw == "one" else int(plus_raw)
        extreme = "ignore_lowest" if m.group("extreme").lower() == "lowest" else "ignore_highest"
        return [EffectSpec("roll_dice_modifier", {"plus": plus, extreme: 1})]

    m = _PHANTOM_PREVENT_RE.fullmatch(text)
    if m is not None:
        return [EffectSpec("prevent_damage", {
            "to": "self",
            "amount": "all",
            "rider": {"kind": "remove_self_counter", "counter": m.group("counter"), "count": 1},
        })]

    m = _PREVENT_THEN_RIDER_RE.fullmatch(text)
    if m is not None:
        spec = _prevent_then_rider_spec(m)
        if spec is not None:
            return [spec]

    m = _STANDING_PREVENT_COUNT_RE.fullmatch(text)
    if m is not None:
        spec = _standing_prevent_count_spec(m)
        if spec is not None:
            return [spec]

    m = _STANDING_PREVENT_RE.fullmatch(text)
    if m is not None:
        spec = _standing_prevent_spec(m)
        if spec is not None:
            return [spec]

    m = _PREVENT_ALL_DAMAGE_RE.fullmatch(text)
    if m is not None:
        spec = _prevent_all_damage_standing_spec(m)
        if spec is not None:
            return [spec]

    # PAR-216: the open object-phrase grammar behind the closed vocabulary above (combat/noncombat, hosts, redirects).
    return prevention_static_specs(text) or damage_modifier_specs(text) or lose_game_instead_specs(text) or die_to_exile_then_specs(text) or draw_instead_specs(text) or counter_modifier_specs(text) or damage_to_counters_specs(text) or opponent_life_change_specs(text) or state_conditioned_replacement_specs(text)
