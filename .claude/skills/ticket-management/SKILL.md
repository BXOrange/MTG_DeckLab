---
name: ticket-management
description: Create, refine, start, resume, park, and close project tickets while keeping BACKLOG.md, workingOn.md, DEFERRED.md, and Done_* documentation consistent.
---

# Ticket management

Use this skill for ticket lifecycle and implementation-state documentation.
It organizes work; it does not implement a ticket unless the user also asks
for implementation.

## Sources of truth

Read `AGENTS.md`, `CLAUDE.md`, and the relevant implementation-state files
before editing. `BACKLOG.md` is the active, cross-project queue;
`workingOn.md` is resumable state for work in progress; `DEFERRED.md` holds
parked work and permanent non-goals; `Done_Backend.md` and `Done_Frontend.md`
are durable, topic-organized worklogs. Follow `docs/README.md` if the request
touches another state document.

## Workflow

1. Classify the request: create/refine a ticket, start/resume it, record
   partial progress, park/promote it, or close it. Check all relevant state
   files for an existing ticket before creating or moving anything.
2. Keep IDs stable. Before assigning one, inspect the relevant prefix in
   `BACKLOG.md`, `DEFERRED.md`, and `Done_*.md`; do not trust a stale "next
   ID" note without checking. Use the existing category prefixes in
   `BACKLOG.md`. Never reuse a retired ID for a different subject.
3. For a new ticket, confirm it is distinct from open, deferred, and shipped
   work. Write only a concise title and actionable open scope in the
   appropriate `BACKLOG.md` category. Do not add progress, history, or
   residue there. Record dependencies or blockers only when verified.
4. On starting work, first resume the ticket's existing `workingOn.md` block
   from its exact **Next step**. If none exists, create one from that file's
   template. Keep one block per active ticket, do not edit another ticket's
   block, and update it at meaningful milestones with tested work, next
   action, decisions, evidence, and remaining residue.
5. If work is partial, keep the ticket in `BACKLOG.md` as a terse open point;
   put exact remaining scope and next action in its `workingOn.md` block.
   Do not call it done while residue remains.
6. To park unscheduled work, move its full open write-up from `BACKLOG.md`
   into the appropriate part of `DEFERRED.md`, preserving its ID. Promote
   it by moving it back to the matching backlog category. Permanent
   non-goals belong in `DEFERRED.md`, not the backlog.
7. To close a ticket, verify its scope and residue are complete. Remove it
   from `BACKLOG.md` or `DEFERRED.md`, delete its whole `workingOn.md` block,
   and file the concise "what shipped and why" narrative under the matching
   existing subsystem entry in `Done_Backend.md` or `Done_Frontend.md`.
   Extend a related entry instead of duplicating it or appending a
   chronological log.
8. When shipped work adds a reusable capability or primitive, check whether
   it closes or narrows other open tickets and update those tickets in the
   same pass. A repeatedly deferred ticket must not silently roll over;
   verify its remaining scope and make its next disposition explicit,
   following the relevant domain skill for any sanctioned stopgap.

## Priority directive and metamodel rules

- A **priority directive** at the top of `BACKLOG.md` is an explicit owner
  reprioritization. While it exists, its work order and its paused list
  override every other ranking: paused tickets are neither started nor
  resumed past their next green milestone. Only the owner edits or extends
  it. Remove it when its stated exit condition holds, and record the removal
  in the closing ticket's `Done_*.md` entry.
- When closing a parser, engine or catalogue ticket, its `Done_*.md` entry
  names every new effect type, param key and target kind with its reason, and
  the model counts against the baseline in
  [14_PARSER_GRAMMAR_DESIGN.md §9](../../../docs/concepts/14_PARSER_GRAMMAR_DESIGN.md#9-standing-metamodel-rules).
- Every open Commander-legal card has exactly one closing ticket, `owner_of` in
  `.claude/skills/find-fragments/scripts/fragment_axes.py`: a `CARD_OWNERS` MEC route, else **PAR-353**
  (authoring; PAR-354 retired 2026-12-23). Rules: PAR section of `BACKLOG.md`. A MEC ticket that
  blocks cards adds them to `CARD_OWNERS` when filed and removes them when it closes; it never closes while
  a routed card is still open. Do not file new per-family PAR tickets for parser gaps (parser is frozen except
  for correctness bugs or verified ≥ 10–15 card shared gaps): everything else goes to PAR-353.

## Guardrails

- Treat current code and tests as authoritative; do not mark work done based
  only on a plan, claim, or stale ticket text.
- Before recording a blocker as "needs a new primitive", check existing
  code and Done entries for equivalent work. When a primitive lands, check
  whether it closes or narrows other open tickets.
- For parser tickets, use the `extend-parser` workflow and measure scope;
  for card-specific authoring, route to `hand-author-card`. Keep their
  technical instructions in those skills rather than copying them here.
- Ask the user when scope, ticket identity, category, or scheduling is
  materially ambiguous. Do not invent acceptance criteria or silently
  reprioritize unrelated work.
- Do not commit unless asked. Report the ticket ID and the state files
  changed.
