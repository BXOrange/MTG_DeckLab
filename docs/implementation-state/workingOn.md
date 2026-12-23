# Working on — resumable state of the ticket in progress

**The working memory for a ticket that is being built right now.** It exists so that a
new session — after the prompt cache expired, a crash, an update, a context compaction —
continues exactly where the last one stopped instead of re-deriving the state from the
code, the git log and the backlog.

Rules:

- **Read this file first** when you start or resume work on any ticket. If your ticket has
  a block below, continue from its *Next step*; do not re-evaluate what it records as done.
- **One block per ticket in progress**, headed `## <TICKET-ID> · <title>`. Several sessions
  may share this working tree, so never edit another ticket's block.
- **A partly done ticket's residue lives here, not in `BACKLOG.md`.** When a run ends with
  part of the ticket still open, keep its block and record under *Residue* exactly what is
  left (card clusters, blockers, which cards each needs) plus the *Next step*; `BACKLOG.md`
  keeps only the ticket's terse open point (id, title, one-clause scope).
- **Update the block at every milestone**, not only at the end: after a sub-step is built
  and tested, after a decision, before a long-running command (full test tier, coverage
  run), before a commit. Write it so a reader with *no* conversation context can act on it.
- Keep it terse and current — replace stale lines instead of appending. Keep only
  the current resumable state; session logs belong in unversioned temporary files.
- **Commit every iteration** (each green milestone: sub-step built + tested), not only at
  ticket close; update the block first so the commit carries the current state. Stage only
  your own files (see the shared-tree note in memory), never `git stash`.
- **On closing the ticket, delete its whole block.** Durable results for shared
  engine/parser features belong in `Done_Backend.md` / `Done_Frontend.md`;
  individually modeled cards stay documented in their implementations and tests,
  not in `Done_Backend.md`. A ticket is closed only once its residue is done too.
  With no ticket in progress this file is just this header and the empty template
  — no ticket id, no log.

Block template (do not change this, copy below the line, fill in there):

```markdown
## <TICKET-ID> · <title>

- **Started / last update:** <YYYY-MM-DD> / <YYYY-MM-DD HH:MM>
- **Goal of this run:** <which part of the ticket this run closes>
- **Done:** <bullets — what is finished, with file/test names>
- **In progress:** <current unfinished implementation>
- **Next step:** <the exact next action a fresh session takes>
- **Decisions:** <choices made and why, so they aren't re-litigated>
- **Baselines / artefacts:** <snapshot paths, measured numbers, PARSER_VERSION>
- **Known failures:** <red tests and whether they are ours or pre-existing>
- **Residue:** <what is still open once a run ends part-done — clusters, blockers, cards>
```

## PAR-355 · Slot inventory, cluster work queue and parallel pool parse

- **Started / last update:** 2026-12-22 / 2026-12-24
- **Goal of this run:** slot inventory + cluster-first queue, parallel pool parse with identical results.
- **Done:** all built and in use: `slot_inventory.py` (`build`, `queue PAR-353 --phases [--size N] [--batch N] [--json]`, Phases A/B/C), `parallel_pool.ordered_map` in `parser_probe.py`, `coverage_report.py`, `find_fragments.py`, `fragment_axes.load_candidates` (serial and parallel outputs byte-identical; suite parses serially via `MTG_PARSE_JOBS=1`).
- **In progress:** —
- **Next step:** re-time `find_fragments`, `slot_inventory build` and `coverage_report --commander-legal-only --no-db` on a quiet host, then close.
- **Decisions:** the inventory is diagnostic (finds shared gaps, groups Phase B batches), not an owner split; all non-MEC open cards route to PAR-353.
- **Baselines / artefacts:** idle host, wave 1: `parser_probe snapshot` 36 s (serial 207 s). Outputs in `backend/data/exports/slot-inventory/` (Git-ignored).
- **Known failures:** —
- **Residue:** the quiet-host re-timing only.

## PAR-353 · Authoring track (single decoupled queue)

- **Started / last update:** 2026-12-22 / 2026-12-24
- **Goal of this run:** work the open Commander-legal pool in Phases A → B → C; each card through `accept_authored.py`, tests in `tests/test_par353_batch_<n>.py`, shards under `game/card_catalogue_data/`.
- **Done:** batches 1–22 merged (waves 2–10). Running count: 269 cards authored by the track (plus MEC-205's 4); the cards are recorded in their shards and batch tests.
- **In progress:** wave 11 (2026-12-24), inventory rebuilt (4,216 open; Phase A 16, B 4,023, C 177): batch 23 = Bringer of the Last Gift; Mandate of Abaddon; Kruphix, God of Horizons; Faerie Artisans; Aang, at the Crossroads // Aang, Destined Savior; Sorin, Lord of Innistrad; Ensnaring Bridge; Mission Briefing; Timeline Culler; Brought Back; Tempt with Mayhem; Treasure Chest; Izzet Generatorium; Cryptolith Fragment // Aurora of Emrakul; Contest of Claws; Elspeth Tirel (last of Phase A); batch 24 = What Must Be Done; Cackling Slasher; Gravetiller Wurm; Heir of the Ancient Fang; Blacksnag Buzzard; Frontier Mastodon; Festerhide Boar; Somberwald Spider; Myr Welder; Rex, Cyber-Hound; Dark Impostor; Territory Forge; Sharkey, Tyrant of the Shire; Patchwork Crawler (Phase B cluster: enters with counters on a creature-condition; all activated abilities); batch 25 = Vindictive Lich; Donnie & April, Adorkable Duo; Splinter & Leo, Father & Son; Mikey & Mona, Mutant Sitters; Casey & Raph, Hotheads; Oath of Nissa; Xanathar, Guild Kingpin; Intellect Devourer; Case File Auditor; Dispelling Exhale; Piercing Exhale; Osseous Exhale; Hyperion's Atomic Vision (Phase B cluster: each mode targets a different player; spend as though; beheld).
- **Next step:** merge batches 23–25 (`git merge --no-ff`), regenerate frames/EFFECT_TYPES/lock if params changed, one `-q` suite run, record results and new `needs:` in `GAP_NOTES`; wave 12 measures (`coverage_report.py --commander-legal-only --no-db`, slot inventory). From then on Phase B cluster batches (`slot_inventory.py queue PAR-353 --phases --size 20 --batch 1..3`), then Phase C.
- **Decisions:** parser frozen except narrow justified changes; the lane never waits on MEC/tooling; pure spec-data batches skip the suite and frames regen; every `needs:` cites its search and goes to `GAP_NOTES` (or a new MEC ticket once ≥ 5 cards share a mechanism); worker branches merge with `--no-ff`; when `needs:` exceed ¼ of attempted cards over three waves, run one author fewer and one MEC worker more.
- **Baselines / artefacts:** last measure (wave 9 start, parser 1222): pool 32,643, covered 28,180 (86.3 %), never-supported 168, open 4,295. Wave 11 inventory: 4,216 open. Recent rates: wave 9 36/56 authored (64 %), wave 10 43/59 (73 %); ≈ 45 min wall per wave; the 5-hour usage limit, not worker count, bounds throughput (about two waves per window). Last suite: `-q` at `379c73cd`, 32,181 passed, 0 red.
- **Known failures:** `tests/services/test_dynamic_analysis.py::TestDynamicAnalysisJobs::test_worker_pool_bounds_concurrent_jobs` flakes under suite load (passes alone).
- **Residue:** single-card `needs:` (waves 2–10) are listed with their mechanism in `GAP_NOTES` (`.claude/skills/find-fragments/scripts/fragment_axes.py`) and sit in Phase C of the queue.
