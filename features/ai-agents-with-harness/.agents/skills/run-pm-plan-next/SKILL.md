---
name: run-pm-plan-next
description: >-
  Plan the next work on the managed project – load the tickets from
  Odoo PM, map what is in progress and what is blocked, and propose the next
  steps and a breakdown into tickets. The output is always a proposal for
  approval. Use for "plan the next work / what to tackle next / propose next
  steps / prepare a batch of tickets". Invoked directly as /run-pm-plan-next
  ($run-pm-plan-next in Codex).
---

# run-pm-plan-next

An orchestration skill that assembles a **proposal for the next work** on the
managed project. It combines `run-pm-tickets` (tickets) and, where technical
context is needed, `run-pm-project-codebase`; writing is done by
`run-pm-ticket-writer` after approval.

## When to use

- "plan the next work", "what to tackle next", "propose next steps",
- "prepare a batch of tickets", "what to pick up next".

## Golden rule (two-phase process)

The output is a **proposal** – nothing is written to Odoo or to the source
code. Writing happens only after approval, via `run-pm-ticket-writer`. The same
applies to a "navrhni" prompt.

## Procedure

0. **Read the context** – `docs/pm-project-info.md` (domain data),
   `docs/pm-project-rules.md` (project-specific rules, if any) and the newest
   entry in `docs/pm-project-log.md` (goals, current state, next steps). The
   log is not always up to date – treat it as orientation; if it has no dated
   entry, ignore it and say so in the output.
   If `$PM_PROJECT_SHEET_ID` is set, load the Google spreadsheet's `todo` and `qa`
   tabs via `run-gsheet-api` as well – work items that may not be tickets yet,
   and questions still open. If the key is not set, the project keeps no
   Google spreadsheet: skip this and do not mention it in the output.
   If `$PM_PROJECT_DOC_ID` is set, read the sections of the Google document
   that `## Doc structure` marks as open questions, drafts or proposals via
   `run-gdoc-api`; the rest of the document is read only where a candidate
   needs it (step 4). If the key is not set, the project keeps no Google
   document: skip this and do not mention it in the output.
1. **Load the tickets** via `run-pm-tickets` (respect the cache,
   TTL ≤ 24 h): tickets (`stage_id`, `state`, `tag_ids`, `user_ids`, `parent_id`,
   `depend_on_ids`, `date_deadline`, `priority`), work states and tags. The master
   ticket only if `$PM_PROJECT_MASTER_TICKET` is set.
2. **Map the current picture**:
   - tickets by **work state** (`stage_id`) and **area** (the area ticket),
   - blockers (`depend_on_ids`), tickets without an assignee, overdue tickets,
   - what is currently in progress and by whom – if `$PM_PROJECT_BRANCH_PATTERN`
     is set, including tickets with a branch whose commits are not yet in the
     default branch (`run-pm-tickets`, `## Git branch cross-check`),
   - spreadsheet `todo` rows with no matching ticket, and open `qa` questions
     (an empty answer) – both are work that the tickets alone do not show,
   - open questions and unagreed drafts in the Google document – scope that is
     not settled yet.
3. **Select candidates for the next work** – priorities, deadlines,
   dependencies, and the goals from the log:
   - prefer finishing work already in progress over starting something new,
   - a ticket with an unresolved blocker goes to "deferred" with the blocker
     named; unblocking it takes priority,
   - respect any capacity or focus limits stated in `docs/pm-project-rules.md`,
   - a `todo` row without a ticket is a candidate like any other; if it is
     selected, the proposal includes creating its ticket, with the tab and the
     row id recorded as its origin,
   - work whose scope hangs on an open `qa` question, or on an open question or
     a draft in the Google document, is **not** proposed for development –
     propose getting the question answered instead.
4. **Break down** the selected items into tickets and subtickets (area →
   ticket → subticket, max 1 level) per `templates/ticket.html` of
   `run-pm-ticket-writer`: goal, acceptance criteria, affected parts, test
   scenarios, dependencies, risks. Where the Google document specifies the
   item, take the details from its section (`run-gdoc-api`, `text --section`)
   and record that section as the ticket's origin. For each item decide **subticket / remark in
   an existing ticket / new ticket**.
5. **Assemble the proposal** (structure below) and submit it for review.

## Output structure

- **Context** – what the proposal was built on (log entry date, or a note that
  the log is empty), and which goal it advances.
- **Current picture** – counts by area and work state, what is in progress,
  blockers.
- **Findings** – inconsistencies worth fixing (more than one tag per prefix,
  tickets without an area, subticket depth > 1, unresolved blockers, resolved
  but not closed blockers to remove from a ticket in `state` Waiting), or
  "none".
- **Proposal for next work** – ordered list: area → ticket → subtickets, each
  with the intended tags, estimate, dependencies, affected parts, test
  scenarios and a proposed assignee (if there is a basis for one).
- **Open questions** – unanswered `qa` rows (with tab and id) and open
  questions or drafts of the Google document (with its section) that block
  something in this batch, or "none".
- **Out of this batch / deferred** – what and why.
- **Next step** – "awaiting approval; after approval `run-pm-ticket-writer`
  writes it".

## Related

- `run-pm-tickets`, `run-pm-ticket-writer`, `run-pm-project-codebase`,
  `run-pm-project-answer-questions`, `run-gsheet-api`, `run-gdoc-api`,
- `.agents/rules/run.pm-rules.md`, `docs/pm-project-rules.md`,
  `docs/pm-project-info.md`, `docs/pm-project-log.md`,
