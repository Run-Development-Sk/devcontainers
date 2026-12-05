---
name: run-gdoc-writer
description: >-
  Safe write into the managed project's Google document ($PM_PROJECT_DOC_ID)
  – changing an exact piece of text and appending paragraphs to the end of a
  section – addressed by section and text, pinned to the revision that was
  reviewed, with a backup and --dry-run. Runs only after the user has approved
  the proposal.
---

# run-gdoc-writer

Skill for **write** operations on the managed project's Google document, built
on `run-gdoc-api`. The document is written by people; the agent only changes
what was agreed, in the sections that were agreed.

## When to use

- correcting or updating a specific piece of text (a date, a status, a figure,
  a sentence),
- appending paragraphs – a note, an answer, a new item, a new subsection with
  its heading – to the end of a section or of a tab.

Requires the document shared with the service account as **Editor** – with
Viewer the write fails on `403 PERMISSION_DENIED`. That is a sharing decision
for the user to make, not something to work around.

## Golden rule

Write **only after the user has explicitly approved** it
(`.agents/rules/run.explicit-change-only.md`); on a "propose" ("navrhni")
prompt, write nothing. The approval covers the text that was proposed – not the
neighbouring sentences that look wrong on the way.

## What is never written

- a section the user has not agreed to – `docs/pm-project-rules.md` is where a
  project states which sections the agent may write into,
- the text a person wrote is not rewritten into the agent's own wording –
  a `replace` changes the agreed piece, not the paragraph around it,
- **nothing is deleted beyond the replaced text, and nothing is moved** – no
  paragraph, section, table or tab is removed or reordered,
- formatting, tables, images, comments and suggestions are out of scope; an
  appended paragraph gets a named style (`NORMAL_TEXT`, `HEADING_1`…`6`, …) and
  nothing else,
- a paragraph with a **pending suggestion** – text suggested in or out, a
  suggested change of formatting, style or bullet – is refused
  (`error_class: PendingSuggestion`): a direct edit would interleave with it.
  For an `append` that is the paragraph the new ones are split from.
  The API cannot make suggestions itself – every write is a direct edit.
- text holding characters the API strips when it inserts them – control
  characters such as the CR of Windows line ends, and the Private Use Area – is
  refused (`error_class: StrippedCharacter`): every position counted after them
  would land on text nobody meant to touch.

## Address text, never positions

Positions in a document shift with every edit anybody makes, so a write names
**what** it changes, and the script works out **where** on a fresh read:

- `replace` names the exact current text, which must occur **once** in its
  scope and inside one paragraph. Too many matches fail with `AmbiguousText` –
  quote more of the surrounding text, or narrow it with `section`. The new text
  takes the formatting of the text it replaces. An empty `new` deletes the
  text. The text has to begin and end between whole characters – a letter
  with a combining accent, an emoji sequence or a flag is quoted whole, or the
  write is refused (`SplitsCharacter`).
- `append` adds paragraphs to the end of a section's **own** text, in front of
  its first subheading; without `section`, to the end of the tab. One
  operation may carry several paragraphs with their own styles – a heading and
  its body.

Every write carries the revision id of the read it was planned from, so the API
refuses it if anybody edited the document in between; `--expect-revision`
extends that guarantee back to the dry run the user reviewed.

## Procedure

1. **Build the operation list** – one operation per agreed change, with a
   `label` saying what it is (format below).
2. **Run `--dry-run`** and check what it reports: for a `replace`, the whole
   `paragraph` as it is and `paragraph_after` as it will be; for an `append`,
   the section, the paragraph it goes `after` and the new `paragraphs`. A
   missing or ambiguous text or section already fails here, without a single
   character written. Show the user this preview, not just the operation list.
3. **Back up** the dry-run output to
   `tmp/pm_project_doc_backup_<what>_<YYYY-MM-DD-HHMM>.json` – it holds the
   document id, the `revision_id` and every affected paragraph as it was.
   Deliberately **not** in `tmp/gdoc-cache/`, which is purged whenever the user
   asks for fresh data. Docs keeps its own version history for a person to roll
   back in the UI, but that restores whole document states; the backup is the
   precise way back to one sentence.
4. **Execute with `--expect-revision <revision_id from the dry run>`**. If the
   document changed since the preview, the write is refused
   (`RevisionChanged`) – run the dry run again and show the new preview instead
   of writing over somebody's fresh edit. A server error (5xx), a connection
   failure or an unreadable reply leaves `written` at `null`: the request may
   have been applied, so run the dry run again to see the document as it is,
   never repeat the write blindly.
5. **Verify** – each result carries `verified`, whether its tab now reads
   exactly as planned: the changed and the appended paragraphs as the dry run
   showed them, every other paragraph untouched and every heading keeping its
   heading id, which links and `h.…` addressing depend on (the script re-reads
   the document after the write). A `false` is reported to the user, not
   silently retried, with the first difference of each tab from
   `verify_mismatch` – it is also what an edit somebody made right after the
   write looks like; a `null` with `verify_error` means the write went through
   but the re-read failed. Either way, check the section with `text --section`
   (and with `outline` for a heading id).
6. **Invalidate the cache** for the document (`.agents/rules/run.data-cache.md`).

## Commands (via run-gdoc-api)

```bash
# change one exact piece of text, inside a section
python .agents/skills/run-gdoc-api/scripts/gdoc_client.py replace \
  <PM_PROJECT_DOC_ID> '<current text>' '<new text>' --section '<heading>' --dry-run

# append paragraphs (one per line) to the end of a section
python .agents/skills/run-gdoc-api/scripts/gdoc_client.py append \
  <PM_PROJECT_DOC_ID> '<text>' --section '<heading>' --style NORMAL_TEXT --dry-run

# many changes at once – dry run, then execute pinned to the reviewed revision
python .agents/skills/run-gdoc-api/scripts/gdoc_client.py batch \
  <PM_PROJECT_DOC_ID> tmp/pm_project_doc_ops.json --dry-run
python .agents/skills/run-gdoc-api/scripts/gdoc_client.py batch \
  <PM_PROJECT_DOC_ID> tmp/pm_project_doc_ops.json --expect-revision <revision_id>
```

The batch input is a JSON list; `tab`, `section` and `label` are optional:

```json
[
  {
    "op": "replace",
    "old": "due 30 June",
    "new": "due 15 July",
    "section": "Milestones",
    "label": "milestone date"
  },
  {
    "op": "append",
    "section": "Open questions",
    "label": "new question",
    "paragraphs": [
      { "text": "Import", "style": "HEADING_3" },
      { "text": "Who signs off the import?" }
    ]
  }
]
```

**A batch is all or nothing.** Every operation is planned first against the
same read; if any of them fails (`NoSuchText`, `AmbiguousText`,
`NoSuchSection`, `StrippedCharacter`, `SplitsCharacter`, `Overlap` – two
replaces touching the same text, …), nothing
is written and the rest are reported as `skipped`. The planned ones go out as a
single request, which the API applies whole or not at all.

## Related

- `run-gdoc-api` – transport, addressing, cache, error handling,
- `run-gsheet-writer`, `run-pm-ticket-writer` – the same write discipline on
  the Google spreadsheet and the Odoo side; `run-pm-ticket-writer` also records
  a document section as the origin of a ticket,
- `docs/pm-project-info.md` (`$PM_PROJECT_DOC_ID`), `docs/pm-project-rules.md`
  (which sections may be written),
- `.agents/rules/run.explicit-change-only.md`, `.agents/rules/run.data-cache.md`.
