---
type: always_apply
trigger: always_on
---

# Instructions for AI agents

This file is a **shared source of truth** for all AI agents in the project
(Auggie, Claude Code, Antigravity, Codex). Auggie, Antigravity
and Codex read it natively; Claude Code reads it through `CLAUDE.md`, which imports it (`@AGENTS.md`).

Configuration details of individual agents and the unified structure are in
`docs/ai-agents.md`.

Before working, check:

- `.agents/rules/*.md` – modular workspace rules

## Always applicable cross-cutting rules

- @.agents/rules/run.language-policy.md
- @.agents/rules/run.secret-safety.md
- @.agents/rules/run.dry-kiss-yagni-but-scalable.md
- @.agents/rules/run.explicit-change-only.md
- @.agents/rules/run.timeless-comments.md
- @.agents/rules/run.data-cache.md

## Rules applicable on demand

Read the matching rule before working on:

- any work with the managed project's tickets – reading, searching, planning, creating or updating (skills `run-pm-tickets`, `run-pm-ticket-writer`, `run-pm-plan-next`) – `.agents/rules/run.pm-rules.md`
- <@todo:action-or-area-description> (`<@todo:path-to-scope-files>`) – `.agents/rules/run.<@todo:name>.md`
- ...

## General description

The current project is built on <@todo:tech-stack-description>. Functional code is located in the directories <@todo:path-to-project-src>.

It is a <@todo:project-type> project.

The analysis is in the file <@todo:project-analysis-file>.

The main development strategy is to avoid programming as much as possible and instead use existing <@todo:tech-stack-description> modules and their configuration. Where this is not possible, the required functionality is added either in the form of a custom or vendor module.

## Project management

The project's tickets are managed in Odoo 19 CE PM, accessed exclusively over
the JSON-RPC API through the `run-odoo-rpc` skill: reading, searching and
summarizing (`run-pm-tickets`), planning the next work (`run-pm-plan-next`),
creating and updating (`run-pm-ticket-writer`), Q&A about the project
(`run-pm-project-answer-questions`).

### Notation

Artifacts refer to configured values as `$PM_PROJECT_ID`, `$ODOO_API_KEY` and
so on. **`$NAME` is not a shell variable** – nothing exports these into the
environment, so `echo` resolves none of them. It means "the configured value of
`NAME`", and the prefix says where to read it: `PM_PROJECT_*` (data of the
managed project) and `PM_*` (project management in general) from
`docs/pm-project-info.md`, `ODOO_*`, `GSHEET_*` and `GDOC_*` from
`.devcontainer/.env`. The `ODOO_*`, `GSHEET_*` and `GDOC_*` values are
consumed solely by the scripts of `run-odoo-rpc`, `run-gsheet-api` and
`run-gdoc-api`; the agent neither reads nor prints them
(`.agents/rules/run.secret-safety.md`).

### Domain data of the managed project

Never hardcoded in the artifacts – always read from:

- `docs/pm-project-info.md` – basic info, the areas and work states of its
  tickets, the structure of the project's Google spreadsheet and Google
  document, and the keys `PM_PROJECT_ID`, `PM_PROJECT_NAME`,
  `PM_PROJECT_PATH`, `PM_PROJECT_DOCS_PATH`, `PM_PROJECT_BRANCH_PATTERN`, `PM_PROJECT_MASTER_TICKET`,
  `PM_PROJECT_SHEET_ID`, `PM_PROJECT_DOC_ID`, `PM_AREA_TICKET_PREFIX`. A key that is not set means
  the feature is not used.
- `docs/pm-project-rules.md` – rules specific to the managed project, if there
  are any.
- `docs/pm-project-log.md` – the course of the project; orientation only, an
  empty log is ignored.
- `.devcontainer/.env` – access and technical settings (`ODOO_*`, `GSHEET_*`,
  `GDOC_*`), created per `.devcontainer/.env.init` and not part of the
  repository.
- the source code of the managed project at the path given by
  `PM_PROJECT_PATH` – usually `.`, this workspace itself,
- the project's Google spreadsheet at `PM_PROJECT_SHEET_ID`, if it keeps one –
  questions and answers about the project, work items that are not tickets yet;
  read via `run-gsheet-api`, written via `run-gsheet-writer`,
- the project's Google document at `PM_PROJECT_DOC_ID`, if it keeps one; read
  via `run-gdoc-api`, written via `run-gdoc-writer`.

## Misc

<@todo:misc-section>
