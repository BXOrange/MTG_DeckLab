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
unlock, never proof. READ-ONLY, like the rest of this skill.
"""

from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from pathlib import Path

from mtg_analyzer.parser.oracle import abstract_clause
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

#: Package -> the one open `BACKLOG.md` ticket that carries it (re-cut of 2026-12-16). Goal: every Commander-legal card
#: covered, so no package may be without an owner. `tests/test_par_package_owners.py` fails when a package has no owner
#: or an owner is no longer open; on closing a ticket, give its packages to another one or delete the emptied package.
PACKAGE_OWNERS: dict[str, str] = {
    FAMILY_TICKET_PREFIX + "Kostenmodifikatoren und Zusatzkosten": "PAR-345",
    FAMILY_TICKET_PREFIX + "Optionale Zahlung (you may pay/if you do)": "PAR-345",
    TICKET_AMOUNTS: "PAR-340",
    TICKET_REFERENTS: "PAR-340",
    FAMILY_TICKET_PREFIX + "Zähl- und Prozessanweisungen": "PAR-340",
    TICKET_CONDITIONS: "PAR-341",
    FAMILY_TICKET_PREFIX + "Ersatzeffekte (would/instead)": "PAR-341",
    FAMILY_TICKET_PREFIX + "Bedingte Anweisungen (if/otherwise/when)": "PAR-341",
    FAMILY_TICKET_PREFIX + "Statische Dauereffekte (as long as/has/gets)": "PAR-353",  # PAR-342 closed: new cards are hand-authored
    FAMILY_TICKET_PREFIX + "P/T und Keyword-Vergabe": "PAR-353",  # PAR-342 closed: new cards are hand-authored
    FAMILY_TICKET_PREFIX + "Charakteristik (ist/wird/Basis-P/T)": "PAR-353",  # PAR-342 closed: new cards are hand-authored
    FAMILY_TICKET_PREFIX + "Textänderung": "MEC-189",  # PAR-342 closed: chosen-word text changes
    TICKET_FILTERS: "PAR-343",
    FAMILY_TICKET_PREFIX + "Opfern/Zerstören": "PAR-343",
    FAMILY_TICKET_PREFIX + "Einschränkungen (can't/must/only)": "PAR-344",
    FAMILY_TICKET_PREFIX + "Kampf": "PAR-344",
    FAMILY_TICKET_PREFIX + "Tappen/Enttappen": "PAR-344",
    FAMILY_TICKET_PREFIX + "Zug und Phase": "PAR-344",
    FAMILY_TICKET_PREFIX + "Phasing": "PAR-344",
    FAMILY_TICKET_PREFIX + "Zauber-Erlaubnis und Alternativkosten": "PAR-345",
    FAMILY_TICKET_PREFIX + "Exil und Bezug auf exilierte Karten": "PAR-345",
    FAMILY_TICKET_PREFIX + "Mana und Energie": "PAR-346",
    FAMILY_TICKET_PREFIX + "Spielerbezogene Aktionen": "PAR-347",
    FAMILY_TICKET_PREFIX + "Wahl (choose/vote/random/benennen)": "PAR-347",
    FAMILY_TICKET_PREFIX + "Bibliothek (ansehen/aufdecken/suchen/millen)": "PAR-348",
    FAMILY_TICKET_PREFIX + "Friedhof (zurückbringen/reanimieren)": "PAR-348",
    FAMILY_TICKET_PREFIX + "Zonenwechsel (return/put)": "PAR-348",
    FAMILY_TICKET_PREFIX + "Ziehen/Abwerfen": "PAR-348",
    TICKET_HEADS: "PAR-349",
    FAMILY_TICKET_PREFIX + "As-enters und Enters-with": "PAR-349",
    FAMILY_TICKET_PREFIX + "Face-down/Transform": "PAR-349",
    FAMILY_TICKET_PREFIX + "Spielsteine": "PAR-350",
    FAMILY_TICKET_PREFIX + "Marken": "PAR-350",
    FAMILY_TICKET_PREFIX + "Kopie": "PAR-350",
    FAMILY_TICKET_PREFIX + "Anlegen (Aura/Ausrüstung)": "PAR-350",
    FAMILY_TICKET_PREFIX + "Kontrolle und Tausch": "PAR-350",
    FAMILY_TICKET_PREFIX + "Schaden": "PAR-351",
    FAMILY_TICKET_PREFIX + "Leben": "PAR-351",
    FAMILY_TICKET_PREFIX + "Stapel: Neutralisieren und Ziele ändern": "PAR-352",
    FAMILY_TICKET_PREFIX + "Würfel und Münze": "PAR-352",
    FAMILY_TICKET_PREFIX + "Keyword-Aktionen (investigate/discover/goad …)": "PAR-352",
    FAMILY_TICKET_PREFIX + "Spielausgang und Sonderregeln": "PAR-352",
    FAMILY_TICKET_PREFIX + "Tabellen- und Variantenzeilen": "PAR-352",
    FAMILY_TICKET_PREFIX + "Normalisierungs-Artefakte (Kartenname/Satzgrenze)": "PAR-352",
    TICKET_SMALL_MODIFIERS: "PAR-352",
    TICKET_REMEASURE: "PAR-352",
    TICKET_SINGLETON_REVIEW: "PAR-353",
}
#: Card -> the open ticket that closes it, overriding its packages' owners. For cards a family ticket verified it cannot
#: close itself (PAR-342 residue triage, 2026-12-21): the missing piece is named in another open ticket's text, or is a
#: missing engine mechanism confirmed by grep and `engine_bench.py primitives` and filed as its own MEC ticket. Every
#: value must be an open ticket (`tests/test_par_package_owners.py`); drop the entry once the card is covered.
CARD_OWNERS: dict[str, str] = {
    # Named in another family ticket's text.
    "Ozai, the Phoenix King": "PAR-346",                 # mana that stays in the pool
    "Deadly Tempest": "PAR-340",                         # per-controller "this way" tally
    "Day of Black Sun": "PAR-340",                       # "those creatures" + resolve-time X referent
    "Jin Sakai, Ghost of Tsushima": "PAR-341",           # intervening-if condition vocabulary
    "Change of Plans": "PAR-344",                        # phasing a chosen subset
    "Hunting Velociraptor": "PAR-345",                   # prowl granted to a spell class
    "Silverquill, the Disputant": "PAR-345",             # casualty granted to a spell class
    "Storm, Force of Nature": "PAR-345",                 # "the next ... spell has <keyword>"
    "Judith, Carnage Connoisseur": "PAR-345",            # "that spell gains <keyword>"
    "Bloodlord of Vaasgoth": "PAR-345",                  # "it gains bloodthirst" on the cast spell
    "Nazgûl Battle-Mace": "PAR-347",                     # "unless that player pays 3 life"
    "Shilgengar, Sire of Famine": "PAR-348",             # mass return with a finality counter
    "Summoner's Grimoire": "PAR-349",                    # enters-with rider "tapped and attacking"
    "Superior Spider-Man": "PAR-350",                    # copy exception with base P/T + reflexive exile
    "Tawnos, the Toymaker": "PAR-350",                   # copy exception adding a type
    "Overwhelming Victory": "PAR-351",                   # excess damage amount
    # Single-card shapes: hand-authoring queue.
    "Erdwal Illuminator": "PAR-353",                     # "whenever you investigate": no INVESTIGATED event
    "Archon of Coronation": "PAR-353",                   # "damage doesn't cause you to lose life"
    "Akroma, Vision of Ixidor": "PAR-353",               # +1/+1 per listed keyword
    # `grant_until` cannot follow a targeted player's group (same root cause as BUG-111).
    "Ego Erasure": "BUG-111",
    "Mass Diminish": "BUG-111",
    # Missing engine mechanisms, one MEC ticket each.
    "Suspend": "MEC-188", "Jhoira of the Ghitu": "MEC-188", "Doom's Time Platform": "MEC-188",
    "New Blood": "MEC-189", "Sleight of Mind": "MEC-189", "Mind Bend": "MEC-189", "Trait Doctoring": "MEC-189",
    "Glamerdye": "MEC-189", "Crystal Spray": "MEC-189", "Alter Reality": "MEC-189", "Magical Hack": "MEC-189",
    "Spectral Shift": "MEC-189", "Whim of Volrath": "MEC-189",
    "Shay Cormac": "MEC-190", "Minthara, Merciless Soul": "MEC-190",
    "Displaced Dinosaurs": "MEC-191", "Barbara Wright": "MEC-191",
    "Painter's Servant": "MEC-192",
    "The Stasis Coffin": "MEC-193",
    # Second triage wave (milestones 8-9, hand-authoring batches A-B).
    "Angelic Aberration": "PAR-340",                     # "any number" sacrifice -> "that many"
    "Scythe Specter": "PAR-340",                         # discard record + "cards discarded this way"
    "Creeping Dread": "PAR-340",                         # comparison over the discard record
    "Whispering Specter": "PAR-340",                     # poison count as an amount
    "Skulking Killer": "PAR-341",                        # target's controller controls no other creatures
    "Common Cause": "PAR-341",                           # "they all share a color"
    "Sheltering Prayers": "PAR-341",                     # per-affected-player condition
    "Keen-Eyed Curator": "PAR-345",                      # card types among cards exiled with ~
    "Viral Spawning": "PAR-345",                         # self flashback from the graveyard
    "Lilah, Undefeated Slickshot": "PAR-345",            # exile-as-resolves + plot
    "Ersatz Gnomes": "MEC-192",                          # recolour a spell on the stack
    "The Valeyard": "MEC-194", "Ballot Broker": "MEC-194", "Grudge Keeper": "MEC-194",
    "Glittering Frost": "MEC-195", "Thermal Flux": "MEC-195", "Arcum's Weathervane": "MEC-195",
    "Rootpath Purifier": "MEC-195",
    "Skittish Valesk": "MEC-196",
    "Golgothian Sylex": "PAR-353",                       # "originally printed in <set>" (3 cards in all)
    "Sanctum Lurker": "PAR-353", "Archelos, Lagoon Mystic": "PAR-353", "Skullbriar, the Walking Grave": "PAR-353",
    "Me, the Immortal": "PAR-353", "Lena, Selfless Champion": "PAR-353", "Winter, Misanthropic Guide": "PAR-353",
    "Bloodbraid Marauder": "PAR-353", "Volrath's Shapeshifter": "PAR-353", "The Muckslinger Gang": "PAR-353",
    "Silumgar Scavenger": "PAR-353", "War Historian": "PAR-353", "Ruric Thar, Magecrusher": "PAR-353",
    "Weeping Angel": "PAR-353", "Enduring Angel // Angelic Enforcer": "PAR-353",
    "Wonder Man, Hollywood Hero": "PAR-353", "Johan": "PAR-353", "Dimensional Breach": "PAR-353",
    "Ghostly Flame": "PAR-353", "Foraging Wickermaw": "PAR-353", "Serene Sleuth": "PAR-353",
    "Otherworldly Escort": "PAR-353", "Cephalid Snitch": "PAR-353",
    "Azure Beastbinder": "PAR-353", "Welcome to . . . // Jurassic Park": "PAR-353",  # one target-frame row each
    # Third triage wave (v1216): the rest of PAR-342 that it cannot close itself.
    "Peter Parker // Amazing Spider-Man": "PAR-345", "Crackling Spellslinger": "PAR-345",
    "Anhelo, the Painter": "PAR-345", "Dark Apostle": "PAR-345", "Raiding Schemes": "PAR-345",
    "Wort, the Raidmother": "PAR-345", "Ashad, the Lone Cyberman": "PAR-345", "Sloppity Bilepiper": "PAR-345",
    "Smoldering Stagecoach": "PAR-345", "Rassilon, the War President": "PAR-345",
    "Don & Raph, Hard Science": "PAR-345", "Threefold Signal": "PAR-345", "The Cloning of Shredder": "PAR-345",
    "Muraganda Petroglyphs": "MEC-197", "Toxicrene": "MEC-197", "Blood Sun": "MEC-197", "Lithoform Blight": "MEC-197",
    "Yixlid Jailer": "MEC-197",
    "Hammerheim": "MEC-198", "Magnigoth Treefolk": "MEC-198", "Excavator": "MEC-198",
    "Sinister Concierge": "MEC-188",
    "Melting": "MEC-195",
    "Tesak, Judith's Hellhound": "MEC-191",
    "Donal, Herald of Wings": "PAR-350", "Mishra, Eminent One": "PAR-350", "Absorbing Man": "PAR-350",
    "Ludevic, Necrogenius // Olag, Ludevic's Hubris": "PAR-350", "Giant Inheritance": "PAR-350",
    "Nettlevine Blight": "PAR-350", "Fractured Loyalty": "PAR-350",
    "Archon of the Wild Rose": "PAR-343", "Favor of the Mighty": "PAR-343", "Stone Giant": "PAR-343",
    "Crown of Fury": "PAR-343", "Crown of Vigor": "PAR-343", "Crown of Suspicion": "PAR-343",
    "Meatsqueak, Hoard Lord": "PAR-340", "Aspect of Wolf": "PAR-340", "Balance of Power": "PAR-340",
    "Errantry": "PAR-344",
    "Bombur, Gentle Dreamer": "PAR-341", "Heroic Defiance": "PAR-341",
    "Dormant Grove // Gnarled Grovestrider": "PAR-349", "Nick Fury, Spymaster": "PAR-349",
    "Veteran's Voice": "PAR-349", "Flowerfoot Swordmaster": "PAR-349",
    "Arni Brokenbrow": "PAR-352", "Dwarven Lightsmith": "PAR-352", "Meddle": "PAR-352", "Quicksilver Dragon": "PAR-352",
    "Symbiote Spider-Man": "PAR-353", "Candlekeep Inspiration": "PAR-353", "Hand of Vecna": "PAR-353",
    "Exchange of Words": "PAR-353", "Embiggen": "PAR-353", "Fungus Sliver": "PAR-353", "Vampiric Sliver": "PAR-353",
    "Ms. Marvel, Kamala Khan": "PAR-353", "Ekthi, Contaminator Priest": "PAR-353",
    "Jurin, Leading the Charge": "PAR-353", "Walker of the Wastes": "PAR-353", "Sensei Golden-Tail": "PAR-353",
    "Titania's Song": "PAR-353", "Spark Rupture": "PAR-353", "Blue Dragon": "PAR-353",
    "Monoist Circuit-Feeder": "PAR-353", "Gleam of Authority": "PAR-353", "Kodama of the Center Tree": "PAR-353",
    "Adamaro, First to Desire": "PAR-353", "Blood Lust": "PAR-353", "Circle of the Moon Druid": "PAR-353",
    "Spy Kit": "PAR-353", "Hankyu": "PAR-353", "Rakdos Riteknife": "PAR-353", "Slab Hammer": "PAR-353",
    "Icatian Skirmishers": "PAR-353", "Samite Elder": "PAR-353", "Scalpelexis": "PAR-353", "Halfdane": "PAR-353",
    "Stromgald Spy": "PAR-353", "Joint Assault": "PAR-353", "Paroxysm": "PAR-353", "Cycle of Life": "PAR-353",
    "Kellan, Planar Trailblazer": "PAR-353", "The Bears of Littjara": "PAR-353", "Custody Battle": "PAR-353",
    "Withercrown": "PAR-353", "Eon Frolicker": "PAR-353",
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


def closing_ticket(packages: set[str]) -> str | None:
    """The one ticket that finishes a card: the last to be worked of the owners its open sentences need.

    Tickets are numbered in working order, so the highest owner is where the card's last gap closes."""
    owners = {PACKAGE_OWNERS[package] for package in packages if package in PACKAGE_OWNERS}
    return max(owners, default=None)


def owner_table(assignments: list[dict], remeasure: list[str], ranks: dict[str, int] | None) -> list[str]:
    """Markdown rows: per ticket its cards, split by "closes the card" and "only this ticket is needed"."""
    card_packages: dict[str, set[str]] = defaultdict(set)
    for a in assignments:
        card_packages[a["card"]] |= {a["ticket"], *a["also"]}
    for name in remeasure:
        card_packages[name].add(TICKET_REMEASURE)
    touched, closes, only = Counter(), Counter(), Counter()
    closes_top: Counter = Counter()
    for card, packages in card_packages.items():
        owners = {PACKAGE_OWNERS[package] for package in packages if package in PACKAGE_OWNERS}
        if card in CARD_OWNERS:
            owners = {CARD_OWNERS[card]}
        touched.update(owners)
        last = CARD_OWNERS.get(card) or closing_ticket(packages)
        if last is None:
            continue
        closes[last] += 1
        if (ranks or {}).get(card, TOP_RANK + 1) <= TOP_RANK:
            closes_top[last] += 1
        if len(owners) == 1:
            only[last] += 1
    lines = ["## Tickets", "",
             "Jede offene Karte hat genau ein abschließendes Ticket (`schließt ab`): das letzte der Tickets, die ihre "
             "Sätze brauchen. `nur` = Karten, die kein anderes Ticket brauchen.", "",
             f"| Ticket | berührt | schließt ab | davon Top {TOP_RANK:,} | nur |",
             "| --- | ---: | ---: | ---: | ---: |"]
    lines += [f"| {t} | {touched[t]} | {closes[t]} | {closes_top[t]} | {only[t]} |" for t in sorted(touched)]
    return lines + [f"| Summe | | {sum(closes.values())} | {sum(closes_top.values())} | |"]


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
               scope: str, ranks: dict[str, int] | None = None) -> tuple[Path, Path]:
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

    owners = owner_table(assignments, remeasure, ranks)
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
