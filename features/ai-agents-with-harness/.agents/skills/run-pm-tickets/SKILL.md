---
name: run-pm-tickets
description: >-
  Reading, searching and summarizing the tickets, areas (area tickets), work
  states (stages) and tags of the managed project in Odoo 19 CE PM, with a
  24 h cache. Use when you need
  to display, summarize, filter or find tickets, or get the project status.
---

# run-pm-tickets

Skill for **reading** the managed project's tickets and presenting them
clearly. Builds on `run-odoo-rpc` and the rule `run.data-cache`.

## When to use

- "show/summarize tickets", "project status", "what's in which area",
- finding tickets by text, tag, assignee, deadline,
- loading the master ticket, if `$PM_PROJECT_MASTER_TICKET` is set.

## Procedure

1. Read `docs/pm-project-info.md` – `$PM_PROJECT_ID` and the other keys.
   Without `$PM_PROJECT_ID` nothing can be loaded; say so instead of guessing.
2. Check the cache per `.agents/rules/run.data-cache.md` (TTL ≤ 24 h). If it is
   valid and the user isn't asking for fresh data, use it.
3. Otherwise load via `run-odoo-rpc`:
   - tasks: `search_read project.task '[["project_id","=",<PM_PROJECT_ID>]]'`
     with fields
     `["id","name","stage_id","state","tag_ids","user_ids","parent_id","depend_on_ids","date_deadline","priority"]`
     – every level, area tickets included (RPC does not hide subtasks the way
     the project's views do),
   - work states (stages):
     `search_read project.task.type '[["project_ids","=",<PM_PROJECT_ID>]]'`
     with fields `["id","name","sequence"]`, order `sequence asc`,
   - tags: `search_read project.tags '[]'` with fields `["id","name"]`
     (mapping id → name, needed to read the tag prefixes).
4. Save to the cache (`tmp/odoo-rpc-cache/pm_project_tasks_<date>.json`,
   `pm_project_stages_<date>.json`, `tags_<date>.json` – tags are
   instance-wide, hence no `pm_project_` prefix).
5. Interpret per `.agents/rules/run.pm-rules.md`: a ticket named with
   `$PM_AREA_TICKET_PREFIX` is an **area**, not a work item; the area of a
   ticket is its parent, of a subticket its parent's parent; `stage_id` = the
   **work state**, with its meaning from `## Work states` of
   `docs/pm-project-info.md`; `state` and `stage_id` together decide whether a
   ticket is **closed** or **resolved**.
6. Compile the answer.

## Master ticket

If `docs/pm-project-info.md` sets `$PM_PROJECT_MASTER_TICKET`, it holds the
list of requirements and stands outside the ticket hierarchy
(`.agents/rules/run.pm-rules.md`). Load its detail via
`read project.task '[<PM_PROJECT_MASTER_TICKET>]' '["name","description"]'`
and map requirement → tickets by the requirement each ticket names in the
`Kontext` part of its `description` (load that field for this check); report
the requirements no ticket names. If the key is not set, no master ticket is
used – **do not look for one and do not invent one**.

## Filters and summary

- by **area** (the area ticket), **work state** (`stage_id`), any tag
  namespace, assignee (`user_ids`), deadline (`date_deadline`),
  priority (`priority`), parent (`parent_id`),
- full-text search over `name` / `description` via a domain with `ilike`;
  for a wide search load once and filter locally over the cache,
- output: a clear markdown table – counts by area **and** by work state (area
  tickets and the master ticket are not counted as work), blockers
  (`depend_on_ids`), tickets without an assignee, overdue tickets. Always give
  the ticket id, so the user can act on it.

## Google spreadsheet cross-check

If `$PM_PROJECT_SHEET_ID` is set and the Google spreadsheet has any `todo` tab, "what
work is there" has two sources. When summarizing the whole project – or whenever
the user asks about the spreadsheet – load **every** tab with that role via
`run-gsheet-api` (`## Sheet structure` may map several) and match their rows
against the tickets by the **row id** (the first column, unique across the whole
spreadsheet, which the ticket records as its origin; plus the ticket id column,
if the spreadsheet keeps one) and report:

- rows with **no ticket** – work that exists only in the spreadsheet,
- rows whose ticket is resolved while the row is not marked as finished, or
  the other way round,
- tickets citing an id that is no longer in the spreadsheet.

Report the mismatch, do not fix it: the spreadsheet is written by
`run-gsheet-writer`, tickets by `run-pm-ticket-writer`, both only after
approval.

## Google document cross-check

If `$PM_PROJECT_DOC_ID` is set, the Google document can hold work as well –
requirements its specification describes, and open questions or drafts the
scope still hangs on. When summarizing the whole project – or whenever the user
asks about the document – read it via `run-gdoc-api` (`outline`, then
`text --section` for the sections `## Doc structure` points to) and match it
against the tickets by the **section** they record as their origin (its
heading, with the tab where the document has several – in the `Kontext` part
of `description`, so load that field for this check) and report:

- requirements – the sections `## Doc structure` says are requirements to end
  up as tickets – that **no ticket** cites: work that exists only in the
  document,
- sections it marks as open questions, drafts or proposals – scope that is not
  settled yet, reported as open, not as work,
- tickets citing a section whose heading is no longer in the document.

A section `## Doc structure` does not mark as requirements is not counted as
work – do not guess that from its heading. As with the spreadsheet, report the
mismatch, do not fix it: the document is written by `run-gdoc-writer`, tickets
by `run-pm-ticket-writer`, both only after approval.

## Git branch cross-check

If `$PM_PROJECT_PATH` and `$PM_PROJECT_BRANCH_PATTERN` are set, the branches of
the source code show which tickets are actually being worked on. When
summarizing the whole project or showing a ticket's detail, list the branches
and their commits not yet in the default branch via `run-pm-project-codebase`
(step 5 – branches known locally, no `git fetch`) and report:

- a ticket with such a branch whose work state is the `stateless` stage or
  the stage a new ticket starts in – work has started, but its work state
  does not show it,
- a ticket in the stage marked `released`, or with `state` Done, whose
  branch still has commits not in the default branch,
- branches carrying an id that is not a ticket of the project.

Report the mismatch, do not fix it.

## Sanity checks

When summarizing, mention (do not fix) what is clearly inconsistent:

- **more than one tag from the same prefix** on a ticket (the only enforced tag
  rule – `.agents/rules/run.pm-rules.md`),
- a ticket without an area (no `parent_id`, and neither an area ticket nor
  the master ticket), when the project uses areas,
- an area ticket with a `parent_id`,
- an area ticket or the master ticket outside the stage marked `stateless`,
  when a stage is marked so,
- a ticket without a work state (`stage_id` not set),
- **subticket depth > 1 level** (a chain deeper than area ticket → ticket →
  subticket, or than ticket → subticket when the project uses no areas),
- a ticket with an unresolved blocker in `depend_on_ids`,
- a blocker that is resolved but not closed, holding its dependent ticket in
  `state` Waiting – a candidate for removal from that ticket's `depend_on_ids`.

Work-state sequences are **not** checked – the person decides those, unless
`docs/pm-project-rules.md` says otherwise.

## Related

- `run-odoo-rpc` – RPC calls,
- `run-gsheet-api` – the project's Google spreadsheet,
- `run-gdoc-api` – the project's Google document,
- `run-pm-project-codebase` – the branches of the source code,
- `.agents/rules/run.data-cache.md` – cache,
- `.agents/rules/run.pm-rules.md` – general rules,
- `run-pm-ticket-writer` (writes), `run-pm-plan-next` (planning).
