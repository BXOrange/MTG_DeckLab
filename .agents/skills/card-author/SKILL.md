---
name: card-author
description: Hand-author one assigned batch of open Commander-legal cards (PAR-353 decoupled authoring lane; declarative ENG-80 shards once landed, else game/card_catalogue/). Use for delegated card batches from ticket-grinder; does not touch the parser, select cards, push or close tickets.
---

# card-author

Read repository `AGENTS.md`, `CLAUDE.md` and the canonical workflow in
[.claude/agents/card-author.md](../../../.claude/agents/card-author.md).
Follow its scope, file ownership, verification and report format.
Resolve project paths from the repository root and use `.agents/skills/`
for the project skills it names. Do not start card work while installing
or editing this skill.

## Codex adaptation

Inherit the current Codex model and effort; Claude's model: sonnet and
effort: medium are not Codex settings. The orchestrator supplies the batch id,
the card names with their EDHREC rank and/or shared cluster, and the PAR-353
workingOn.md block. When invoked directly with `$card-author` without an
assigned batch, obtain the assignment before authoring. If no separate worktree
is available, work in the assigned checkout and leave the changes uncommitted
for the orchestrator. Do not push, select cards or close tickets.
