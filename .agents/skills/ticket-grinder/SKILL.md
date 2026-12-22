---
name: ticket-grinder
description: Run the autonomous backlog ticket loop with delegated workers and independent verification. Use when the user requests the ticket-grinder workflow.
---

# ticket-grinder

Read repository `AGENTS.md`, `CLAUDE.md` and the canonical workflow in
[.claude/agents/ticket-grinder.md](../../../.claude/agents/ticket-grinder.md).
Follow its scope, state ownership, verification and stop conditions.
Resolve project paths from the repository root and use `.agents/skills/`
for the project skills it names. Do not start ticket work while installing
or editing this skill.

## Codex adaptation

Run in the main agent. Translate Claude's Agent tool / subagent_type ticket-worker
and card-author into the available Codex subagent tool, instructing each worker to
read `.agents/skills/ticket-worker/SKILL.md` or `.agents/skills/card-author/SKILL.md`.
Supply ticket ID, backlog text and workingOn.md block (a card-author also its batch
id and cards). This workflow explicitly requests delegation; parallel workers must
touch disjoint files, in separate worktrees where available. If delegation tools are
unavailable, report the limitation before starting the loop.

Claude's `/loop` and `ScheduleWakeup` have no Codex equivalent: run one wave at a
time as the canonical workflow describes, and stop after a stop condition or the
wave limit it names for runs without `/loop`.

Ignore Claude's model metadata and CLI invocation; inherit the current Codex
model and effort unless the user requests otherwise. Invoke with `$ticket-grinder`.

Commit and push only when authorized by the user for this run, per CLAUDE.md.
A request to implement tickets alone does not grant that authorization. Without
it, finish and verify the first eligible ticket, report the reviewable result. Respect sandbox and approval requirements.
