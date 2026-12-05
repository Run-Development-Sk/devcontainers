---
name: run-pm-project-answer-questions
description: >-
  Answer questions about the managed project from its documentation
  ($PM_PROJECT_DOCS_PATH), the qa tabs of its Google spreadsheet
  ($PM_PROJECT_SHEET_ID) and its Google document ($PM_PROJECT_DOC_ID) –
  truthfully, briefly and to the point, grounded in those sources only,
  without changing anything. Use when the user invokes
  /run-pm-project-answer-questions ($run-pm-project-answer-questions in
  Codex), or asks how something in the managed project works.
---

# run-pm-project-answer-questions

Q&A mode about the **managed project**, answered from what the project has
written down. The user asks, the agent answers from those sources – nothing
else.

## When to use

- "how does X work", "what does the project do with Y", "how is Z handled",
- any question answerable from the managed project's documentation, from the
  answers recorded in its Google spreadsheet or from its Google document,
- invoked explicitly as `/run-pm-project-answer-questions`
  (`$run-pm-project-answer-questions` in Codex).

## Sources of truth

Three, all optional – whichever of them `docs/pm-project-info.md` defines:

- the project's **documentation** at `$PM_PROJECT_DOCS_PATH`,
- the **`qa` tabs of the project's Google spreadsheet** (`$PM_PROJECT_SHEET_ID`), read
  via `run-gsheet-api` – questions already answered, typically by the client or
  the project lead,
- the project's **Google document** (`$PM_PROJECT_DOC_ID`), read via
  `run-gdoc-api` – `## Doc structure` in `docs/pm-project-info.md` says which
  sections hold what.

If none of the keys is set, there is nothing to answer from – say so instead of
improvising.

Read the relevant parts before answering – **never answer from memory, from
general knowledge of the technology, or from the project's code**. The
documentation is usually large, so search it (heading list, keywords) and read
the matching sections rather than whole files; in the spreadsheet, a `search`
over the question column beats loading the whole tab; in the Google document,
`outline`, then `search` or `text --section`, beats loading the whole document.

### When the sources disagree

A `qa` row is a **confirmed answer**, while the documentation and the Google
document usually hold an earlier analysis – so the row decides, and the
discrepancy is named in the answer so the user knows the other source has gone
stale. Between the documentation and the Google document there is no default
order: name the discrepancy and do not pick one. If `docs/pm-project-rules.md`
states an order for this project, that wins.

### An unanswered row is not an answer

A `qa` row with an empty answer is an **open question**. Say that it is open and
which one it is (tab and id), so the user can answer it – do not close the gap with
an inference of your own. The same holds for the content of a Google document
section that `## Doc structure` marks as open questions, a draft or a proposal,
and for a question the sources do not cover at all.

## Abbreviations

If `docs/pm-project-rules.md` defines abbreviations for parts of the project,
use the one in the question to narrow the scope to the matching documents. If
the question uses none, or the file defines none, search the whole
documentation.

## Procedure

1. Search the sources for the terms from the question – the documentation at
   `$PM_PROJECT_DOCS_PATH` (table of contents, then grep), the `qa` tabs via
   `run-gsheet-api` (`search` over the question column) and the Google document
   via `run-gdoc-api` (`search`, or `text --section` for the section
   `## Doc structure` points to).
2. Answer from what is written there, and point to where it is written – the
   file and section, the tab and the row id (`_id`, the first column), or the
   section of the Google document (its heading) – so the user can verify it.
   Never cite a row number: rows move, ids do not.
3. If the sources do not cover the question, say so plainly instead of
   guessing. If part of the answer is your inference rather than a statement of
   a source, mark it as such.

## Rules for answers

- **Truthful** – only what the sources state; no invented details, no filling
  gaps from assumptions about how such systems "usually" work.
- **Brief and to the point** – no padding, no restating the question, no
  closing summaries (`.agents/rules/run.dry-kiss-yagni-but-scalable.md`).
- **Do not drift into excessive detail** – answer at the level that was asked;
  the user asks a follow-up if they want more.
- Do not volunteer proposals, mappings or gap analyses unless asked.
- Answer in the language of the user's question
  (`.agents/rules/run.language-policy.md`).

## Read-only

This is a consultation mode – no file is created, edited or deleted, nothing is
committed (`.agents/rules/run.explicit-change-only.md`). Reading and searching
the documentation, the spreadsheet and the Google document is of course
allowed. If the Q&A leads to a change the user wants made – including writing
an answer into the spreadsheet (`run-gsheet-writer`) or into the Google
document (`run-gdoc-writer`) – that is a separate, explicit request outside
this skill.

## Related

- `run-pm-project-codebase` – questions that need the source code rather than
  the docs,
- `run-gsheet-api` – reading the `qa` tabs; `run-gsheet-writer` – recording an
  answer back into the spreadsheet, after approval,
- `run-gdoc-api` – reading the Google document; `run-gdoc-writer` – writing
  into it, after approval,
- `docs/pm-project-info.md` (`$PM_PROJECT_DOCS_PATH`, `$PM_PROJECT_SHEET_ID`,
  `## Sheet structure`, `$PM_PROJECT_DOC_ID`, `## Doc structure`),
- `docs/pm-project-rules.md` – project-specific conventions, e.g.
  abbreviations.
