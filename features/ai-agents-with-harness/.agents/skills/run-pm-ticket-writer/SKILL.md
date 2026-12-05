---
name: run-pm-ticket-writer
description: >-
  Safe creation and update of the managed project's tickets in Odoo 19 CE PM –
  area and parent (parent_id), work state (stage_id), tags and dependencies
  (depend_on_ids) – with
  validations, --dry-run and a backup of the overwritten fields. Includes mass
  writes. Runs only after the proposal has been approved.
---

# run-pm-ticket-writer

Skill for **write** operations on the managed project's tickets. Built on top
of `run-odoo-rpc`.

## When to use

- creating a new ticket,
- updating an existing one (name, description, assignee, deadline, priority),
- changing the area or parent (`parent_id`), work state (`stage_id`), tags
  (`tag_ids`), dependencies (`depend_on_ids`),
- mass triage over many tickets at once.

## Golden rule

Write **only after the user has explicitly approved** the proposal
(`.agents/rules/run.explicit-change-only.md`). On a "propose" ("navrhni")
prompt, write nothing.

## Validations before writing (the agent checks these itself)

1. `project_id` of the ticket = **`$PM_PROJECT_ID`**
   (defined in `docs/pm-project-info.md`).
2. The target `stage_id` belongs to the same project (load via
   `run-pm-tickets`); `stage_id` = **work state** per
   `.agents/rules/run.pm-rules.md`, whose `## Work states` also sets the stage
   of a new ticket and of an area ticket. Work-state sequences are **not**
   enforced – the person decides
   which stage a ticket gets, unless `docs/pm-project-rules.md` says otherwise.
3. `parent_id` belongs to the same project and **is not** the edited ticket
   itself (parent/child cycle protection).
4. **Hierarchy** per `.agents/rules/run.pm-rules.md` – an area ticket and the
   master ticket have no `parent_id`, a ticket's `parent_id` is its area
   ticket, a subticket's `parent_id` is a ticket; nothing goes below a
   subticket or below the master ticket.
5. **Dependencies via `depend_on_ids`.** A blocker belongs to the same project
   (`$PM_PROJECT_ID`): every read here and in `run-pm-tickets` is filtered on
   it, so a blocker outside the project would never be loaded – whether it
   is resolved could not be checked and the dependent ticket would look blocked by
   something invisible.
   It must also not be the ticket itself, and must not itself depend on the
   edited ticket – directly or through its own `depend_on_ids` chain
   (dependency cycle protection). Write as
   `"depend_on_ids": [[4, <blocker_id>]]` (add), `[[3, <blocker_id>]]` (remove)
   or `[[6, 0, […]]]` (replace).
6. **At most one tag per prefix namespace** (`typ:`, `zdroj:`, …) –
   the only enforced tag rule. When changing one:
   a. read the ticket's current `tag_ids`,
   b. drop the tags of that prefix,
   c. add the new tag, keep the rest,
   d. write as `"tag_ids": [[6, 0, [<id1>, <id2>, …]]]`.
7. After a successful write, **invalidate** the related cache
   (`.agents/rules/run.data-cache.md`).

## Ticket structure and comments

An attribute that has its own field in `project.task` **is set on that field**.
The description carries only what has no field – plus, where a field cannot hold
it, the "why" behind one (as with `depend_on_ids`). A value kept only in the
description goes stale the moment someone edits the record, and no read of
`run-pm-tickets` ever sees it.

| ticket attribute | field             | note                                                             |
| ---------------- | ----------------- | ---------------------------------------------------------------- |
| Názov            | `name`            |                                                                  |
| Projekt          | `project_id`      | `$PM_PROJECT_ID`                                                 |
| Oblasť / Parent  | `parent_id`       | the area ticket of a ticket, the ticket of a subticket           |
| Stav (stage)     | `stage_id`        | work state – `## Work states` in `docs/pm-project-info.md`       |
| Tagy             | `tag_ids`         |                                                                  |
| Riešiteľ         | `user_ids`        | many2many – there can be several                                 |
| Termín           | `date_deadline`   | **datetime** – send `"YYYY-MM-DD HH:MM:SS"`                      |
| Odhad            | `allocated_hours` | float; `remaining_hours` / `effective_hours` are derived from it |
| Priorita         | `priority`        | selection `"0"` Low, `"1"` Medium, `"2"` High, `"3"` Urgent      |
| Závislosti       | `depend_on_ids`   | the reason for the dependency goes in the description            |

`state` (`01_in_progress`, `04_waiting_normal`, `1_done`, …) is Odoo's own field
and is not the work state (`stage_id`). Odoo maintains it itself – it switches a
task to "Waiting" while a dependency is open, and a stage change resets
"Changes Requested" and "Approved" back to "In Progress" – so set it only when
the user asks for it; what a value means for the project (e.g. `1_done`) is in
`## Work states`.

Archiving a ticket from the Odoo UI (`action_archive`) archives its subtickets
as well – for an area ticket, the whole area. Deleting a ticket (`unlink`)
deletes all its subtickets at every level too, and cannot be undone – for an
area ticket, every ticket of the area; a proposal that deletes a ticket with
subtickets says so explicitly.

A ticket created from a Google spreadsheet row records **where it came from** – the
tab and the **row id** from the first column, never the row number, which shifts
– in the description (`templates/ticket.html`, section `Kontext`). The reverse link, the ticket id written back into the row, is
`run-gsheet-writer`'s job and needs the same approval.

A ticket based on a section of the project's Google document records that
section – its heading, together with the tab's title when the document has
more than one tab, never a position, which shifts – in the same place. A
reverse link written into the document is `run-gdoc-writer`'s job and needs the
same approval.

`project.task.description` is an **HTML** field – write HTML into it, not
Markdown, which Odoo would render as literal asterisks. Compose the description
per `templates/ticket.html`. Remarks are **appended to the top** of the
description, newest-first, as
`<p><strong>Pripomienky DD.MM.YYYY:</strong> …</p>` – never rewrite or delete an
older remark.

## Commands (via run-odoo-rpc)

```bash
# create a ticket (fields per the table above; description is HTML)
python .agents/skills/run-odoo-rpc/scripts/odoo_client.py create project.task \
  '{"name":"...","project_id":<PM_PROJECT_ID>,"stage_id":<stage_id>,"parent_id":<parent_id>,
    "tag_ids":[[6,0,[<tag_id>,…]]],"user_ids":[[6,0,[<uid>,…]]],
    "date_deadline":"YYYY-MM-DD HH:MM:SS","allocated_hours":<h>,"priority":"0",
    "description":"<p>…</p>"}'

# change the work state
python .agents/skills/run-odoo-rpc/scripts/odoo_client.py write project.task \
  '[<id>]' '{"stage_id":<stage_id>}'

# move a ticket to another area
python .agents/skills/run-odoo-rpc/scripts/odoo_client.py write project.task \
  '[<id>]' '{"parent_id":<area_ticket_id>}'

# change tags – first read the current tag_ids, recompute, then:
python .agents/skills/run-odoo-rpc/scripts/odoo_client.py write project.task \
  '[<id>]' '{"tag_ids":[[6,0,[<tag_id>,…]]]}'

# set a dependency (the ticket is blocked by <blocker_id>)
python .agents/skills/run-odoo-rpc/scripts/odoo_client.py write project.task \
  '[<id>]' '{"depend_on_ids":[[4,<blocker_id>]]}'

# read the current tags, work state and area / parent
python .agents/skills/run-odoo-rpc/scripts/odoo_client.py read project.task \
  '[<id>]' '["name","tag_ids","stage_id","parent_id","depend_on_ids"]'
```

## Mass writes (`batch`)

Writing ticket by ticket costs a fresh login per call (~2.2 s); a triage across
the whole project would run for minutes and hit agent command timeouts. Use the
`batch` command of `run-odoo-rpc` for **more than a handful of tickets** – it
authenticates once (~0.2 s per operation).

The validations above do not relax for a batch: every ticket needs them
resolved **before** the operation list is built. A batch multiplies whatever
the agent got wrong, so treat this as the higher-risk path.

Procedure:

1. **Back up what the write will overwrite** – read the affected fields
   (`tag_ids`, `stage_id`, `user_ids`, `parent_id`, `description`, …) for every
   ticket and save them to
   `tmp/pm_project_backup_<what>_<YYYY-MM-DD-HHMM>.json` with the field names
   and readable labels, not just ids. This is the only way back.
   A backup belongs in `tmp/` itself, **deliberately not in
   `tmp/odoo-rpc-cache/`**: that directory gets purged whenever the user asks
   for fresh data (`.agents/rules/run.data-cache.md`), and the backup is the one
   file that has to survive it. Keep it there even though it is read from Odoo.
2. **Build the operation list**, one entry per ticket, with a `label` naming the
   ticket – the label is what the progress log and the results show.
3. **Run `--dry-run` first** and check the echoed operations: right ticket ids,
   `tag_ids` sent as `[[6, 0, [...]]]` with at most one tag per prefix, no stray
   fields.
4. **Execute**, then verify against Odoo (re-read the tickets) rather than
   trusting the summary alone.
5. **Invalidate the cache** per validation 7 – a batch touches many tickets, so
   more cache files go stale than with a single write.

```bash
python .agents/skills/run-odoo-rpc/scripts/odoo_client.py batch \
  tmp/pm_project_ops_triage.json --dry-run
python .agents/skills/run-odoo-rpc/scripts/odoo_client.py batch \
  tmp/pm_project_ops_triage.json
```

### Reading the result

- each entry reports `ok` / `error` separately, and the run continues after a
  failure unless `--stop-on-error` is given; exit code is `1` if anything failed,
- a failed entry carries **`error_class`** (the server-side exception class),
  which is what to branch on when triaging a large batch:
  - `odoo.exceptions.MissingError` – the ticket id no longer exists,
  - `odoo.exceptions.AccessError` – the API key's user lacks the right,
  - `odoo.exceptions.UserError` / `ValidationError` – a business rule refused
    the write,
  - group them with
    `... | jq -r '.results[] | select(.status=="error") | .error_class' | sort | uniq -c`,
- the full server traceback for each failure goes to **stderr**, so stdout stays
  parseable,
- **`"aborted": true`** means the connection to Odoo dropped mid-run: the
  remaining operations were **not attempted**, so re-run them. `executed` says
  how far it got – never assume the untouched tail was written.

Note: `write` raises `MissingError` on a deleted ticket, but `read` /
`search_read` **skip** unknown ids silently. When verifying a batch by reading
the tickets back, compare the number of records returned against the number
requested; a shorter result is a missing ticket, not an error.

## Related

- `run-odoo-rpc` (transport, `batch` / `--dry-run` / `error_class` reference),
  `run-pm-tickets` (reads),
- `templates/ticket.html`,
- `run-gsheet-writer`, `run-gdoc-writer` – the Google spreadsheet and Google
  document ends of the same write discipline,
- `.agents/rules/run.pm-rules.md`, `docs/pm-project-rules.md`,
  `.agents/rules/run.data-cache.md`.
