---
name: run-gsheet-writer
description: >-
  Safe write-back into the managed project's Google spreadsheet
  ($PM_PROJECT_SHEET_ID) – filling in an answer, a status or the id of a ticket
  created from a row, and appending new rows – addressed by the row id, with a
  backup of the overwritten cells and --dry-run. Runs only after the user has
  approved the proposal.
---

# run-gsheet-writer

Skill for **write** operations on the managed project's Google spreadsheet, built on
`run-gsheet-api`. The spreadsheet is maintained by people; the agent only fills
in what was agreed, into the columns that were agreed.

## When to use

- writing an answer, a status or a note into an existing row,
- recording the id of the ticket that was created from a row,
- appending a new row (a new question, a new work item).

Requires the spreadsheet shared with the service account as **Editor** – with
Viewer the write fails on `403 PERMISSION_DENIED`. That is a sharing decision
for the user to make, not something to work around.

## Golden rule

Write **only after the user has explicitly approved** it
(`.agents/rules/run.explicit-change-only.md`); on a "propose" ("navrhni")
prompt, write nothing. The approval covers the cells that were proposed – not
the neighbouring ones that look wrong on the way.

## What is never written

- the **first column**, which holds the row id – it is the identity every
  answer and ticket refers to; the script refuses to write it,
- a column the user has not agreed to – by default only answer / status / note
  and ticket-link columns; `docs/pm-project-rules.md` is where a project states
  which those are,
- the question or the description a person wrote – it is the input, not the
  agent's output,
- **no row is deleted, moved or inserted in the middle** – a new row is
  appended at the end, so nobody else's row numbers shift,
- **any cell the write does not name** – `set` sends only the columns it was
  given, each contiguous run as its own range, so a column between two named
  ones keeps whatever it holds: a formula, a typed number, or an edit somebody
  made a second ago,
- formatting, filters and named ranges are out of scope of this skill, and a
  **formula is refused as a target**: naming a column whose cell holds one fails
  with `error_class: FormulaTarget` rather than replacing it with a value. If
  replacing it really is the intent, `--allow-formula-overwrite`
  (`"allow_formula_overwrite": true` in a batch) says so out loud,
- values with `--user-entered` are parsed by Sheets, so use plain `RAW` (the
  default) unless a date or a formula is genuinely intended.

## Address rows by their id, never by their row number

Row numbers shift as people add and remove rows; the id in the first column does
not (`run-gsheet-api`, "Row identity"). So every write names the **id**, and
`set` resolves it to the current row itself, on a fresh read. A row number taken
from an earlier read – or from the cache – would sooner or later put the answer
on somebody else's question.

Only the named cells travel, so the columns being written need not be adjacent
and the window between the resolving read and the write covers those cells
alone.

## Procedure

1. **Back up the cells the write will overwrite** to
   `tmp/pm_project_sheet_backup_<what>_<YYYY-MM-DD-HHMM>.json`, keyed by **tab
   and id**, with the column names and the current values. Deliberately **not**
   in `tmp/gsheet-cache/`, which is purged whenever the user asks for fresh
   data. Sheets keeps its own version history for a person to roll back in the
   UI, but that restores whole file states; the backup is the precise way back
   to one cell. Take the values from `row <id>`, which reports a cell's own
   content, so a backed-up cell holds `=SUM(B2:B9)` and not the number that
   formula happened to show.
2. **Build the operation list** – one `set` per row, carrying every column that
   row needs, with a `label` naming the id.
3. **Run `--dry-run` first** and check what it reports: right ids, right
   columns, values in the right order, nothing outside the agreed columns. It
   resolves every id and reports the actual `ranges` a write would touch, so a
   missing id, an unknown column or a formula target already fails here –
   without a single cell written.
4. **Execute**, then **verify against `written`**, the cells the write itself
   echoed back. Read the row back with `row <id>` only when the row holds
   formulas that depend on what was just written: the echo reports the stored
   cells, not the recalculation they triggered.
5. **Invalidate the cache** for the tab (`.agents/rules/run.data-cache.md`).

## Commands (via run-gsheet-api)

```bash
# fill in the answer and the status of the row with this id
python .agents/skills/run-gsheet-api/scripts/gsheet_client.py set \
  <PM_PROJECT_SHEET_ID> <id> '{"<answer column>":"…","<status column>":"…"}'

# append a new item at the end of a tab – the first cell is a new unique id
python .agents/skills/run-gsheet-api/scripts/gsheet_client.py append \
  <PM_PROJECT_SHEET_ID> '<tab>' '[["<new id>","<question>","","<status>"]]'

# many rows at once – dry run, then execute
python .agents/skills/run-gsheet-api/scripts/gsheet_client.py batch \
  <PM_PROJECT_SHEET_ID> tmp/pm_project_sheet_ops.json --dry-run
python .agents/skills/run-gsheet-api/scripts/gsheet_client.py batch \
  <PM_PROJECT_SHEET_ID> tmp/pm_project_sheet_ops.json
```

Reading the batch result – `error_class`, `hint`, `aborted`, `executed` – is
described in `run-gsheet-api`.

`update` (an A1 range) stays available for the rare case that has no id to go
by – a header, a row in a tab without an id column. Then, and only then, verify
the identifying cell of the row before writing into it.

## A new row needs a new id

`append` writes the first column too, so the agent produces the id, and it must
be unique **across all tabs**. The script refuses an append whose first cell is
empty or holds an id already in use – in the spreadsheet or in another row of
the same append (`error_class: DuplicateId` / `MissingId`). For a tab whose
first column is not an id at all (`## Sheet structure` has to say so),
`--no-id-column` turns that check off.

`next-id` surveys what is in use and offers the next numeric value:

```bash
python .agents/skills/run-gsheet-api/scripts/gsheet_client.py next-id \
  <PM_PROJECT_SHEET_ID>
```

Two things it deliberately does not decide:

- **`candidate` is above the highest id the spreadsheet holds _now_, which is
  not the highest ever used.** Delete the last row and the candidate becomes
  that deleted row's id – while a ticket or an earlier answer may still cite it.
  So before using a candidate, check that no ticket records that tab and id
  (`run-pm-tickets`, and the provenance link below); if one does, move past it
  and check again. Never renumber existing rows.
- **`candidate` is `null` when the ids are not all numeric** – for a mixed or
  non-numeric scheme there is no defensible next value, and guessing one is how
  a duplicate appears. Propose the id that fits the existing format, say why,
  and let the user confirm – or have the scheme written down in
  `docs/pm-project-rules.md` so there is nothing to guess.

## Provenance in both directions

When a ticket is created from a `todo` or `qa` row, the link is recorded on both
sides, so neither side has to be searched for the other:

- in the ticket: the tab and the id (`run-pm-ticket-writer`,
  `templates/ticket.html`),
- in the row: the ticket id, in the column the project uses for it – if there is
  no such column, say so and propose adding one instead of overwriting another
  column.

## Related

- `run-gsheet-api` – transport, tab roles, `_row`, cache,
- `run-pm-ticket-writer` – the same discipline on the Odoo side, and the ticket
  end of the provenance link,
- `docs/pm-project-info.md` (`$PM_PROJECT_SHEET_ID`, `## Sheet structure`),
  `docs/pm-project-rules.md` (which columns may be written),
- `.agents/rules/run.explicit-change-only.md`, `.agents/rules/run.data-cache.md`.
