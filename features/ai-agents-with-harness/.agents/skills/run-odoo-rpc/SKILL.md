---
name: run-odoo-rpc
description: >-
  Connection and CRUD operations on Odoo 19 CE via the JSON-RPC API. Use
  whenever you need to read or write any Odoo model (project.task,
  project.project, project.task.type, project.tags, …).
---

# run-odoo-rpc

Foundational skill. Provides a unified, repeatable RPC layer that the other
skills build on. Goal: every agent calls Odoo the same way — same endpoint,
authentication, models, fields, and output format.

## When to use

- whenever you need to read/write data in Odoo,
- as a dependency for `run-pm-tickets`, `run-pm-ticket-writer`,
  `run-pm-plan-next`.

## Connection

- Transport: Odoo's JSON-RPC endpoint `/jsonrpc` — service `common` → `login`
  for the uid, then service `object` → `execute_kw` for every call.
- Configuration from the environment / `.devcontainer/.env`:
  - `ODOO_URL` – server URL,
  - `ODOO_API_KEY` – API key (used as the password),
  - `ODOO_DB` – database name,
  - `ODOO_USERNAME` – login,
  - `ODOO_RPC_TIMEOUT` – per-call timeout in seconds, default `180`.
    Raise it for a wide `search_read` or a write spanning hundreds of records;
    exceeding it aborts a batch, so treat it as "the server stopped answering".
  - `ODOO_LANG` – language of the call context, e.g. `sk_SK`. Applies to
    translatable fields (see below); unset means source `en_US` values.
- See the rule `.agents/rules/run.secret-safety.md` – never print the key or
  send it via arguments.

## Relevant models and fields

- `project.project` – projects; the managed one has id `$PM_PROJECT_ID`
  (defined in `docs/pm-project-info.md`).
- `project.task` – tickets. Common fields: `name`, `description`, `stage_id`,
  `tag_ids`, `user_ids`, `parent_id`, `child_ids`, `depend_on_ids`,
  `date_deadline`, `priority`.
- `project.task.type` – project stages (work states).
- `project.tags` – tags.

Convention: read `docs/pm-project-info.md` before the first call and filter
tasks with `["project_id", "=", <PM_PROJECT_ID>]`; always pass an explicit list
of fields (not all fields).

## Translatable fields

`project.project.name`, `project.tags.name` and `project.task.type.name` are
translatable: the record holds one value per language, and the untranslated
source language is `en_US`. `project.task.name` is not translatable, so tickets
are unaffected.

`execute_kw` builds the environment from the context it receives and does **not**
fall back to the RPC user's own language preference, so a call without
`context.lang` sees the `en_US` source value — even where the web client shows
a translation. `odoo_client.py` therefore puts `ODOO_LANG` into the context of
every call, which covers reads, `search` domains and writes alike. A record
renamed in the Slovak UI keeps its old `en_US` name, so with `ODOO_LANG` unset
such a record reads under the pre-rename name and does not match a domain on
the new one.

- to read the source text instead, override `ODOO_LANG` for the single
  invocation – a variable from the environment wins over `.env`:

  ```bash
  ODOO_LANG=en_US python .agents/skills/run-odoo-rpc/scripts/odoo_client.py \
    read project.project '[<id>]' '["name"]'
  ```

  That result belongs to a diagnosis, not to the cache: do not store it under
  the usual name from `.agents/rules/run.data-cache.md`, or the `en_US` values
  pass for valid cached data for the next 24 h.

- inside a `batch` the variable covers the whole process, so a per-operation
  language goes into that operation's own `kwargs` – an explicit `context.lang`
  from the caller wins over `ODOO_LANG`:

  ```json
  {"model": "project.tags", "method": "read", "args": [[<id>], ["name"]],
   "kwargs": {"context": {"lang": "en_US"}}}
  ```

- to see every stored translation of a field at once:

  ```bash
  python .agents/skills/run-odoo-rpc/scripts/odoo_client.py call project.project \
    get_field_translations '[[<id>],"name"]'
  ```

- a write also lands in the context language only. Renaming a record for every
  language means updating the source value too – either with
  `update_field_translations`, or by repeating the write under
  `ODOO_LANG=en_US`; otherwise the name stays language-dependent.
- an `ODOO_LANG` that is not an **active** language in the database is ignored
  silently and the source value comes back, so a typo looks exactly like the
  problem it is meant to prevent. Verify with
  `search_read res.lang '[]' '["code","name"]'`.

## Using the script

`scripts/odoo_client.py` is standalone executable and returns JSON on stdout:

```bash
# list of tasks of the managed project
python .agents/skills/run-odoo-rpc/scripts/odoo_client.py search_read project.task \
  '[["project_id","=",<PM_PROJECT_ID>]]' \
  '["id","name","stage_id","tag_ids","user_ids"]' --limit 100

# detail of a ticket
python .agents/skills/run-odoo-rpc/scripts/odoo_client.py read project.task \
  '[<id>]' '["name","description","child_ids"]'

# project stages (work states)
python .agents/skills/run-odoo-rpc/scripts/odoo_client.py search_read project.task.type \
  '[["project_ids","=",<PM_PROJECT_ID>]]' '["id","name","sequence"]' --order 'sequence asc'
```

Use the write commands `create` / `write` via the `run-pm-ticket-writer` skill
(only after the proposal has been approved).

### Arbitrary methods (`call`)

`search_read` / `read` / `create` / `write` cover the usual cases; anything else
goes through `call`:

```bash
python .agents/skills/run-odoo-rpc/scripts/odoo_client.py call project.task \
  message_unsubscribe '[[<id>],[7,14]]'
```

### Many operations at once (`batch`)

**Always use `batch` for more than a handful of operations.** One process
authenticates once and reuses the session, which is roughly 11× faster than
repeated CLI invocations (~0.2 s vs ~2.2 s per operation) – 107 separate calls
take about four minutes and hit agent command timeouts, while the same work as
a batch takes about twenty seconds.

The input is a JSON list of operations (`args`, `kwargs` and `label` optional),
passed as a file path or on stdin (`-`):

```bash
cat > tmp/ops.json <<'JSON'
[
  {"model": "project.task", "method": "write",
   "args": [[<id1>, <id2>], {"user_ids": [[6, 0, [<uid>]]]}], "label": "assign"},
  {"model": "project.task", "method": "message_unsubscribe", "args": [[<id>], [7, 14]]}
]
JSON

# validate and see what would run, without touching Odoo
python .agents/skills/run-odoo-rpc/scripts/odoo_client.py batch tmp/ops.json --dry-run

# execute
python .agents/skills/run-odoo-rpc/scripts/odoo_client.py batch tmp/ops.json
```

- progress goes to **stderr**, the JSON result to **stdout**, so the output
  stays pipeable,
- each operation reports `ok` / `error` separately; a failure does not abort the
  rest unless `--stop-on-error` is given,
- a failing operation also carries `error_class` (the server-side exception
  class), so a large batch can be triaged by cause — e.g.
  `... | jq -r '.results[] | select(.status=="error") | .error_class' | sort | uniq -c`;
  the full server traceback for each failure goes to stderr,
- a lost connection or a timeout aborts the batch immediately (`"aborted": true`
  in the summary) rather than replaying the same failure for every remaining
  operation; the partial result list is still returned, so `executed` tells you
  how far it got and the rest can be re-run,
- exit code is `1` if any operation failed,
- **run `--dry-run` first** for mass writes, and back up what you are about to
  overwrite (see `run-pm-ticket-writer`).

## Error handling

- Missing configuration → the script exits with a clear message (without the key
  value). A missing `.devcontainer/.env` looks the same, so check that it exists
  first – it is created per `.devcontainer/.env.init` and is never committed.
- Failed authentication → check DB/username/API key.
- Network timeout → retry; for reads, consider using the cache
  (`.agents/rules/run.data-cache.md`).
- Odoo errors arrive as structured JSON-RPC faults, so the message keeps the
  server-side exception class (`odoo.exceptions.AccessError`,
  `UserError`, `MissingError`, …) alongside the text. Read that class first —
  `AccessError` means the API key's user lacks the right, `MissingError` means
  the record id is gone, `UserError` is a business rule refusing the write.
- `null` in `result` is a normal reply, not a failure: methods such as
  `message_subscribe`, `message_unsubscribe` and most `action_*` return nothing
  on success. Treat a `"status": "ok"` batch entry with `"result": null` as done.
- Exception to the above: `read` and `search_read` **silently skip** ids that do
  not exist — Odoo omits them from the result instead of raising, so the output
  can be shorter than the list of ids asked for. Compare the counts; do not rely
  on an error. `write`, `unlink` and `call` do raise `MissingError` on a missing
  record.

## Related

- `.agents/rules/run.data-cache.md` – caching of read data (TTL ≤ 24 h).
- `.agents/rules/run.secret-safety.md` – safe handling of the API key.
- `docs/pm-project-info.md` – `$PM_PROJECT_ID` and the rest of the managed
  project's domain data.
