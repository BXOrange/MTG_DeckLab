"""Axis classification and ticket assignment for open fragments (`find_fragments.py --axes`).

Every open sentence is assigned to exactly one work package, so the packages
together cover the whole open pool with no unassigned remainder:

  BIND   claims together with its predecessor sentence      -> P1-E
  HEAD   trigger/cost head missing, body claims              -> P1-D
  MOD    deleting exactly one modifier makes it claim        -> P1-A/B/C/F
  REF    replacing a back-reference by a target makes it claim -> P1-E
  CORE   no single-axis repair; filed under its operation family -> P2-<family>,
         or P3 (singleton review) when no family pattern matches

For a MOD sentence a substitution probe then separates the two possible causes:
the modifier is replaced by a filler the parser is known to read. If that
claims, the row offers the slot and only the vocabulary is missing ("vokabel");
if not, the row does not offer the slot at all ("slot").

Deletion and substitution are diagnostics: an upper bound on what a package can
unlock, never proof. Packages say what kind of gap a sentence has; who closes a
card is `owner_of` (MEC route in `CARD_OWNERS`, else PAR-353).
READ-ONLY, like the rest of this skill.
"""

from __future__ import annotations

import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

from mtg_analyzer.parser.oracle import PARSER_VERSION, abstract_clause
from scripts import popularity  # backend/scripts/popularity.py (PAR-335): EDHREC rank weights, offline
from mtg_analyzer.parser.composition_diagnostics import (
    _ACTIVATED_SPLIT,
    _MODIFIER_AXES,
    _TRIGGER_SPLIT,
    CompositionProbe,
)

TICKET_CONDITIONS = "P1-A Bedingungen"
TICKET_AMOUNTS = "P1-B Mengen"
TICKET_FILTERS = "P1-C Objektfilter"
TICKET_HEADS = "P1-D Trigger-/Kostenköpfe"
TICKET_REFERENTS = "P1-E Rückbezug"
TICKET_SMALL_MODIFIERS = "P1-F Kleinmodifikatoren"
TICKET_SINGLETON_REVIEW = "P3 Einzelprüfung (kein Familienmuster)"
TICKET_REMEASURE = "P0 Re-measure (nur Wrapper)"
#: CORE sentences without a family on cards outside the Commander-legal pool (playtest cards,
#: memorabilia, banned one-offs). Owner decision: such text is supported only on
#: Commander-legal cards, so this residue is parked like the two packages below.
TICKET_SPECIAL_POOL = "GEPARKT Nicht Commander-legale Sonderkarten (DEFERRED.md)"
#: Parked by owner decision (DEFERRED.md), keyed by Scryfall metadata of the card's printing.
#: Parked packages stay in the assignment so the pool remains fully accounted for.
PARKED_UN_SETS = "GEPARKT Un-Sets (DEFERRED.md)"
PARKED_HORDE = "GEPARKT Horde-Challenge-Deck (DEFERRED.md)"
UN_SET_TYPE = "funny"          # Scryfall `set_type` of Un-sets, holiday and playtest joke cards
HORDE_SET_CODE = "tbth"        # "Battle the Horde" challenge deck


def parked_package(raw_card: dict) -> str | None:
    """The parked package a raw Scryfall record belongs to, if any."""
    if raw_card.get("set") == HORDE_SET_CODE:
        return PARKED_HORDE
    if raw_card.get("set_type") == UN_SET_TYPE:
        return PARKED_UN_SETS
    return None
FAMILY_TICKET_PREFIX = "P2 "

#: Modifier deletions beyond `composition_diagnostics._MODIFIER_AXES`.
_EXTRA_MODIFIER_AXES = {
    "x amount": r"\bx\b",
    "'you may' anywhere": r"\byou may ",
    "'of their/your choice'": r" of (their|your) choice",
    "'at random'": r" at random",
    "'under <who> control'": r" under (your|its owner's|their owner's|that player's) control",
    "'attacking'": r" tapped and attacking| attacking",
    "'with <quality>'": r" with [^.,]+",
    "'from <zone>'": r" from [^.,]+",
    "'named/shares/same name'": r" (named|that shares?|with the same name as) [^.,]+",
    "'in any/random order'": r" in (any|a random) order",
    "'rather than/as though'": r" (rather than|as though) [^.,]+",
    "'once each turn/activate only'":
        r"\b(this ability triggers only once each turn|activate only [^.]+|only once each turn)\.?",
    "qualifier adjective":
        r"\b(non[a-z]+|legendary|tapped|untapped|attacking|blocking|historic|modified|token|nontoken) ",
}
MODIFIER_AXES = {**_MODIFIER_AXES, **_EXTRA_MODIFIER_AXES}

#: Which Phase-1 package owns each modifier axis. Axes not listed are small modifiers.
_AXIS_TICKETS = {
    "leading 'if <cond>,'": TICKET_CONDITIONS,
    "trailing 'if <cond>'": TICKET_CONDITIONS,
    "trailing 'unless <cond>'": TICKET_CONDITIONS,
    "for each <count>": TICKET_AMOUNTS,
    "where X is / equal to <amount>": TICKET_AMOUNTS,
    "x amount": TICKET_AMOUNTS,
    "'with <quality>'": TICKET_FILTERS,
    "'from <zone>'": TICKET_FILTERS,
    "'named/shares/same name'": TICKET_FILTERS,
    "'another / other'": TICKET_FILTERS,
    "qualifier adjective": TICKET_FILTERS,
    "'tapped'": TICKET_FILTERS,
    "'attacking'": TICKET_FILTERS,
    "'you don't control / an opponent controls'": TICKET_FILTERS,
    "scope word (each opponent / target player)": TICKET_FILTERS,
}

#: Known-good fillers for the substitution probe (axis -> replacement text).
_AXIS_FILLERS = {
    "leading 'if <cond>,'": "if you control a creature, ",
    "trailing 'if <cond>'": " if you control a creature",
    "trailing 'unless <cond>'": " unless you pay {1}",
    "for each <count>": " for each creature you control",
    "'with <quality>'": " with flying",
    "'from <zone>'": " from your graveyard",
}
_WHERE_X_FILLER = ", where x is the number of creatures you control"
_EQUAL_TO_FILLER = " equal to the number of creatures you control"

#: Back-references and the stand-in antecedent that replaces each in the REF probe.
_REFERENT_STANDINS = [
    (r"\bthat creature\b", "target creature"), (r"\bthose creatures\b", "all creatures"),
    (r"\bthat card\b", "target card"), (r"\bthose cards\b", "target cards"),
    (r"\bthat player\b", "target player"), (r"\bthat permanent\b", "target permanent"),
    (r"\bthat spell\b", "target spell"), (r"\bthem\b", "target creature"), (r"\bit\b", "target creature"),
    (r"\bthat many\b", "2"), (r"\bthat much\b", "2"), (r"\bthe exiled card\b", "target card"),
    (r"\bthe token\b", "target creature"), (r"\bthat land\b", "target land"),
    (r"\bthat opponent\b", "target opponent"), (r"\btheir\b", "your"), (r"\bthey\b", "you"),
]

#: Table rows ("1—9 | "), loyalty costs ("+1: "), ability words ("descend 4 — "),
#: bullets and saga chapters in front of a body: not part of the operation.
_BODY_PREFIX_RE = re.compile(
    r"^(?:\d+(?:[—-]\d+)?\+? \| |[+−-]?\d+: |[a-z' ]{2,30}(?: \d+)? — |• |[ivx]+(?:, [ivx]+)* — )+")

#: Operation families for CORE sentences, first match wins (order = precedence:
#: linkage kinds first, then zones, then plain operations).
FAMILY_PATTERNS = [
    ("Ersatzeffekte (would/instead)", r"\bwould\b|\binstead\b"),
    ("Zauber-Erlaubnis und Alternativkosten",
     r"\bmay (cast|play|activate)\b|rather than|as though|without paying"),
    ("Kostenmodifikatoren und Zusatzkosten",
     r"\bcosts? (\{|x|up to)|\bcost an additional\b|\bcost is reduced\b|\bless to (cast|activate)|\bmore to (cast|activate)|additional cost"),
    ("Einschränkungen (can't/must/only)",
     r"\bcan't\b|\bmust\b|\bcan (attack|block)\b|\bonly (during|if|as|once|any)\b|\bactivate only\b"
     r"|\bno more (than|times)\b|\bonly .*\bmay activate\b|\bcan cast only\b"),
    ("Statische Dauereffekte (as long as/has/gets)",
     r"\bas long as\b|^(~|enchanted|equipped|each|all|other|creatures?|[a-z]+s you control)\b.*"
     r"\b(has|have|gets?|is|are|lose|loses)\b"
     r"|\benters? (un)?tapped\b|\bplay with (your|their) hands? revealed\b|^~ is (the|every|all)\b"
     r"|\b(are|is) [^.]*\bin addition to\b|\bcounters remain\b|\b(don't|doesn't) (cause|trigger)\b"
     r"|\bmaximum hand size\b|\bare (white|blue|black|red|green|colorless)\b|\bare the second chosen type\b|\baren't put into\b|\ban additional time\b"),
    ("As-enters und Enters-with", r"^as ~ |^as this |\bas you cast\b|\benters with\b|\benters tapped\b|\benters? as\b"),
    ("Wahl (choose/vote/random/benennen)",
     r"\bchoose\b|\bvotes?\b|at random|secretly|\bname a\b|\bof (your|their) choice\b|\bguess|\bpiles?\b"
     r"|\bbid(ding)?\b|\bare revealed\b|\btied for\b|\bnote a\b"),
    ("Stapel: Neutralisieren und Ziele ändern", r"\bcounter (target|that|all|up to|it\b)|\bchange (the|a|any) targets?\b|\bcounter the spell\b"),
    ("Textänderung", r"\bchange the text\b|\breplacing all instances\b"),
    ("Spielerbezogene Aktionen",
     r"^(each|target|that|any|an|the) (player|opponent)|\beach foe\b|\ban opponent chooses\b|\beach (player|opponent)\b|\bdefending player\b"
     r"|\battacking player\b|\bits (controller|owner) (may|adds?|puts?|creates?|draws?|loses?|gains?|chooses?)\b"),
    ("Bibliothek (ansehen/aufdecken/suchen/millen)",
     r"\blook at\b|\breveals?\b|\bmills?\b|top (card|\w+ cards)|\bsearch\b|\bbottom of\b|\bshuffle"
     r"|\bfrom among them\b|\bthe rest\b"),
    ("Exil und Bezug auf exilierte Karten", r"\bexiled?\b"),
    ("Friedhof (zurückbringen/reanimieren)", r"\bgraveyard\b"),
    ("Kopie", r"\bcop(y|ies)\b"),
    ("Spielsteine", r"\bcreates?\b|\btokens?\b"),
    ("Marken", r"\bcounters? (on|from|among)\b|\bproliferate|\b(put|remove|move|distribute)\b.*\bcounter"
               r"|\bcounter of that kind\b|\bgets? (a|an|\w+) \w+ counters?\b"),
    ("Schaden", r"\bdamage\b"),
    ("Leben", r"\blife\b"),
    ("Mana und Energie", r"\badd\b.*(\{|mana)|\bmana\b|\{(e|tk|a)\}"),
    ("Optionale Zahlung (you may pay/if you do)", r"\bpays?\b"),
    ("Anlegen (Aura/Ausrüstung)", r"\battach|\bequip|\benchant"),
    ("Kontrolle und Tausch", r"\bgain control|\bexchange\b|\bunder (your|its owner's|their) control\b"),
    ("Kampf", r"\battack|\bblock|\bcombat\b|\bfight"),
    ("Zonenwechsel (return/put)",
     r"\breturn\b|\bputs? .*\b(onto the battlefield|into (your|their|its owner's) hand|on top|on the bottom)\b"
     r"|\binto (its|their) owners?'s? (library|graveyards?)\b|\binto their owners' graveyards\b|\bunattach\b"),
    ("Charakteristik (ist/wird/Basis-P/T)",
     r"\b(it|he|she)'s (a|an|still)\b|\bthey're\b|\bisn't (a|an|snow)\b|\b(is|are) (a|an|no longer)\b|in addition to its other"
     r"|\bbase power\b|\b(double|triple)\b.*\b(power|toughness)\b|\b(power|toughness) (is|are|becomes?)\b"),
    ("P/T und Keyword-Vergabe", r"gets? [+-]|\bgains?\b|\bhas\b|\bhave\b|\bbecomes?\b|\bloses?\b"),
    ("Ziehen/Abwerfen", r"\bdraws?\b|\bdiscards?\b"),
    ("Zug und Phase", r"\bextra turn|\bskip|\buntap step|\badditional (combat|upkeep)|\bend the turn"
                      r"|\bturn order\b|\bcontrols? the second player\b"),
    ("Phasing", r"\bphases? (in|out)\b|\bphased-out\b"),
    ("Tabellen- und Variantenzeilen", r"^\d+ — |^\d+/\d+\b|^(otherwise, )?x is \d|— \d+/\d+\.?$|^to solve —"),
    ("Zähl- und Prozessanweisungen",
     r"\bcount the number\b|\brepeat the following\b|\bdo the same\b|\bdo all of the above\b|^(otherwise, )?x is the\b"
     r"|\bignore this effect\b|\bthis effect (continues|doesn't)\b|\bfor each [^.]* this way\b|\bthe result\b"),
    ("Face-down/Transform", r"face[- ](down|up)|transform|\bflip\b|\bturn(ed)? ~"),
    ("Würfel und Münze", r"\broll|\bflip a coin|\bcoin"),
    ("Keyword-Aktionen (investigate/discover/goad …)",
     r"\b(investigate|discover|goad|scry|surveil|explore|populate|amass|connive|manifest|cloak|bolster"
     r"|adapt|support|venture|incubate|forage|learn|tempts you|explores?|connives?|manifests?|amasses"
     r"|earthbend|empower|time travel|blight|recruit|craft|commander ninjutsu)\b"),
    ("Opfern/Zerstören", r"\bsacrifices?\b|\bdestroy"),
    ("Tappen/Enttappen", r"\buntaps?\b|\btaps?\b"),
    ("Spielausgang und Sonderregeln", r"\b(win|lose) the game\b|\blegend rule\b|\bround (up|down)\b|\brepeat this\b"
                                      r"|\bthe same is true\b|\bdevotion\b|\bcolor identity\b|\bspeed\b|\breroll\b"),
    ("Normalisierungs-Artefakte (Kartenname/Satzgrenze)",
     r"^~(?:$|[ ,][a-z ,!]*[.!]?$)|^[a-z ,']{1,30}!$|^target [a-z]+ card\.?$|^(?:[a-z]\.){2,}$"),
    ("Bedingte Anweisungen (if/otherwise/when)", r"^(if|otherwise|when|whenever|at the beginning)\b"),
]
_FAMILY_RES = [(name, re.compile(pattern)) for name, pattern in FAMILY_PATTERNS]

#: Track owners (re-plan of 2026-12-23, `BACKLOG.md` PAR rules). Packages and slot-inventory lists are diagnostics
#: now: they say what kind of gap a sentence has, not who closes the card. `owner_of` gives every open Commander-legal
#: card exactly one open ticket; `tests/test_par_card_owners.py` fails when an owner is no longer open.
#: The single decoupled authoring queue: every open card that is not MEC-routed (PAR-354 retired 2026-12-23).
DEFAULT_OWNER = "PAR-353"
#: Card -> the MEC ticket that must land before the card can be covered: a missing engine mechanism confirmed by grep and
#: `engine_bench.py primitives`. Overrides both tracks. Every value must be an open ticket (`tests/test_par_card_owners.py`);
#: drop the entry once the card is covered.
CARD_OWNERS: dict[str, str] = {}
#: Card -> a one-line hint at what its open sentence needs, kept from the retired family routing (2026-12-21 triage).
#: Routes nothing; the work queue prints it beside the card. Drop the entry once the card is covered.
GAP_NOTES: dict[str, str] = {
    # PAR-353 wave 5 (2026-12-23) needs.
    "Skrelv, Defector Mite": "temporary hexproof from a colour chosen at resolution + 'can't be blocked by that colour'",
    "All Will Be One": "named target kind: opponent, creature or planeswalker an opponent controls (target_frames.py)",
    "Norn's Annex": "per-creature attack tax with the attacker's choice of {W/P}: {W} or 2 life",
    "Multiversal Passage": "as-enters basic land type choice + pay 2 life or enters tapped; sets its own land type",
    "Emrakul, the World Anew": "protection from spells and from permanents cast this turn; madness for {C}x6",
    "Thousand Moons Smithy // Barracks of the Thousand": "cached card lacks the back-face oracle text (data, re-check the cache)",
    # PAR-353 wave 2 (2026-12-22) needs, recorded in the PAR-353 block; hints from the batch reports / novel fillers.
    "Comet Storm": "multikicker count with 'another target for each time this spell was kicked'",
    "Twinning Staff": "copy-count replacement (+1 copy when you would copy a spell)",
    "Oblivion Sower": "put lands exiled from a target player's library onto the battlefield under your control",
    "Everybody Lives!": "player-wide 'can't lose life this turn' plus per-player hexproof grant",
    "Mimic Vat": "imprint-style linked exile with 'each other card exiled with ~' returned",
    "Agitator Ant": "per-player put counters, then goad each creature 'that had counters'",
    "Firebender Ascension": "attack-trigger copy of an ability on a quest counter threshold",
    "Deadpool, Trading Card": "text-box exchange with another creature",
    "Ringsight": "search for a card that shares a colour with a legendary creature you control",
    "Nine-Lives Familiar": "revival counters: return with one fewer, intervening-if on the dying object",
    "Mari, the Killing Quill": "remove counters from a card in exile/other zone as a cost/effect pair",
    "Goblin Welder": "resolution check that both targets are still legal (simultaneous swap)",
    "Kozilek, the Broken Reality": "each player manifests cards from hand; count of cards manifested this way",
    # Wave 4 (2026-12-23) needs, single-card or two-card mechanisms (search cited in the reports).
    "Master of Ceremonies": "each opponent chooses a mode, results per chooser (vote has no per-voter result)",
    "Frontier Warmonger": "attack trigger scoped to an opponent or their planeswalker + 'those creatures' pump referent",
    "Light-Paws, Emperor's Voice": "search attach_to_source + 'different name than each Aura you control' criterion",
    "Ojer Pakpatiq, Deepest Epoch // Temple of Cyclical Time": "one-shot rebound grant on the triggering spell",
    "Transmutation Font": "sacrifice cost with a distinct-names constraint (costs.py has discard_different_names only)",
    "Selective Obliteration": "per-player colour choice in APNAP order, then exile by controller's choice",
    "Zada, Hedron Grinder": "one spell copy per other creature, each copy forced to a different target",
    "The Biblioplex": "activation condition: exactly 0 or 7 cards in hand",
    "Bison Whistle": "three-way top-card branch (top_card_sort has one branch)",
    "Alchemist's Gambit": "extra turn with unpreventable damage and a lose-the-game end-step trigger",
    "Inspired Idea": "maximum hand size reduced for the rest of the game",
    "Wash Away": "counter-target filter: spell not cast from its owner's hand",
    # PAR-353 wave 3 (2026-12-22) needs, single-card mechanisms (search cited in the batch reports).
    "Dragonfire Blade": "equip cost per colour of the target (continuous._TARGET_VALUES) + hexproof from monocolored",
    "Wyll's Reversal": "change_target / copy over a spell-or-ability referent with targets",
    "Library of Leng": "optional discard-destination replacement (effect discards only, top of library)",
    "Biomancer's Familiar": "one-shot adapt as though it had no +1/+1 counters",
    "Klauth, Unrivaled Ancient": "buildable: restricted mana lots with keep_until survive ManaPool.empty (batch 9, Karn, Legacy Reforged)",
    "Mirri, Weatherlight Duelist": "per-defending-player blocker cap this combat (max_blockers_total is global)",
    "Xantcha, Sleeper Agent": "enters under the control of an opponent of your choice",
    "Edgar Markov": "eminence: a trigger that functions from the command zone",
    "Seize the Spotlight": "per-opponent named choice (fame/fortune) with per-player branches",
    "Eclipsed Realms": "chosen_type_spell restriction with allow_ability; restricted enter type list",
    "Yenna, Redtooth Regent": "filter: no other permanent you control with the same name; Aura token copy attaches",
    "Gluntch, the Bestower": "three distinct chosen players, each acting for themselves",
    # PAR-353 wave 2 (2026-12-22): returned to the queue; the hint names the existing primitive or the file that was
    # off-limits that wave.
    "The Black Gate": "block restriction for a chosen player's creatures (combat.blocker_allowed); player with most life",
    "Akroma, Vision of Ixidor": "+1/+1 per listed keyword",
    "Angelic Aberration": "\"any number\" sacrifice -> \"that many\"",
    "Archon of Coronation": "\"damage doesn't cause you to lose life\"",
    "Azure Beastbinder": "one target-frame row each",
    "Bloodlord of Vaasgoth": "\"it gains bloodthirst\" on the cast spell",
    "Change of Plans": "phasing a chosen subset",
    "Common Cause": "\"they all share a color\"",
    "Creeping Dread": "comparison over the discard record",
    "Day of Black Sun": "\"those creatures\" + resolve-time X referent",
    "Deadly Tempest": "per-controller \"this way\" tally",
    "Erdwal Illuminator": "\"whenever you investigate\": no INVESTIGATED event",
    "Golgothian Sylex": "\"originally printed in <set>\" (3 cards in all)",
    "Hunting Velociraptor": "prowl granted to a spell class",
    "Jasmine Boreal of the Seven": "spend restriction: creature spells with no abilities",
    "Jin Sakai, Ghost of Tsushima": "intervening-if condition vocabulary",
    "Judith, Carnage Connoisseur": "\"that spell gains <keyword>\"",
    "Keen-Eyed Curator": "card types among cards exiled with ~",
    "Lilah, Undefeated Slickshot": "exile-as-resolves + plot",
    "Mass Diminish": "base P/T over a targeted player's group (BUG-111's shape)",
    "Nazgûl Battle-Mace": "\"unless that player pays 3 life\"",
    "Overwhelming Victory": "excess damage amount",
    "Ozai, the Phoenix King": "mana that stays in the pool",
    "Scythe Specter": "discard record + \"cards discarded this way\"",
    "Sheltering Prayers": "per-affected-player condition",
    "Shilgengar, Sire of Famine": "mass return with a finality counter",
    "Silverquill, the Disputant": "casualty granted to a spell class",
    "Sinister Concierge": "MEC-188's grant_suspend + time counter count, hand-author",
    "Skulking Killer": "target's controller controls no other creatures",
    "Storm, Force of Nature": "\"the next ... spell has <keyword>\"",
    "Summoner's Grimoire": "enters-with rider \"tapped and attacking\"",
    "Superior Spider-Man": "copy exception with base P/T + reflexive exile",
    "Tawnos, the Toymaker": "copy exception adding a type",
    "Viral Spawning": "self flashback from the graveyard",
    "Welcome to . . . // Jurassic Park": "one target-frame row each",
    "Whispering Specter": "poison count as an amount",
    # Wave 6 (2026-12-23) needs, each with its search in the batch report.
    "Brass's Tunnel-Grinder // Tecutlan, the Searing Rift": "back face: 'cast a permanent spell using mana produced by Tecutlan' needs per-permanent mana origin (SPELL_CAST.mana_spent_by_source counts kinds)",
    "Primal Amulet // Primal Wellspring": "back face mana rider 'when that mana is spent to cast an instant or sorcery, copy that spell' (no copy_spell rider kind)",
    "Pyromancer's Goggles": "mana rider 'when that mana is spent to cast a red instant or sorcery, copy that spell' (no copy_spell rider kind)",
    "Selfless Squire": "trigger on damage to you being prevented (no prevention event)",
    "Wand of Wonder": "cast_window_exiled_pool max_casts from the d20 result (int only)",
    "Gwenom, Remorseless": "until-end-of-turn top-library play permission from a resolved trigger (grants are battlefield statics only)",
    "Questing Beast": "target kind 'planeswalker that player controls' (target_frames.py may grow with a justified kind)",
    "Spider-Sense": "target kind 'spell or triggered ability' (target_frames.py may grow with a justified kind)",
    "Silent-Blade Oni": "cast a spell from another player's hand without paying its cost",
    "Vincent Valentine // Galian Beast": "front face MODELED; the queue keeps it open (back face?), re-check before authoring",
    # Wave 7 (2026-12-23) needs.
    "Out of the Tombs": "replacement for a draw from an empty library: return a creature card from your graveyard instead (third sibling of win/counters_instead_of_empty_draw; Living Conundrum shares it)",
    "Doubling Cube": "double each type of unspent mana (no pool-doubling primitive)",
    "Court of Locthwain": "linked-exile play permission spendable with any mana type, plus a monarch-gated free cast from among those cards",
    "The Book of Exalted Deeds": "'can't lose / opponents can't win' granted to a target Angel as its own static (a floating static would outlive it)",
    "Eden, Seat of the Sanctum": "sacrifice restricted to the source in sacrifice_chosen_then; graveyard return excluding the source ('another target permanent card')",
    "Bumi, Unleashed": "attack restriction scoped to one later additional combat phase (only land creatures attack)",
    "See Double": "conditional 'you may choose both' (or_both is unconditional)",
    "Slicer, Hired Muscle // Slicer, High-Speed Antagonist": "convert (More Than Meets the Eye) trigger plus goad/control-swap 'if you do' chain",
    "Rona, Herald of Invasion // Rona, Tolarian Obliterator": "back face: random exile from the damage source controller's hand, then play it free",
    "Edgar, Charmed Groom // Edgar Markov's Coffin": "counter kind 'bloodline' missing: build_counter_vocabulary.py reads only card.oracle_text (back faces missed)",
    "Sower of Discord": "'choose two players' stored on the object, plus a damage-to-one-chosen-player trigger (Bitter Feud, The Brothers' War share it)",
    "Prisoner's Dilemma": "secret simultaneous per-opponent choice",
    "Nicol Bolas, Dragon-God": "has all loyalty abilities of other planeswalkers on the battlefield",
    "Vexing Puzzlebox": "die-roll rider on a mana ability (rules-accurate only as a mana ability)",
    "Victory Chimes": "mana ability where a player of your choice adds {C}",
    "The Master, Multiplied": "'triggered abilities you control can't cause you to sacrifice or exile your tokens' (sacrifice_prohibition is not source-aware; no exile prohibition)",
    "Diluvian Primordial": "one target per opponent (up to one instant or sorcery from each opponent's graveyard), then cast each free",
    "Desecrate Reality": "one target per opponent, plus 'three or more colorless mana spent' (no colorless-spent tally)",
    "Sorcerer Class": "level-gated mana ability whose spend restriction allows paying Class levels; 'that spell deals damage' trigger",
    "Sorin of House Markov // Sorin, Ravenous Neonate": "front face MODELED; back face missing from the test cache, re-check before authoring",
    # Wave 8 (2026-12-23): MEC-205 residue and needs.
    "Academy Researchers": "buildable (MEC-205): put_from_hand_onto_battlefield criteria {type: Aura} + then_effects attach target_kind source, mover created; optional",
    "Danitha, Benalia's Hope": "buildable (MEC-205): search zones graveyard+hand, Aura or Equipment, then_specs attach to source",
    "Iridescent Drake": "buildable (MEC-205): return_from_graveyard any_graveyard_enchantment, creature_filter subtype aura, under_your_control, attach_host source",
    "Holy Avenger": "Aura put from hand attached to the trigger's creature (no trigger_subject attach host)",
    "Liberated Livestock": "per-created-token Aura host (iteration_item) for a put from hand and/or graveyard",
    "Evershrike": "graveyard-activated ability; 'if you don't, exile ~' after a self-return plus an Aura put from hand attached to it",
    "Vault 101: Birthday Party": "optional untargeted attach of a just-entered Equipment to a creature you control (attach_to_creature_you_control is mandatory)",
    "Glimpse of Tomorrow": "mass shuffle-and-reveal: non-Auras enter first, then Auras attached to what entered",
    "Auratouched Mage": "search criterion 'Aura that could enchant <source>' plus 'if still on the battlefield, else hand' branch",
    "Scavenger's Talent": "return_from_graveyard pick path ignores extra_counters (finality counter); sacrifice 'three other nonland permanents' needs excludes_source",
    "Alania, Divergent Storm": "SPELL_CAST 'first instant, first sorcery or first Otter other than ~ this turn' (one predicate, three filters, no double fire)",
    "Unable to Scream": "'can't be turned face up' static (3 cards, different shapes)",
    "Rise and Shine": "overload (RULE 702.96) is not stamped on the cast; permanent 'becomes a 0/0 artifact creature'",
    "The Second Doctor": "per-opponent 'can't attack you during their next turn' (grant_until cant_attack_defender knows only your_next_turn)",
    "Calix, Guided by Fate": "'this or an enchanted creature you control deals combat damage' trigger, once per turn, copy of a chosen nonlegendary enchantment",
    "Noble Heritage": "commanders you own gain an ability where each player chooses, granting protection from that player",
    "Reins of Power": "simultaneous exchange of control of two creature sets (snapshot before the swap)",
    "Mystic Reflection": "one-shot 'next creatures/planeswalkers entering this turn enter as copies' replacement",
    "Solemnity": "static prohibitions on putting counters on players and on artifacts/creatures/enchantments/lands",
    "The Irencrag": "becomes a legendary Equipment named Everflame with equip {3}, +3/+3, losing other abilities",
    "Vesuvan Duplimancy": "SPELL_CAST 'targets only a single artifact or creature you control' plus copy of that target",
    "Karmic Justice": "post-destroy event carrying the destroying spell or ability's controller",
    # Wave 9 (2026-12-23) needs.
    "Tarrian's Journal // The Tomb of Aclazotz": "back face: cast a creature spell from your graveyard this turn; it enters with a finality counter as a Vampire",
    "Cosmic Intervention": "turn-long 'would be put into a graveyard from the battlefield, exile instead' for your permanents, return at next end step",
    "Mirror March": "coin-flip-until-you-lose loop making one hasty token copy per win, exiled at end",
    "Dina's Guidance": "search whose destination (hand or graveyard) is chosen after the find",
    "Aminatou, the Fateshifter": "-6: each player gains control of the next player's nonland permanents (direction chosen, simultaneous, indefinite)",
    "Benthic Anomaly": "token copy with P/T equal to totals of chosen opponents' creatures and a changed type",
    "Foil": "alternative cost 'discard an Island card and another card'",
    "Unstable Amulet": "play permission that ends when another card is exiled with the source",
    "Realmbreaker, the Invasion Tree": "resolution-time pick restricted to the targeted opponent's graveyard (pick has no prior-target context)",
    "Neyith of the Dire Hunt": "'one or more creatures fight or become blocked' needs FIGHTS / BECOMES_BLOCKED batched (RULE 603.2c)",
    "Clockspinning": "choose a counter kind on a permanent or suspended card, then remove or add one",
    "Umbra Mystic": "grant umbra armor to Auras attached to your permanents",
    "Tato Farmer": "graveyard-card target qualifier 'put there from a library this turn' (Captain N'ghathrod shares it)",
    "Captain N'ghathrod": "graveyard-card target qualifier 'put there from their library this turn' (Tato Farmer shares it)",
    "Senu, Keen-Eyed Protector": "triggered ability that functions from exile; enter attacking with a chosen defender",
    "Balor": "modal trigger whose modes must each target a different player",
    "Call the Spirit Dragons": "per-colour iteration choosing a Dragon each; count of distinct Dragons for the win",
    "Knollspine Dragon": "target announced only to feed an amount (damage dealt to that opponent this turn)",
    "Ob Nixilis, Captive Kingpin": "batched LIFE_LOST per opponent equal to exactly 1 (RULE 603.2c)",
    "Guff Rewrites History": "each player shuffles a permanent they control, then reveals until nonland and casts it free",
    # Wave 10 (2026-12-23/24) needs.
    "Chaos Dragon": "each player rolls a d20, compared to the highest, then a per-opponent attack ban",
    "Gilgamesh, Master-at-Arms": "non-targeted 'you may attach one of the just-placed cards to a Samurai you control'",
    "Ancient Adamantoise": "static 'damage isn't removed from ~ during cleanup' (cleanup resets damage_marked)",
    "Yorion, Sky Nomad": "choose any number of your other nonland permanents, exile them, return those cards at the next end step",
    "Sunken Palace": "mana rider 'when you spend this mana, copy that spell or ability' (no copy rider)",
    "Moonlit Meditation": "once-per-turn replacement: create copies of the enchanted permanent instead of tokens",
    "Khârn the Betrayer": "'when you lose control of ~' trigger (no control-change event)",
    "Olórin's Searing Light": "per-opponent exile of a greatest-power creature, then damage equal to its last-known power",
    "Zenos yae Galvus // Shinryu, Transcendent Rival": "chosen-creature memory with a leaves-the-battlefield transform; back face chooses an opponent as it transforms",
    "Grist, Voracious Larva // Grist, the Plague Swarm": "'entered from or cast from your graveyard' check with pay-then-transform; back planeswalker untouched",
    "Faramir, Prince of Ithilien": "delayed trigger on a chosen opponent's next end step; 'did they attack you this turn' (attack records lack the defender)",
    "Ulalek, Fused Atrocity": "copy every spell and other ability you control, each with new targets",
    "Triple Triad": "per-player exile, then a free-play pool narrowed to lesser mana value than your card",
    "Dream Devourer": "grant foretell to hand cards at mana cost minus {2}; 'you foretell a card' event",
    "Sothera, the Supervoid": "each opponent exiles a creature linked to ~; end-step sacrifice that still reads 'exiled with it' (last-known linkage)",
    "Platinum Emperion": "'your life total can't change' (distinct from can't gain / can't lose)",
    "Norman Osborn // Green Goblin": "front face MODELED, card still open: check the back face before authoring",
    # Wave 11 (2026-12-24) needs.
    "Bringer of the Last Gift": "each player sacrifices all other creatures, then returns all creature cards not put there this way",
    "Sorin, Lord of Innistrad": "untargeted 'return each card destroyed this way to the battlefield under your control'",
    "Faerie Artisans": "not attempted in wave 11 (no search yet)",
    "Aang, at the Crossroads // Aang, Destined Savior": "delayed 'transform ~ at the next upkeep' bound to this visit, skipped if already transformed; back face unwritten",
    "Timeline Culler": "warp cast from the graveyard with a life-payment warp cost",
    "Treasure Chest": "search with an optional per-found-card destination (artifact may go to the battlefield, else hand)",
    "Mission Briefing": "choose one graveyard instant/sorcery, then grant a cast permission for it this turn",
    "Tempt with Mayhem": "per-opponent copy control in copy_spell, opponents' copies on the stack first",
    "Xanathar, Guild Kingpin": "play the top card of a chosen opponent's library this turn (look permission) plus 'can't cast spells'",
    "Intellect Devourer": "standing permission to play cards exiled with the source until it leaves, any-colour mana",
}
#: Packages of cards that are not Commander-legal: parked in `DEFERRED.md`, so they have no ticket.
PARKED_PACKAGES = frozenset({PARKED_UN_SETS, PARKED_HORDE, TICKET_SPECIAL_POOL})


#: The last ranked popularity bucket: cards people play, reported apart because they are worked first.
TOP_RANK = popularity.RANK_BUCKETS[-1][0]


def all_packages() -> set[str]:
    """Every package `classify` can assign, parked ones excluded."""
    modifier_packages = {_AXIS_TICKETS.get(axis, TICKET_SMALL_MODIFIERS) for axis in MODIFIER_AXES}
    return (modifier_packages | {TICKET_HEADS, TICKET_REFERENTS, TICKET_SINGLETON_REVIEW, TICKET_REMEASURE}
            | {FAMILY_TICKET_PREFIX + name for name, _ in FAMILY_PATTERNS})


#: Where `slot_inventory.py build` writes the composition-candidate list (one card name per line, `#` comment lines).
DEFAULT_CANDIDATES_PATH = (Path(__file__).resolve().parents[4] / "backend" / "data" / "exports" / "slot-inventory"
                           / "composition_candidates.txt")


def load_candidates(path: Path = DEFAULT_CANDIDATES_PATH) -> frozenset[str]:
    """The composition candidates of the last slot-inventory run (PAR-355); empty when it has not run yet."""
    if not path.is_file():
        return frozenset()
    lines = [line.strip() for line in path.read_text(encoding="utf-8").splitlines()]
    stamped = re.match(r"# parser_version (\d+)", lines[0]) if lines else None
    if stamped and stamped.group(1) != str(PARSER_VERSION):
        print(f"warning: {path.name} was built at parser {stamped.group(1)}, now {PARSER_VERSION}; "
              "rerun `slot_inventory.py build` for current PAR-354 routing", file=sys.stderr)
    return frozenset(line for line in lines if line and not line.startswith("#"))


def owner_of(card: str, candidates: frozenset[str] | set[str] = frozenset()) -> str:
    """The one open ticket that closes `card`: its MEC route in `CARD_OWNERS`, else PAR-353.

    `candidates` is accepted for caller compatibility (PAR-354 retired 2026-12-23; the slot inventory is diagnostic).
    """
    if card in CARD_OWNERS:
        return CARD_OWNERS[card]
    return DEFAULT_OWNER


def owner_table(assignments: list[dict], remeasure: list[str], ranks: dict[str, int] | None,
                candidates: frozenset[str] | set[str] = frozenset()) -> list[str]:
    """Markdown rows: per owning ticket its open cards and how many of them are in the top ranks."""
    cards = {a["card"] for a in assignments} | set(remeasure)
    owned, owned_top = Counter(), Counter()
    for card in cards:
        owner = owner_of(card, candidates)
        owned[owner] += 1
        if (ranks or {}).get(card, TOP_RANK + 1) <= TOP_RANK:
            owned_top[owner] += 1
    lines = ["## Tickets", "",
             "Jede offene Karte hat genau ein Ticket (`owner_of`): ihre MEC-Route in `CARD_OWNERS`, sonst PAR-353 "
             "(PAR-354 eingestellt 2026-12-23; Slot-Inventar ist diagnostisch).", "",
             f"| Ticket | Karten | davon Top {TOP_RANK:,} |", "| --- | ---: | ---: |"]
    lines += [f"| {t} | {owned[t]} | {owned_top[t]} |" for t in sorted(owned)]
    return lines + [f"| Summe | {sum(owned.values())} | {sum(owned_top.values())} |"]


def split_body(row: dict) -> tuple[str, str]:
    """(body, probe prefix) of one fragment row: the effect text behind a trigger or cost head."""
    sentence = row["clause"].lower().strip()
    if row.get("kind"):
        match = _TRIGGER_SPLIT.match(sentence) or _ACTIVATED_SPLIT.match(sentence)
        if match is not None:
            return match.group("body"), "when ~ enters, " if row["kind"] == "trigger" else "{t}: "
    return sentence, ""


def family_of(body: str) -> str | None:
    # The stripped text first; the raw body second, for rows keyed on the prefix itself ("to solve — ").
    for text in (_BODY_PREFIX_RE.sub("", body), body):
        for name, pattern in _FAMILY_RES:
            if pattern.search(text):
                return name
    return None


def _substitute(axis: str, pattern: str, body: str) -> str | None:
    filler = _AXIS_FILLERS.get(axis)
    if axis == "where X is / equal to <amount>":
        filler = _WHERE_X_FILLER if "where x is" in body else _EQUAL_TO_FILLER
    if filler is None:
        return None
    return re.sub(pattern, filler, body, count=1)


def classify(row: dict, probe: CompositionProbe, legal_names: set[str] | None = None,
             parked: dict[str, str] | None = None) -> dict:
    """Axis class, blocking axis, family and owning ticket of one fragment row."""
    out = {"card": row["card"], "clause": row["clause"], "axis_class": None, "axis": None,
           "slot_gap": None, "family": None, "ticket": None, "also": []}
    if row.get("claims_with_previous"):
        out.update(axis_class="BIND", ticket=TICKET_REFERENTS)
        return out
    head_missing = bool(row.get("kind")) and not row.get("head_ok")
    if head_missing and row.get("body_ok"):
        out.update(axis_class="HEAD", ticket=TICKET_HEADS)
        return out
    body, prefix = split_body(row)

    def claims(text: str) -> bool:
        text = text.strip(" ,.") + "."
        # A bare body is also tried as a trigger body: many effect sentences only read in an ability.
        return probe.claims(prefix + text) or (not prefix and probe.claims("when ~ enters, " + text))

    for axis, pattern in MODIFIER_AXES.items():
        if not re.search(pattern, body):
            continue
        shorter = re.sub(pattern, "", body, count=1).strip(" ,.")
        if shorter and shorter != body.strip(" ,.") and claims(shorter):
            substituted = _substitute(axis, pattern, body)
            gap = None if substituted is None else ("vokabel" if claims(substituted) else "slot")
            out.update(axis_class="MOD", axis=axis, slot_gap=gap,
                       ticket=_AXIS_TICKETS.get(axis, TICKET_SMALL_MODIFIERS))
            break
    else:
        for pattern, standin in _REFERENT_STANDINS:
            if re.search(pattern, body) and claims(re.sub(pattern, standin, body)):
                out.update(axis_class="REF", axis=standin, ticket=TICKET_REFERENTS)
                break
        else:
            family = family_of(body)
            if family:
                ticket = FAMILY_TICKET_PREFIX + family
            elif legal_names is not None and row["card"] not in legal_names:
                ticket = (parked or {}).get(row["card"], TICKET_SPECIAL_POOL)
            else:
                ticket = TICKET_SINGLETON_REVIEW
            out.update(axis_class="CORE", family=family, ticket=ticket)
    if head_missing:
        out["also"].append(TICKET_HEADS)
    return out


def assign(rows: list[dict], probe: CompositionProbe, legal_names: set[str] | None = None,
           parked: dict[str, str] | None = None) -> list[dict]:
    """`legal_names` (Commander-legal card names) and `parked` (card name -> parked package)
    are given on a whole-cache scan only; both apply to sentences without a family."""
    return [classify(row, probe, legal_names, parked) for row in rows]


def check_complete(assignments: list[dict], remeasure: list[str], open_cards: int | None) -> list[str]:
    """Problems that break the completeness rule; an empty list means every open card is covered."""
    problems = [f"Satz ohne Ticket: {a['card']}: {a['clause'][:80]}" for a in assignments if not a["ticket"]]
    assigned = {a["card"] for a in assignments} | set(remeasure)
    if open_cards is not None and len(assigned) != open_cards:
        problems.append(f"zugeordnete Karten {len(assigned)} != offene Karten {open_cards}")
    return problems


def package_table(assignments: list[dict], remeasure: list[str], ranks: dict[str, int]) -> list[dict]:
    """Packages ranked by weighted whole-card unlock per effort (PAR-335).

    `only` = cards whose every open sentence is in the package (the unlock
    upper bound); `weight` = sum of their popularity weights
    (`popularity.rank_weight`); `effort` = distinct sentence templates the
    package needs a handler for (at least 1); `score` = weight / effort.
    """
    card_tickets: dict[str, set[str]] = defaultdict(set)
    templates: dict[str, set[str]] = defaultdict(set)
    for a in assignments:
        for ticket in [a["ticket"], *a["also"]]:
            card_tickets[a["card"]].add(ticket)
        templates[a["ticket"]].add(abstract_clause(a["clause"] or ""))
    for name in remeasure:
        card_tickets[name].add(TICKET_REMEASURE)
    only_cards: dict[str, list[str]] = defaultdict(list)
    for name, tickets in card_tickets.items():
        if len(tickets) == 1:
            only_cards[next(iter(tickets))].append(name)
    rows = []
    for ticket in set().union(*card_tickets.values()):
        names = only_cards.get(ticket, [])
        effort = max(len(templates.get(ticket, ())), 1)
        rows.append({"ticket": ticket, "only": len(names), "effort": effort,
                     "weight": popularity.weighted(names, ranks),
                     "score": popularity.package_score(names, ranks, effort),
                     "histogram": popularity.bucket_histogram(names, ranks)})
    rows.sort(key=lambda r: (-r["score"], -r["only"], r["ticket"]))
    return rows


def write_axes(assignments: list[dict], remeasure: list[str], totals: dict, out_dir: Path, stem: str,
               scope: str, ranks: dict[str, int] | None = None,
               candidates: frozenset[str] | set[str] = frozenset()) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    jsonl = out_dir / f"{stem}-zuordnung.jsonl"
    with jsonl.open("w", encoding="utf-8") as fh:
        for a in assignments:
            fh.write(json.dumps(a, ensure_ascii=False) + "\n")
        for name in remeasure:
            fh.write(json.dumps({"card": name, "clause": None, "axis_class": "WRAPPER",
                                 "ticket": TICKET_REMEASURE, "also": []}, ensure_ascii=False) + "\n")

    card_tickets: dict[str, set[str]] = defaultdict(set)
    sentences: Counter = Counter()
    touched: dict[str, set[str]] = defaultdict(set)
    for a in assignments:
        for ticket in [a["ticket"], *a["also"]]:
            card_tickets[a["card"]].add(ticket)
            touched[ticket].add(a["card"])
        sentences[a["ticket"]] += 1
    for name in remeasure:
        card_tickets[name].add(TICKET_REMEASURE)
        touched[TICKET_REMEASURE].add(name)
    only = Counter(next(iter(t)) for t in card_tickets.values() if len(t) == 1)
    pairs = Counter(tuple(sorted(t)) for t in card_tickets.values() if len(t) == 2)

    owners = owner_table(assignments, remeasure, ranks, candidates)
    lines = [f"# Achsen und Ticket-Zuordnung — {stem} ({scope})", "",
             f"Pool {totals.get('pool')} | abgedeckt {totals.get('covered')} | permanent ausgeschlossen "
             f"{totals.get('never_supported')} | offen {totals.get('open')}. Zugeordnet: "
             f"{len(card_tickets)} Karten, {len(assignments)} Sätze.", "",
             "`nur` = Karten, deren sämtliche offenen Sätze in diesem Paket liegen (Obergrenze der "
             "Freischaltung). `berührt` zählt auch Karten, die weitere Pakete brauchen.", "",
             *owners, "", "## Pakete", "", "| Paket | Sätze | berührt | nur |", "| --- | ---: | ---: | ---: |"]
    for ticket in sorted(touched, key=lambda t: (-only[t], t)):
        lines.append(f"| {ticket} | {sentences[ticket]} | {len(touched[ticket])} | {only[ticket]} |")

    if ranks is not None:
        labels = popularity.BUCKET_LABELS
        card_names = set(card_tickets)
        lines += ["", "## Beliebtheit (EDHREC-Rang, PAR-335)", "",
                  "Gewicht je Karte nach Rang-Bucket (`backend/scripts/popularity.py`): "
                  + ", ".join(f"{label} = {w:g}" for (_, label, w) in popularity.RANK_BUCKETS)
                  + f", {popularity.REST_LABEL} = {popularity.REST_WEIGHT:g}, "
                  f"{popularity.UNRANKED_LABEL} = {popularity.UNRANKED_WEIGHT:g}. "
                  "`Aufwand` = distinkte Satz-Templates des Pakets; `Score` = Gewicht der `nur`-Karten / Aufwand.", "",
                  f"Alle offenen Karten: {popularity.format_histogram(card_names, ranks)}", "",
                  "| Paket | Score | Gewicht | Aufwand | nur | " + " | ".join(labels) + " |",
                  "| --- | ---: | ---: | ---: | ---: | " + " | ".join("---:" for _ in labels) + " |"]
        for row in package_table(assignments, remeasure, ranks):
            lines.append(f"| {row['ticket']} | {row['score']:.1f} | {row['weight']:.1f} | {row['effort']} | "
                         f"{row['only']} | " + " | ".join(str(row["histogram"][label]) for label in labels) + " |")
    by_class = Counter(a["axis_class"] for a in assignments)
    lines += ["", "## Klassen (Sätze)", ""] + [f"- {n} — {cls}" for cls, n in by_class.most_common()]

    mod = defaultdict(Counter)
    for a in assignments:
        if a["axis_class"] == "MOD":
            mod[a["axis"]][a["slot_gap"] or "ungeprüft"] += 1
    lines += ["", "## MOD-Achsen: Vokabel fehlt oder Slot fehlt", "",
              "| Achse | Sätze | Vokabel | Slot | ungeprüft |", "| --- | ---: | ---: | ---: | ---: |"]
    for axis, gaps in sorted(mod.items(), key=lambda kv: -sum(kv[1].values())):
        lines.append(f"| {axis} | {sum(gaps.values())} | {gaps['vokabel']} | {gaps['slot']} | {gaps['ungeprüft']} |")

    lines += ["", "## Häufigste Paket-Paare (Karten, die genau zwei Pakete brauchen)", ""]
    lines += [f"- {n} — {a} + {b}" for (a, b), n in pairs.most_common(25)]

    review = [a for a in assignments if a["ticket"] == TICKET_SINGLETON_REVIEW]
    lines += ["", f"## Ohne Familienmuster ({len(review)} Sätze, Beispiele)", ""]
    lines += [f"- {a['card']}: {a['clause'][:140]}" for a in review[:40]]
    md = out_dir / f"{stem}-achsen.md"
    md.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return jsonl, md
