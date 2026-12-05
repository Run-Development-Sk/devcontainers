---
name: run-gsheet-api
description: >-
  Reading the managed project's Google spreadsheet ($PM_PROJECT_SHEET_ID) over
  the Sheets API – tabs, rows as records, regex search, lookup of a row by its
  id. Use whenever the answer or the work items live in that spreadsheet
  (questions and answers, ToDo). If $PM_PROJECT_SHEET_ID is not set in
  docs/pm-project-info.md, the project has no Google spreadsheet and this skill does
  not apply.
---

# run-gsheet-api

Foundational skill for the Google spreadsheet side, the counterpart of `run-odoo-rpc`:
one way to authenticate, address a tab and shape the rows, so every agent reads
the spreadsheet the same way. Writing back is governed by `run-gsheet-writer`.

## When to use

- the question is one the project keeps in its Google spreadsheet (a `qa` tab),
- work items live there that are not (yet) tickets in PM (a `todo` tab),
- as a dependency of `run-pm-project-answer-questions`, `run-pm-plan-next`,
  `run-pm-tickets` and `run-gsheet-writer`.

Not applicable when `docs/pm-project-info.md` leaves `$PM_PROJECT_SHEET_ID`
unset – then the project keeps no Google spreadsheet: do not look for one, do not
mention it in the output.

## Configuration

- **Which spreadsheet** – `$PM_PROJECT_SHEET_ID` in `docs/pm-project-info.md`
  (domain data of the managed project). Pass it to the script as an argument;
  a full Sheets URL works too, the id is extracted from it.
- **Which tabs and what the rows mean** – the `## Sheet structure` section of
  `docs/pm-project-info.md`. Columns that are not listed are derived from the
  header row, but a **role that is not listed is not inferred**: list the tabs
  with `tabs` and ask which are `qa` and which are `todo`. The role decides
  whether a row counts as a statement about the project or as an open question,
  which is not something a tab title can be trusted for.
- **Access** – from the environment / `.devcontainer/.env`:
  - `GSHEET_SA_KEY_FILE` – path to the service account key JSON (a relative
    path is resolved from the repository root),
  - `GSHEET_API_TIMEOUT` – per-call timeout in seconds, default `60`.
- The key file is a secret (`.agents/rules/run.secret-safety.md`): only
  `gsheet_client.py` reads it, and the single field it ever prints is the
  account's e-mail address – the identity the spreadsheet must be shared with.

Authentication is a **service account**; the setup (Google Cloud project,
Sheets API, sharing the spreadsheet) is step 5 of `## Project management` in
`docs/ai-agents.md`.

## Tab roles

The generic contract is two roles, mapped to tab titles in
`docs/pm-project-info.md`:

- **`qa`** – questions and answers about the project. A row with an answer is a
  statement about the project; a row without one is an **open question**, never
  a fact to build on.
- **`todo`** – work items that may or may not have a ticket in PM yet.

A tab with no role in `## Sheet structure` is not read unless the user asks for
it by name. The one exception is looking an id up: `row` / `set` without
`--tab` scan every tab, because an id is unique across the spreadsheet and the
script cannot know which tabs the documentation lists. Nothing from an unlisted
tab reaches the output that way – only the row actually carrying the id does.

## Row identity

The **first column** of every tab holds an id that is unique across the whole
spreadsheet. That id – not the row number – identifies a question or a work
item: rows move as people insert and delete them, ids do not. So an answer
cites the id, a ticket records the id, and a write resolves the id to its
current row at the moment of writing.

If a project's spreadsheet has no such column, `## Sheet structure` in
`docs/pm-project-info.md` has to say so; rows can then only be addressed by
number, and every write has to re-verify the identifying cell first.

## Using the script

`scripts/gsheet_client.py` is standalone executable and returns JSON on stdout.
A tab is named by its title or as `gid:<number>` (the `gid` from the sheet URL):

```bash
# tabs of the spreadsheet – also the way to verify that access works
python .agents/skills/run-gsheet-api/scripts/gsheet_client.py tabs <PM_PROJECT_SHEET_ID>

# rows of a tab as records keyed by the header row
python .agents/skills/run-gsheet-api/scripts/gsheet_client.py records \
  <PM_PROJECT_SHEET_ID> '<tab>' --limit 100

# only the rows that mention something, optionally in named columns
python .agents/skills/run-gsheet-api/scripts/gsheet_client.py search \
  <PM_PROJECT_SHEET_ID> '<tab>' '<regex>' --columns '<column>,<column>'

# the one row carrying an id, wherever in the spreadsheet it is
python .agents/skills/run-gsheet-api/scripts/gsheet_client.py row \
  <PM_PROJECT_SHEET_ID> <id>

# which ids are in use, and the next numeric one – before appending a row
python .agents/skills/run-gsheet-api/scripts/gsheet_client.py next-id \
  <PM_PROJECT_SHEET_ID>

# raw values, when the header is not on the first row or there is no header
python .agents/skills/run-gsheet-api/scripts/gsheet_client.py read \
  <PM_PROJECT_SHEET_ID> gid:0 --range A1:F40

# the identity to share the spreadsheet with (no API call)
python .agents/skills/run-gsheet-api/scripts/gsheet_client.py whoami
```

`--header-row` names the sheet row holding the header (default: the first row
of the loaded range), `--offset` / `--limit` page through a long tab.

**What a cell looks like depends on the command.** `read`, `records` and
`search` report values as the spreadsheet **displays** them, which is what an
answer quotes – a formula shows up as its result. `row` and `set` report a
cell's **own content**, so a formula reads as `=SUM(B2:B9)`: that is what makes
a write faithful and a backup restorable, and it is why a backup is taken from
`row`, not from `records`.

**Search rather than dump.** A whole tab in the context window is the usual way
this skill gets expensive; `search` and `--columns` keep the answer to the rows
that matter. For repeated questions over the same tab, load it once and filter
over the cache.

### `_id` and `_row` in a record

- **`_id`** – the value of the first column, the row's identity. This is what an
  answer cites (`'<tab>' id 142`), what a ticket records as its origin, and what
  a write addresses,
- **`_row`** – the sheet row the record currently sits on. An address, valid
  only for as long as nobody inserts a row above it, so it is never stored
  anywhere or carried across calls.

`_row` is always there; **`_id` only when the loaded range starts at column A**.
A `--range B1:D40` has no first column to speak for identity, so its records
carry none – and an id must never be quoted from such a read, because the value
in `B` is not what `row` / `set` resolve. A header cell literally named `_id` or
`_row` is renamed with its column letter appended, so a cell can never shadow
the row's identity or address.

`row <id>` returns the single row with that id, searching every tab unless
`--tab` narrows it (ids are unique across the spreadsheet, so the tab is
optional). A tab with no header row – empty, or a helper one – is skipped, not
an error: it is simply not where the id lives. Finding the same id twice is a
data problem and stops with an error instead of a guess; `set` resolves the id
the same way before writing.

### Many operations at once (`batch`)

One process exchanges the key for a token once and reuses the session, so a
`batch` costs a single authentication and pools the calls themselves. The input
is a JSON list of operations against the one spreadsheet (`op` is `read` /
`records` / `search` / `row` / `set` / `update` / `append`; `label` is
optional), passed as a file path or on stdin (`-`):

```bash
python .agents/skills/run-gsheet-api/scripts/gsheet_client.py batch \
  <PM_PROJECT_SHEET_ID> tmp/ops.json --dry-run
```

- progress goes to **stderr**, the JSON result to **stdout**,
- each operation reports `ok` / `error` separately; a failure does not abort the
  rest unless `--stop-on-error` is given; exit code is `1` if any failed,
- with `--stop-on-error`, an operation of the same group that had already been
  planned but not yet written is reported as `skipped` – it was not attempted,
- **writes are planned before any of them executes** – ids resolved, columns
  validated, formula targets refused – and consecutive compatible writes then go
  out as a single all-or-nothing request. So an operation that cannot be carried
  out is reported without a partial write to replay, and `--dry-run` reports the
  ranges a write _would_ touch, not just an echo of the input,
- `--dry-run` therefore reads (it resolves every id) but never writes,
- a failing operation carries `error_class` – the API's own status
  (`PERMISSION_DENIED`, …) when the call failed, or what the operation itself
  refused (`NoSuchRow`, `AmbiguousId`, `UnknownColumn`, `FormulaTarget`,
  `IdColumn`) – and, where there is one, a `hint`,
- a lost connection aborts the batch (`"aborted": true`) instead of replaying
  the same failure for every remaining operation; `executed` says how far it
  got,
- writes in a batch follow `run-gsheet-writer` – `--dry-run` first, backup
  before that.

### What a batch costs

- **Reads**: every tab is read at most once per invocation, and all of them in
  one call – so resolving any number of ids over the whole spreadsheet costs one
  read (plus one for the tab list). `"tab"` in the operation narrows the read to
  that tab; it saves a little, and is no longer what keeps a batch cheap.
- **Writes**: consecutive writes of the same kind become one request. Reads stay
  where they are in the list, so an operation still sees what the operations
  before it wrote – and a read placed between two writes splits them into two
  requests. Group the writes together when the order does not matter, and keep
  all the columns of one row in **one** `set`.
- **Verification is free**: a write answers with the cells it stored, so
  `run-gsheet-writer` can check the result without reading the row back.

## Cache

Read results are cached per `.agents/rules/run.data-cache.md` (TTL ≤ 24 h),
under `tmp/gsheet-cache/`. Two consequences worth knowing:

- a spreadsheet is edited by people, so "the user is asking about something that
  just changed" is a normal reason to refresh,
- an `_id` from the cache stays valid, a `_row` does not – which is why a
  write goes through `set` / `row`, and those always read fresh
  (`run-gsheet-writer`).

## Error handling

- Missing or unreadable key file / timeout value → the script exits with a clear
  message, without the key contents.
- `404 NOT_FOUND` → the spreadsheet id is wrong **or** it is not shared with the
  service account; the API deliberately does not distinguish the two. Run
  `whoami` and share the spreadsheet with that address.
- `403 PERMISSION_DENIED` → either the Sheets API is not enabled for the
  service account's Google Cloud project (the message says so), or the account
  lacks the right: a read needs Viewer, a write needs Editor.
- `401 UNAUTHENTICATED` → the key was revoked or the service account deleted.
- `429 RESOURCE_EXHAUSTED` → quota; use the cache instead of repeating reads.
- `400 INVALID_ARGUMENT` on a range → the tab title or the A1 range is wrong;
  `tabs` lists the real titles.
- An empty `values` list is a legitimate answer (an empty tab or range), not a
  failure.
- `No row with id …` (`error_class: NoSuchRow`) → the id does not exist in the
  spreadsheet, or it sits in a tab whose header row the script could not find
  (an empty first row), or it is not in the first column of its row. The lookup
  covers every tab, listed in `## Sheet structure` or not, so an unlisted tab is
  never the reason. `Id … is not unique` (`AmbiguousId`) → the same id is in two
  tabs, which breaks the identity the whole integration rests on. Report it, do
  not pick one.
- `Column(s) … hold a formula` (`FormulaTarget`) → the cell the write names
  holds a formula, and a value write would replace it. Name a different column,
  or pass `--allow-formula-overwrite` if replacing it is genuinely intended.
  Columns the write does **not** name are never touched, formula or not.
- `Id … is already in use` / `… appears twice in the same append`
  (`DuplicateId`), `Row … has no id in its first cell` (`MissingId`) → an
  `append` would create a second row with an existing identity. Get a free id
  from `next-id` (`run-gsheet-writer`, "A new row needs a new id"); the check is
  skipped only with `--no-id-column`, for a tab whose first column is not an id.
- Read commands hold the read-only scope, so they cannot modify the spreadsheet
  even if a prompt asks them to; a write attempt fails on the token, not on
  good intentions.

## Related

- `run-gsheet-writer` – writing into the spreadsheet, after approval,
- `run-pm-project-answer-questions` – `qa` rows as a source of answers,
- `run-pm-plan-next`, `run-pm-tickets` – `todo` rows against the tickets in PM,
- `docs/pm-project-info.md` – `$PM_PROJECT_SHEET_ID` and `## Sheet structure`,
- `.agents/rules/run.data-cache.md`, `.agents/rules/run.secret-safety.md`,
- `docs/ai-agents.md` > `## Project management` – step 5, setting up the service account.
