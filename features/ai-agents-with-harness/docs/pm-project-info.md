# Managed project – basic info

Domain data of the managed project. This file is the **single source of truth**
for everything project-specific; agent artifacts (rules, skills, subagents) stay
generic and read the values from here.

Agent artifacts cite the keys below as `$PM_PROJECT_ID`, `$PM_PROJECT_NAME` and
so on – the notation is explained in `AGENTS.md`.

## Keys

Keep the format of the lines below stable – agents cite them literally. A key
that does not apply keeps its line with the value `–` (not used), so it is
visible that it was considered rather than forgotten.

- **PM_PROJECT_NAME:** `<name of the managed project>`
- **PM_PROJECT_ID:** `<id of the project in Odoo 19 CE PM>`
- **PM_PROJECT_PATH:** `–`
  – path to the source code of the project. Usually `.` – this project
  itself; another project's code can be linked under `_shared/` via
  `.devcontainer/docker-compose.yml` -> `Mount other shared local folders if
needed`.
- **PM_PROJECT_DOCS_PATH:** `–`
  – path to the project documentation (usually `$PM_PROJECT_PATH/docs`)
- **PM_PROJECT_BRANCH_PATTERN:** `[(ticket|tiket)-]<id>[(-|/)<suffix>]`
  – pattern of the git branch names in `$PM_PROJECT_PATH` that carry a ticket
  id (e.g. `ticket-<id>[-<suffix>]`). Not a regex – its own notation: `<id>`
  is the ticket id, any other `<name>` is arbitrary text, `[…]` is an optional
  part, `(a|b)` lists alternatives, and everything else is literal. `<id>`
  must be separated from a following `<name>` by a literal character. The
  pattern describes the whole branch name (without `origin/`). If not set
  (`–`), branches are not linked to tickets and the agent must not infer a
  ticket from a branch name.
- **PM_PROJECT_MASTER_TICKET:** `–`
  – id of the ticket holding the list of requirements. It is stateless: a
  top-level ticket in the `stateless` stage, outside the ticket hierarchy and
  never a parent (`.agents/rules/run.pm-rules.md`). If not set, no master
  ticket is used and the agent must not look for one or invent one.
- **PM_PROJECT_SHEET_ID:** `–`
  – id of the project's Google spreadsheet holding questions and answers and/or
  work items (a full Sheets URL works too, the id is the part after `/d/`). If
  not set, the project keeps no Google spreadsheet and the agent must not look for one.
  The tabs are described in `## Sheet structure` below.
- **PM_PROJECT_DOC_ID:** `–`
  – id of the project's Google document (specification, meeting notes,
  agreements, …; a full Docs URL works too, the id is the part after `/d/`).
  If not set, the project keeps no Google document and the agent must not look
  for one. Its content is described in `## Doc structure` below.
- **PM_AREA_TICKET_PREFIX:** `OBLASŤ:`
  – prefix of the names of area tickets – the top-level tickets that group the
  project's tickets into its main areas; an area ticket is named
  `<prefix> <area name>`. If not set, the project does not group its tickets
  into areas. The areas are described in `## Areas` below.

## Description

<What the project is about, what it is for, what technology it is built on.>

Following shortcuts can be used in communication:

- `ODOOPM` - project management Odoo 19 CE instance
- `GSHEET` - project management Google spreadsheet
- `GDOC` - project management Google document
- `MP`, `PMPROJECT` - managed project
- `AIS` - original/actual information system
- `NIS` - new information system

## Areas

The area tickets in Odoo PM (`$PM_AREA_TICKET_PREFIX`), e.g.
`OBLASŤ: 01 Analýza a riadenie projektu`.

<Optional list of the areas. If not listed, the agent loads the area tickets
from PM.>

## Work states

The stages of the project in Odoo PM (`stage_id`) in their order – the work
state of a ticket. Odoo PM holds the actual stages; this list adds their
meaning, which a stage cannot carry. Keep the format of the lines below –
agents cite them literally. The stage marked `stateless` holds the tickets
without a work state; the stage marked `released` means the work is done, so
a ticket in it no longer blocks the tickets depending on it. Nothing listed
means the agent loads the stages from PM and understands them from their
names.

- **`<stage name>`** (`<stateless|released>`) – `<what the work state means>`

E.g.:

```
- **`Stateless`** (`stateless`) – tickets without a work state, e.g. the area
  tickets; folded.
- **`Inbox`** – a new ticket, waiting to be worked on.
- **`In dev`** – work has started; a branch named per
  `$PM_PROJECT_BRANCH_PATTERN` (e.g. `<id>/<ticket-description>`) is created
  from `main`.
- **`Ready for CR & QA`** – work finished, waiting for code review and the
  developer QA.
- **`In CR & QA`** – code review and the developer QA in progress.
- **`CR & QA failed`** – code review or the developer QA failed, waiting for
  fixes. Optional – not used when the reviewer makes the fixes directly.
- **`Ready for PM QA`** – code review and the developer QA done, waiting for
  the project manager's QA.
- **`In PM QA`** – the project manager's QA in progress.
- **`PM QA failed`** – the project manager's QA failed, waiting for fixes.
- **`Ready for release`** – waiting to be merged into `main`.
- **`In release`** – merging into `main` in progress.
- **`Release failed`** – merging into `main` failed; new changes in `main`
  require fixes.
- **`Released`** (`released`) – done: implemented and merged into `main`.
  Deployment to production is not tracked by the stage. The customer's
  approval is marked by the Odoo `state` **Done** (`1_done`).
```

## Sheet structure

Tabs of the Google spreadsheet (`$PM_PROJECT_SHEET_ID`) and the role of their rows.
Two roles are understood:

- **qa** – questions and answers about the project; a row without an answer is
  an **open question**, not a fact,
- **todo** – work items, which may not have a ticket in PM yet.
- **info** - notes, hints and info for spreadsheet usage.

Rows are identified by the value in the **first column**, which is unique
across all tabs – that id is what answers cite and what tickets record, because
row numbers shift as rows are added. If a tab does not have such a column, say
so here.

Keep the format of the lines below – agents cite them literally. A tab that is
not listed here is read only when the user asks for it by name; if the columns
are not listed, the agent derives them from the header row. Which columns the
agent may write into belongs to `docs/pm-project-rules.md`.

- **`<tab title>`** (`<qa|todo|info>`) – `<columns>` – `<what the rows hold>`

E.g.:

```
- **`Vysvetlívky`** (`info`) - no specific columns, for the momen all info is included in first column
- **`AIS: Otázky a odpovede`** (`qa`) – `ID, Otázka, Odpoveď, ToDo` – questions and answers about the original/actual IS
- **`NIS: Otázky a odpovede`** (`qa`) – `ID, Otázka, Odpoveď, ToDo` – questions and answers about the new IS
- **`ToDo`** (`todo`) – `Tiket, Čo treba dorobiť` – things, which have been noted downd during the work on specific ticket to be possibly implemented in future but only after verification at customer side
```

<Nothing listed means the roles are unknown, not that they can be inferred:
the agent lists the tabs (`tabs`) and asks which are `qa` and which are `todo`.
It does not guess from the titles – the role decides whether a row counts as a
statement about the project or as an open question, and a wrong guess turns one
into the other.>

## Doc structure

Tabs and main sections of the Google document (`$PM_PROJECT_DOC_ID`) and what
they hold, so the agent knows where to look without reading the whole
document. A section is named by its heading exactly as it appears in the
document – that is how the agent addresses it and cites it in an answer. A
document with a single tab lists its sections directly, without the tab line.

Say here when a section holds something other than agreed facts – open
questions, drafts, proposals: the agent then does not present its content as a
statement about the project. Say also when the items of a section are
requirements that should each end up as a ticket (e.g. "each `HEADING_3` is
one requirement"): the agent then reports those that no ticket cites as its
origin.

Keep the format of the lines below – agents cite them literally. A tab or a
section that is not listed is still read when needed; the agent finds it via
`outline`. Which sections the agent may write into belongs to
`docs/pm-project-rules.md`.

- **`<tab title>`** – `<what the tab holds>`
  - **`<heading>`** – `<what the section holds>`

E.g.:

```
- **`Špecifikácia`** – functional specification of the new IS
  - **`Import dát`** – data migration from the AIS, field mapping; each `HEADING_3` is one requirement
  - **`Otvorené otázky`** – questions waiting for the customer; an item here is an open question, not a fact
- **`Zápisy zo stretnutí`** – meeting notes, newest first; each meeting is a `HEADING_2` with its date
```

<Nothing listed means the structure is unknown: the agent orients itself with
`info` (tabs) and `outline` (headings), and does not guess from a heading
whether its content is agreed or only proposed.>

## Notes

<Anything else the agent should know about the project. Project-specific
**rules** belong in `docs/pm-project-rules.md`, the course of the project in
`docs/pm-project-log.md`.>
