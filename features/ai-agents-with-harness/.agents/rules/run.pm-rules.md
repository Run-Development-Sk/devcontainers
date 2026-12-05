---
description: >-
  Generally valid rules for working with the tickets of the managed project in
  Odoo 19 CE PM – sources of domain data, ticket hierarchy, work states
  (stages) as distinct from Odoo's `state` field, tag namespaces, and the
  two-phase approach to writes. Activate whenever the request means
  reading, planning, creating or updating tickets – in any language (e.g.
  "plan the next work" / "naplánuj ďalšiu prácu", "create tickets" /
  "vytvor tikety").
type: agent_requested
trigger: model_decision
---

# Project management – general rules

Rules that hold for **every** managed project. Anything specific to the current
one is in `docs/pm-project-rules.md`; if that file contains no rule, the general rules
below are all that applies.

## When it applies

Whenever the request **means** working with the tickets of the managed project –
decided by meaning, not by the prompt's language or exact wording (the same
principle as `.agents/rules/run.explicit-change-only.md`): reading and
summarizing tickets, planning next work, breaking work down, creating or
updating tickets.

## Sources of truth

- **Odoo PM** – tickets, stages and tags. If any other source (e.g. the
  project log or the Google spreadsheet) says something different about a
  ticket, the data in Odoo PM is the correct one,
- **`docs/pm-project-info.md`** – domain data of the managed project
  (`$PM_PROJECT_ID`, `$PM_PROJECT_NAME`, `$PM_PROJECT_PATH`,
  `$PM_PROJECT_DOCS_PATH`, `$PM_PROJECT_BRANCH_PATTERN`, `$PM_PROJECT_MASTER_TICKET`,
  `$PM_PROJECT_SHEET_ID`, `$PM_PROJECT_DOC_ID`, `$PM_AREA_TICKET_PREFIX`) and
  the meaning of its work states (`## Work states`). **Read it before the first
  RPC call.** A key that is not set means the feature is not used – do not
  substitute a value and do not look one up,
- **`docs/pm-project-rules.md`** – project-specific rules,
- **`docs/pm-project-log.md`** – the course of the project; orientation only,
  it is not always up to date, and an empty log (no dated entry) is ignored,
- **the project's Google spreadsheet** (`$PM_PROJECT_SHEET_ID`), if it keeps one –
  work items that are not tickets yet, and answered or still open questions;
  read via `run-gsheet-api`, written via `run-gsheet-writer`,
- **the project's Google document** (`$PM_PROJECT_DOC_ID`), if it keeps one;
  read via `run-gdoc-api`, written via `run-gdoc-writer`.

Domain data is **never hardcoded** into an artifact (rule, command, skill) – it
is always read from the files above.

## Ticket hierarchy

- **area = area ticket** – a top-level ticket whose name starts with
  `$PM_AREA_TICKET_PREFIX`; it groups the tickets of one main area and is not
  a work item itself,
- **ticket** = the work item, a child of its area ticket (`parent_id`);
  **subticket** = a child of a ticket,
- **max 1 level of subtickets** – area ticket → ticket → subticket is the
  deepest chain; an area ticket has no `parent_id`,
- if `$PM_AREA_TICKET_PREFIX` is not set, the project has no areas: tickets are
  top-level and the chain is ticket → subticket,
- the **master ticket** (`$PM_PROJECT_MASTER_TICKET`), if set, stands outside
  this hierarchy: a top-level ticket without an area, not a work item, and
  never a parent. A ticket names the requirement it implements in the
  `Kontext` part of its description, not through `parent_id`,
- every ticket at every level carries `project_id` = `$PM_PROJECT_ID`. Odoo
  shows the tickets below the top level in the project's kanban and list only
  with **Show Sub-Tasks** on (the sliders icon next to the search); the view by
  area is **Group By → Add Custom Group → Parent Task**, which puts a ticket
  under its area ticket but a subticket under its ticket,
- a dependency on another ticket is `depend_on_ids` on the dependent ticket –
  never `parent_id`; the description may explain the why, but never replaces
  the field.

## Work states

A ticket has two separate attributes that are never mixed up: its **work
state** – the stage (`stage_id`) – and Odoo's own **`state`** field. In
artifacts and answers, "work state" always means the stage and "`state`"
always the Odoo field; the user's "stav" / "status" / "state" means the work
state unless they name a `state` value (Done, Waiting, …).

- **work state = `stage_id`** (kanban stage); the stages and their meaning are
  in `## Work states` of `docs/pm-project-info.md` – the work state is never
  kept in a tag,
- area tickets and the master ticket sit in the stage marked `stateless`, as
  may any other ticket without a work state; if no stage is marked, ask the
  user where they go,
- a new ticket starts in the first stage by `sequence` that is not the
  `stateless` one (the first stage, if none is marked) unless the user says
  otherwise,
- a ticket is **in progress** when its work state is neither the `stateless`
  stage nor the stage a new ticket starts in, and the ticket is not resolved –
  never judged by Odoo's `state` In Progress, which almost every open ticket
  has,
- **work states and their sequence are not enforced** – the person decides
  which stage a ticket gets. Do not block a transition and do not derive one,
  unless `docs/pm-project-rules.md` says otherwise,
- Odoo's `state` takes the values In Progress, Changes Requested, Approved,
  Done, Canceled and Waiting; its meaning for the project, if any, is in
  `## Work states` of `docs/pm-project-info.md`,
- a ticket is **closed** when its `state` is Done or Canceled – the test Odoo
  uses to lift `state` Waiting from the tickets depending on it – and
  **resolved** when it is closed or its work state is the stage marked
  `released`; without such a stage, only closed counts. A resolved ticket
  counts as finished and no longer blocks, even while Odoo keeps the tickets
  depending on it in `state` Waiting,
- a blocker that is resolved but not closed still holds its dependent ticket
  in `state` Waiting. Removing it from that ticket's `depend_on_ids` is
  allowed, but only as a proposal written after approval; Odoo records the
  removal in the ticket's chatter.

## Tags

- tags are grouped into **namespaces by prefix** – the part of the name up to
  and including the first `:` (`typ:`, `zdroj:`, …),
- **a ticket carries at most one tag from a given prefix** – the only enforced
  tag rule. When changing one, load the current `tag_ids`, remove the tags of
  that prefix, add the new one, keep the rest, and write the whole set as
  `[[6, 0, […]]]`,
- a tag **with no `:` in its name** (`blocked`, `legacy`, …) belongs to no
  namespace: a ticket may carry any number of such tags at once, they never
  conflict with each other, and changing a prefixed tag leaves them untouched.
  The rule above does not apply to them, so several of them together are not a
  violation to report,
- load the actual tags from PM and understand them from their names.

## Writes

- question vs. change request follows `.agents/rules/run.explicit-change-only.md` –
  the Odoo database counts as "the project" there,
- planning goes further: its output is **always a proposal**, even when the
  prompt sounds like a change request – nothing is written until the user
  approves it,
- a **mass write** runs `--dry-run` first and backs up the fields it will
  overwrite (see `run-pm-ticket-writer`).

## Related

- `docs/pm-project-info.md`, `docs/pm-project-rules.md`, `docs/pm-project-log.md`,
- skills `run-pm-tickets`, `run-pm-ticket-writer`, `run-pm-plan-next`,
  `run-odoo-rpc`, `run-gsheet-api`, `run-gsheet-writer`, `run-gdoc-api`,
  `run-gdoc-writer`,
- `.agents/rules/run.data-cache.md`.
