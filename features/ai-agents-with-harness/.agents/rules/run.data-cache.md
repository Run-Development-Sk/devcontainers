---
description: >-
  Caching of data read from outside the repository in tmp/<source>-cache/
  (TTL max 24 h, forced refresh on request, invalidation after write, no write
  planned from cached data) and naming/cleanup of the helper outputs of the
  scripts, for all skills that read from Odoo via RPC or from the managed
  project's Google spreadsheet and Google document.
type: always_apply
trigger: always_on
---

# Rule: cache read data in `tmp/<source>-cache/`

A cross-cutting rule for all skills that read data from a source outside the
repository – Odoo over RPC (`run-odoo-rpc`), the managed project's Google
spreadsheet (`run-gsheet-api`) and its Google document (`run-gdoc-api`). Goal:
save API calls and speed up the agent's work, but never work with stale data.

> **Note:** The cache is stored in the **project's** `tmp/` folder (relative to
> the project root), **not** in the system `/tmp`. This folder is in
> `.gitignore` (`/tmp/*`, except `/tmp/.gitkeep`), so cache files are never
> committed.

## Rules

- **Any read response** may be cached (tasks, stages, tags, a ticket detail,
  the rows of a spreadsheet tab, and any dataset added in the future) – stored
  as JSON in the directory of its source: `tmp/odoo-rpc-cache/` for Odoo,
  `tmp/gsheet-cache/` for the Google spreadsheet, `tmp/gdoc-cache/` for the Google
  document.
- **The cache is valid for at most 24 hours.** Before using the cache, always
  check the file's last modification time; if it's older than 24 h, reload
  the data.
- If the user explicitly requests fresh data (e.g. "load the latest",
  "update the cache", "refresh"), the cache is **forcibly purged** and
  downloaded again. A question about something that has just changed is such a
  request even when the user does not spell it out – a Google spreadsheet in
  particular is edited by people at any time.
- Never read write operations (`create` / `write` / `update` / `append`) from
  the cache, and after a successful write, invalidate the related cache files.
- **A write is never planned from cached data** – re-read what it will
  overwrite first. In Odoo a stale `tag_ids` set silently drops a tag someone
  else added; in a Google spreadsheet a cached row number points at whatever row has
  meanwhile moved into that position, which is why a write addresses the row id
  and resolves it fresh.

## Naming convention – Odoo (`tmp/odoo-rpc-cache/`)

General pattern – applies to every dataset read from Odoo:

- `tmp/odoo-rpc-cache/[pm_project_]<dataset>_<YYYY-MM-DD>.json` – a list/dataset;
  `<dataset>` is the **plural** English name of what it holds (`tasks`,
  `stages`, `tags`, `users`, …),
- `tmp/odoo-rpc-cache/[pm_project_]<record>_<id>_<YYYY-MM-DD>.json` – detail of
  a single record; `<record>` is the **singular** name (`task`, `stage`, …).

The `pm_project_` prefix marks data of the managed project (`$PM_PROJECT_ID`
defined in `docs/pm-project-info.md`). **It follows the domain of the query, not
the intent**: a query filtered on `$PM_PROJECT_ID` – or a `read` of a record
belonging to it – gets the prefix, a query without that filter does not. So
tasks are cached as `pm_project_tasks_<date>.json`, stages as
`pm_project_stages_<date>.json` and a ticket detail as
`pm_project_task_<id>_<date>.json`, while instance-wide `project.tags` (read
with the domain `[]`) is `tags_<date>.json`.

The date in the filename serves as the first coarse validity filter; check the
exact TTL via the file's mtime.

## Naming convention – Google spreadsheet (`tmp/gsheet-cache/`)

- `tmp/gsheet-cache/pm_project_sheet_<tab>_<YYYY-MM-DD>.json` – the rows of one
  tab, where `<tab>` is its title in lowercase kebab-case,
- `tmp/gsheet-cache/pm_project_sheet_tabs_<YYYY-MM-DD>.json` – the tab list.

`<tab>` is folded to ASCII, so the same tab cannot end up cached under two
names: letters lose their diacritics and go lowercase, whitespace becomes a
single hyphen, and anything that is then neither a letter nor a digit is
dropped. So `Otázky AIS` → `otazky-ais`, `Q&A` → `qa`, `ToDo` → `todo`.

The whole spreadsheet is data of the managed project (`$PM_PROJECT_SHEET_ID`),
so the `pm_project_` prefix always applies here.

## Naming convention – Google document (`tmp/gdoc-cache/`)

- `tmp/gdoc-cache/pm_project_doc_<YYYY-MM-DD>.json` – the whole document
  (`$PM_PROJECT_DOC_ID`) as the API returns it (`raw`); `info`, `outline`,
  `text` and `search` run over that file with `--from-file` rather than being
  cached separately.

## Helper outputs of the scripts

A script that reads from Odoo, the spreadsheet or the document usually
redirects stderr
to a sidecar file. Derive its name from the dataset it belongs to, never from an
improvised counter (`e1.log`, `err3.log`, `eb.log`, …): the JSON
`<name>_<YYYY-MM-DD>.json` gets the log `<name>_err.log`, in the same directory
(`tmp/odoo-rpc-cache/pm_project_tasks_err.log`, `tmp/odoo-rpc-cache/tags_err.log`,
`tmp/gsheet-cache/pm_project_sheet_qa_err.log`).

**As soon as the script finishes, delete the log if it is empty.** An empty log
carries no information and only piles up. Keep it only while it holds an actual
error, and delete it once that error has been dealt with.
