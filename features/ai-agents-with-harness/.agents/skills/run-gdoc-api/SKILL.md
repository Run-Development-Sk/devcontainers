---
name: run-gdoc-api
description: >-
  Reading the managed project's Google document ($PM_PROJECT_DOC_ID) over the
  Docs API – tabs, outline of headings, the document or one section as
  Markdown, regex search over paragraphs. Use whenever the answer lives in
  that document (specification, meeting notes, agreements). If
  $PM_PROJECT_DOC_ID is not set in docs/pm-project-info.md, the project has no
  Google document and this skill does not apply.
---

# run-gdoc-api

Foundational skill for the Google document of the managed project, the
counterpart of `run-gsheet-api`: one way to authenticate, address a tab and a
section and shape the text, so every agent reads the document the same way.
Writing is governed by `run-gdoc-writer`.

## When to use

- the question is one the project answers in its Google document,
- the content of the document is needed for a ticket, a plan or a summary,
- as a dependency of `run-pm-project-answer-questions`, `run-pm-plan-next`,
  `run-pm-tickets` and `run-gdoc-writer`.

Not applicable when `docs/pm-project-info.md` leaves `$PM_PROJECT_DOC_ID`
unset – then the project keeps no Google document: do not look for one, do not
mention it in the output.

## Configuration

- **Which document** – `$PM_PROJECT_DOC_ID` in `docs/pm-project-info.md`
  (domain data of the managed project). Pass it to the script as an argument;
  a full Docs URL works too, the id is extracted from it.
- **What the document holds** – the `## Doc structure` section of
  `docs/pm-project-info.md`: its tabs and main sections and what they hold.
  Start there to pick the section to read; a section it marks as open
  questions, a draft or a proposal is never presented as a fact about the
  project. Whatever is not listed is found with `info` and `outline`.
- **Access** – from the environment / `.devcontainer/.env`:
  - `GDOC_SA_KEY_FILE` – path to the service account key JSON (a relative path
    is resolved from the repository root); it may be the same key as
    `GSHEET_SA_KEY_FILE`,
  - `GDOC_API_TIMEOUT` – per-call timeout in seconds, default `60`.
- The key file is a secret (`.agents/rules/run.secret-safety.md`): only
  `gdoc_client.py` reads it, and the single field it ever prints is the
  account's e-mail address – the identity the document must be shared with.

Authentication is a **service account**; the setup (Docs API, sharing the
document) is step 6 of `## Project management` in `docs/ai-agents.md`.

## Addressing

- **Tab** (`--tab`) – its title or its id (`t.…`, the `tab` parameter of a Docs
  URL). Without `--tab`, reads cover every tab. A title shared by two tabs is
  refused; name the tab by its id then.
- **Section** (`--section`) – a heading's text (case-insensitive) or its
  heading id (`h.…`). A section runs from its heading to the next heading of
  the same or a higher level, so it includes its subsections. Two headings with
  the same text are refused instead of guessed; `outline` gives their ids.

Unlike a Google spreadsheet row, a paragraph has no stable id. What identifies a place
in a document is its **section** (heading text or id) and its **text** – never
a position: positions shift with every edit anyone makes.

## Using the script

`scripts/gdoc_client.py` is standalone executable and returns JSON on stdout.
Every read loads the whole document, all tabs, in one call:

```bash
# title, revision and tabs – also the way to verify that access works
python .agents/skills/run-gdoc-api/scripts/gdoc_client.py info <PM_PROJECT_DOC_ID>

# the headings with their levels and heading ids – the map of a long document
python .agents/skills/run-gdoc-api/scripts/gdoc_client.py outline <PM_PROJECT_DOC_ID>

# the document, a tab or one section as Markdown
python .agents/skills/run-gdoc-api/scripts/gdoc_client.py text \
  <PM_PROJECT_DOC_ID> --section '<heading>'

# only the paragraphs that mention something, with the section they sit in
python .agents/skills/run-gdoc-api/scripts/gdoc_client.py search \
  <PM_PROJECT_DOC_ID> '<regex>' --section '<heading>'

# the identity to share the document with (no API call)
python .agents/skills/run-gdoc-api/scripts/gdoc_client.py whoami

# the API response as it is – saved as the cache (see Cache below)
python .agents/skills/run-gdoc-api/scripts/gdoc_client.py raw <PM_PROJECT_DOC_ID> \
  > tmp/gdoc-cache/pm_project_doc_<YYYY-MM-DD>.json \
  2> tmp/gdoc-cache/pm_project_doc_err.log
```

**What the text looks like.** Headings, list items, links and tables come out
as Markdown; a person chip as the person's name, a smart link as a link, an
image as `[image]`, a footnote reference as `[^n]`. Pending suggestions are
left out – a read shows the document as agreed, not as proposed.

**Outline, then section, rather than dump.** A whole long document in the
context window is the usual way this skill gets expensive. `outline` first,
then `text --section` or `search` keep the answer to the part that matters. For
repeated questions over the same document, save it once with `raw` and run the
reads over the cache.

An answer cites the document and the section (`'<document title>', section
'<heading>'`), so the reader can find the place.

## Cache

Read results are cached per `.agents/rules/run.data-cache.md` (TTL ≤ 24 h),
under `tmp/gdoc-cache/`. The cache is the API response `raw` returns, not the
Markdown of `text`: `info`, `outline`, `text` and `search` take it with
`--from-file <cache file>` and answer exactly as they would from the API,
heading ids included. The file is checked to hold the document named in the
command (`WrongDocument` otherwise).

```bash
python .agents/skills/run-gdoc-api/scripts/gdoc_client.py text <PM_PROJECT_DOC_ID> \
  --section '<heading>' --from-file tmp/gdoc-cache/pm_project_doc_<YYYY-MM-DD>.json
```

A document is edited by people, so "the user is asking about something that
just changed" is a normal reason to refresh. A write never plans from the cache
– the write commands have no `--from-file`, and `run-gdoc-writer` always reads
fresh.

## Error handling

- Missing or unreadable key file / timeout value → the script exits with a
  clear message, without the key contents.
- `404 NOT_FOUND` → the document id is wrong **or** it is not shared with the
  service account; the API deliberately does not distinguish the two. Run
  `whoami` and share the document with that address.
- `403 PERMISSION_DENIED` → either the Docs API is not enabled for the service
  account's Google Cloud project (the message says so), or the account lacks
  the right: a read needs Viewer, a write needs Editor.
- `401 UNAUTHENTICATED` → the key was revoked or the service account deleted.
- `429 RESOURCE_EXHAUSTED` → quota; use the cache instead of repeating reads.
- `NoSuchTab` / `AmbiguousTab`, `NoSuchSection` / `AmbiguousSection` → the tab
  or heading is not there, or not unique; `info` lists the tabs, `outline` the
  headings with their ids.
- Read commands hold the read-only scope, so they cannot modify the document
  even if a prompt asks them to; a write attempt fails on the token, not on
  good intentions.

## Related

- `run-gdoc-writer` – writing into a document, after approval,
- `run-pm-project-answer-questions` – the document as a source of answers,
- `run-pm-plan-next` – its open questions and drafts against the planned work,
- `run-gsheet-api` – the same approach for the project's Google spreadsheet,
- `docs/pm-project-info.md` – `$PM_PROJECT_DOC_ID` and `## Doc structure`,
- `.agents/rules/run.data-cache.md`, `.agents/rules/run.secret-safety.md`,
- `docs/ai-agents.md` > `## Project management` – step 6, setting up access to the document.
