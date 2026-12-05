#!/usr/bin/env python3
"""Thin REST wrapper over the Google Sheets API v4.

Reads configuration from the environment / .devcontainer/.env. The service
account key is never printed and never passed via command-line arguments; the
only identity detail the script prints is the account's e-mail address, which
is what the spreadsheet has to be shared with.

Configuration variables:
  GSHEET_SA_KEY_FILE  – path to the service account key JSON (required)
  GSHEET_API_TIMEOUT  – per-call timeout in seconds (default 60)

The spreadsheet is addressed by an argument – its id, or a full Sheets URL from
which the id is extracted. It is domain data of the managed project, so it
lives in docs/pm-project-info.md ($PM_PROJECT_SHEET_ID), never in .env.

A row is identified by the value in the **first column** of its tab, which is
unique across the whole spreadsheet; every record carries it as `_id`. Row
numbers shift as people add rows, so they are only an address: `row` and `set`
resolve an id to its current row at the moment of the call.

A write only ever sends the cells it was asked to write: `set` splits the named
columns into contiguous ranges, so a column between two of them keeps whatever
it holds. A formula in a named cell is refused unless
`--allow-formula-overwrite` says otherwise, and `append` refuses a row whose
first cell is empty or holds an id the spreadsheet already uses (`next-id`
surveys them) unless `--no-id-column` says the tab has no id column.

An invocation that only reads authenticates with the read-only scope, so it
cannot modify the spreadsheet even when asked to; `update`, `append` and `set`
request the read-write scope. The process authenticates once and reuses the
session, so a `batch` run costs a single token exchange.

Requests are pooled wherever the API allows it: every tab is read at most once
per invocation and all of them in one `values:batchGet`, and consecutive writes
of a batch go out as one `values:batchUpdate`, which is all-or-nothing. So a
batch of any number of `set`s over one spreadsheet costs one read and one write
call, and the write answers with the stored cells – verifying it needs no read.

Usage (output is JSON on stdout, progress on stderr):
  python gsheet_client.py whoami
  python gsheet_client.py tabs <sheet>
  python gsheet_client.py read <sheet> <tab> --range A1:D20
  python gsheet_client.py records <sheet> gid:0 --limit 50
  python gsheet_client.py search <sheet> <tab> '<regex>' --columns question,answer
  python gsheet_client.py next-id <sheet>
  python gsheet_client.py row <sheet> <id>
  python gsheet_client.py set <sheet> <id> '{"answer":"yes","status":"done"}'
  python gsheet_client.py set <sheet> <id> '{"total":"7"}' --allow-formula-overwrite
  python gsheet_client.py update <sheet> <tab> C7 '[["done"]]'
  python gsheet_client.py append <sheet> <tab> '[["<new id>","b"]]'
  python gsheet_client.py batch <sheet> ops.json --dry-run

A tab is named by its title or as `gid:<number>` (the `gid` from the sheet URL).
Batch input is a JSON list of operations against the one spreadsheet; `label`
is optional and `op` is any of read / records / search / row / set / update /
append:

  [
    {"op": "set", "id": "142", "values": {"answer": "yes", "status": "done"},
     "label": "answer of 142"},
    {"op": "append", "tab": "ToDo", "values": [["new item", ""]]}
  ]
"""
import argparse
import json
import os
import re
import sys
from pathlib import Path
from urllib.parse import quote

import requests

ENV_FILE = Path(__file__).resolve().parents[4] / ".devcontainer" / ".env"

API_ROOT = "https://sheets.googleapis.com/v4/spreadsheets"

SCOPE_READ = "https://www.googleapis.com/auth/spreadsheets.readonly"
SCOPE_WRITE = "https://www.googleapis.com/auth/spreadsheets"

# Per-call ceiling in seconds. A whole tab comes back in one response, so the
# limit is about the API answering at all, not about the amount of data.
DEFAULT_TIMEOUT = 60

WRITE_OPS = ("update", "append", "set")

# How the API renders cell values it returns. Resolution and backups read
# FORMULA, which gives the cell's own content – a formula stays a formula and a
# number stays a number, so a value can be written back unchanged. Reads meant
# for a person keep FORMATTED_VALUE, which is what the spreadsheet shows.
RENDER_FORMATTED = "FORMATTED_VALUE"
RENDER_FORMULA = "FORMULA"

# Keys every record carries besides its columns; a header of the same name is
# renamed, so the row's identity and address cannot be shadowed by a cell.
RESERVED_KEYS = ("_id", "_row")

# A1 punctuation that stays literal in a URL path; everything else in a tab
# title gets percent-encoded (see `path_range`).
A1_SAFE = "!:'"

# Scope of the whole invocation, raised to read-write before the first call of a
# command that writes. The read-write scope also reads, which a `set` needs: it
# resolves the id over the same session it then writes with.
_SCOPE = SCOPE_READ

_SESSION = None

# Tab list per spreadsheet, and the shaped blocks the id resolution reads from,
# keyed by (spreadsheet, header row, tab title). Both live for the length of
# one invocation only, and a write drops or patches what it touched – see
# `resolve_index`.
_TABS: dict = {}
_TAB_INDEX: dict = {}

# Ids a planned `append` has claimed. Nothing is written until the group
# executes, so without this two appends of one batch could both pass the
# uniqueness check with the same new id.
_PENDING_IDS: set = set()


class GSheetApiError(RuntimeError):
    """An error reply from the Sheets API.

    `status` is the HTTP status, `reason` the API's own status string
    (`PERMISSION_DENIED`, `NOT_FOUND`, …) which is what callers should branch
    on, and `hint` the usual cause of that combination.
    """

    def __init__(self, status: int, body: str):
        self.status = status
        detail = {}
        try:
            detail = (json.loads(body) or {}).get("error") or {}
        except ValueError:
            detail = {}
        self.reason = detail.get("status") or ""
        self.message = detail.get("message") or body[:300] or f"HTTP {status}"
        self.hint = self._hint()
        super().__init__(f"{self.status} {self.reason}: {self.message}"
                         + (f" [{self.hint}]" if self.hint else ""))

    def _hint(self) -> str:
        if self.status == 404:
            return ("spreadsheet not found, or not shared with the service account – "
                    "the API hides both cases behind the same reply; run `whoami` and "
                    "share the spreadsheet with that address")
        if self.status == 403 and "has not been used in project" in self.message:
            return "the Sheets API is not enabled for the service account's Google Cloud project"
        if self.status == 403:
            return ("the service account may not do this – a read needs Viewer, "
                    "a write needs Editor on the spreadsheet")
        if self.status == 401:
            return "the service account key is invalid, revoked or deleted"
        if self.status == 429:
            return "API quota exceeded – retry later, and cache reads instead of repeating them"
        return ""


class OpError(RuntimeError):
    """A problem with one operation – an unknown id, a bad column, a formula in
    the target cell.

    Raised instead of exiting: a batch reports it against the operation that
    caused it and carries on with the rest, while a single command turns it into
    the process error. `error_class` is the machine-filterable label.
    """

    def __init__(self, message: str, error_class: str = ""):
        self.error_class = error_class
        super().__init__(message)


def load_env_file(path: Path) -> None:
    """Fill in missing variables from .env into os.environ (does not override existing ones)."""
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip())


def get_config() -> dict:
    load_env_file(ENV_FILE)
    key_file = os.environ.get("GSHEET_SA_KEY_FILE", "").strip()
    if not key_file:
        sys.exit("Missing configuration: GSHEET_SA_KEY_FILE")
    path = Path(key_file).expanduser()
    if not path.is_absolute():
        path = ENV_FILE.parents[1] / path
    if not path.is_file():
        sys.exit(f"Service account key file not found: {key_file}")
    raw_timeout = os.environ.get("GSHEET_API_TIMEOUT", "")
    if raw_timeout:
        try:
            timeout = int(raw_timeout)
        except ValueError:
            sys.exit(f"GSHEET_API_TIMEOUT must be a whole number of seconds, got {raw_timeout!r}.")
        if timeout <= 0:
            sys.exit("GSHEET_API_TIMEOUT must be greater than 0.")
    else:
        timeout = DEFAULT_TIMEOUT
    return {"key_file": path, "timeout": timeout}


def read_key_file(path: Path) -> dict:
    """Return the non-secret identity fields of the service account key."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as err:
        sys.exit(f"Service account key file is not valid JSON: {err}")
    if data.get("type") != "service_account":
        sys.exit("The key file is not a service account key (expected \"type\": \"service_account\"). "
                 "An OAuth client secret or an API key cannot authenticate this script.")
    missing = [k for k in ("client_email", "private_key") if not data.get(k)]
    if missing:
        sys.exit("Service account key file is incomplete, missing: " + ", ".join(missing))
    return {"client_email": data["client_email"], "project_id": data.get("project_id", "")}


def require_write_scope() -> None:
    """Raise the invocation's scope before the session is opened."""
    global _SCOPE
    if _SESSION is not None:
        raise RuntimeError("the scope must be raised before the first API call")
    _SCOPE = SCOPE_WRITE


def get_session():
    """Return the cached (cfg, http) pair, exchanging the key for a token on first use."""
    global _SESSION
    if _SESSION is None:
        cfg = get_config()
        try:
            from google.auth.transport.requests import AuthorizedSession
            from google.oauth2 import service_account
        except ImportError:
            sys.exit("The google-auth package is missing (it is in .devcontainer/requirements.txt): "
                     "pip install google-auth")
        credentials = service_account.Credentials.from_service_account_file(
            str(cfg["key_file"]), scopes=[_SCOPE])
        _SESSION = (cfg, AuthorizedSession(credentials))
    return _SESSION


def sheet_id_of(value: str) -> str:
    """Accept either a bare spreadsheet id or a full Sheets URL."""
    match = re.search(r"/spreadsheets/d/([A-Za-z0-9_-]+)", value)
    return match.group(1) if match else value.strip()


def api(method: str, path: str, params: dict | None = None,
        payload: dict | None = None):
    cfg, http = get_session()
    response = http.request(method, f"{API_ROOT}/{path}", params=params, json=payload,
                            timeout=cfg["timeout"])
    if response.status_code >= 400:
        raise GSheetApiError(response.status_code, response.text)
    if not response.content:
        return None
    try:
        return response.json()
    except ValueError:
        raise RuntimeError(
            f"The Sheets API did not return JSON (HTTP {response.status_code}): "
            f"{response.text[:200]}") from None


def path_range(sheet: str, title: str, cells: str = "", suffix: str = "") -> str:
    """URL path of a values request, with the A1 range percent-encoded.

    A tab title may hold characters that mean something else in a URL – `#`
    would start a fragment the server never receives, `?` a query string. The
    A1 punctuation itself stays readable; `suffix` (`:append`) is a method name,
    not part of the range, so it is appended after the encoding.
    """
    return f"{sheet}/values/{quote(a1(title, cells), safe=A1_SAFE)}{suffix}"


def column_letter(index: int) -> str:
    """0 -> A, 25 -> Z, 26 -> AA."""
    letters = ""
    index += 1
    while index:
        index, remainder = divmod(index - 1, 26)
        letters = chr(ord("A") + remainder) + letters
    return letters


def a1(title: str, cells: str = "") -> str:
    """Build an A1 range for a tab whose title may contain spaces or quotes."""
    quoted = "'" + title.replace("'", "''") + "'"
    return f"{quoted}!{cells}" if cells else quoted


def range_start_row(a1_range: str) -> int:
    """First sheet row of a range as the API echoes it back (`'Q&A'!A5:D20` -> 5)."""
    cells = a1_range.rsplit("!", 1)[-1]
    match = re.search(r"[A-Z]*(\d+)", cells.split(":", 1)[0])
    return int(match.group(1)) if match else 1


def range_start_column(a1_range: str) -> int:
    """First column of a range as the API echoes it back (`'Q&A'!C5:F20` -> 2)."""
    cells = a1_range.rsplit("!", 1)[-1]
    match = re.match(r"([A-Z]+)", cells.split(":", 1)[0])
    if not match:
        return 0
    index = 0
    for char in match.group(1):
        index = index * 26 + (ord(char) - ord("A") + 1)
    return index - 1


def list_tabs(sheet: str) -> dict:
    out = api("GET", sheet, params={"fields": "properties.title,sheets.properties"})
    return {
        "spreadsheet_id": sheet,
        "title": (out.get("properties") or {}).get("title", ""),
        "tabs": [
            {
                "title": props.get("title", ""),
                "gid": props.get("sheetId"),
                "rows": (props.get("gridProperties") or {}).get("rowCount"),
                "columns": (props.get("gridProperties") or {}).get("columnCount"),
            }
            for props in (s.get("properties") or {} for s in out.get("sheets") or [])
        ],
    }


def tabs_of(sheet: str) -> list:
    """Tab list of the spreadsheet, fetched once per process.

    The titles are the addresses every other call needs, and they only change
    when somebody renames a tab – which cannot happen mid-invocation without
    the write landing on a title the caller never asked for anyway.
    """
    if sheet not in _TABS:
        _TABS[sheet] = list_tabs(sheet)["tabs"]
    return _TABS[sheet]


def resolve_tab(sheet: str, tab: str) -> str:
    """Return the tab title; `gid:<number>` is looked up, a title is taken as given."""
    if not tab.startswith("gid:"):
        return tab
    try:
        gid = int(tab[4:])
    except ValueError:
        raise OpError(f"Invalid tab reference {tab!r} – expected gid:<number> or the tab title.",
                      "BadTabReference") from None
    tabs = tabs_of(sheet)
    for entry in tabs:
        if entry["gid"] == gid:
            return entry["title"]
    known = ", ".join(f"{t['title']} (gid:{t['gid']})" for t in tabs) or "none"
    raise OpError(f"No tab with gid {gid} in the spreadsheet. Tabs: {known}", "NoSuchTab")


def read_values(sheet: str, tab: str, cells: str = "") -> dict:
    """Values of a tab or range as the spreadsheet shows them."""
    title = resolve_tab(sheet, tab)
    out = api("GET", path_range(sheet, title, cells),
              params={"majorDimension": "ROWS", "valueRenderOption": RENDER_FORMATTED})
    return {"tab": title, "range": out.get("range", ""), "values": out.get("values") or []}


def read_many(sheet: str, titles: list) -> dict:
    """Read whole tabs in a single call, keyed by title.

    `values:batchGet` takes one `ranges` parameter per tab and answers in the
    same order, so looking an id up across the spreadsheet costs one request
    instead of one per tab. The ranges travel as query parameters, which are
    encoded for us. FORMULA rendering is what resolution needs: a cell comes
    back as its own content, so a formula is recognisable and a value written
    back is the value that was there.
    """
    if not titles:
        return {}
    out = api("GET", f"{sheet}/values:batchGet",
              params={"ranges": [a1(title) for title in titles],
                      "majorDimension": "ROWS",
                      "valueRenderOption": RENDER_FORMULA})
    answered = out.get("valueRanges") or []
    return {
        title: {"tab": title,
                "range": (answered[i] or {}).get("range", ""),
                "values": (answered[i] or {}).get("values") or []}
        for i, title in enumerate(titles) if i < len(answered)
    }


def unique_keys(raw: list, first_column: int = 0) -> list:
    """Header names made unique, without stealing a name another column owns.

    A duplicate – or a name colliding with `_id` / `_row` – gets its column
    letter appended, and the candidate is checked against every name in the
    header, so the rename cannot claim the name that really belongs to a later
    column.
    """
    taken = set(raw) | set(RESERVED_KEYS)
    keys: list[str] = []
    used: set = set()
    for index, name in enumerate(raw):
        letter = column_letter(first_column + index)
        key = name
        if key in RESERVED_KEYS or key in used:
            key = f"{name}_{letter}"
            while key in taken or key in used:
                key = f"{key}_{letter}"
            taken.add(key)
        used.add(key)
        keys.append(key)
    return keys


def shape_records(values: list, first_row: int, header_row: int = 0,
                  offset: int = 0, limit: int = 0, first_column: int = 0,
                  strict: bool = True) -> dict:
    """Turn a block of values into records keyed by a header row.

    Every record carries `_row`, the absolute sheet row it currently sits on,
    and – when the block starts at column A – `_id`, the value of the **first
    column**, the stable identity of the row, unique across the whole
    spreadsheet. A narrower range holds no first column to speak for identity,
    so its records carry no `_id`. A write addresses `_row`, but only after
    resolving `_id` again (see `find_row`), because rows move.

    With `strict` off, a block with no header row yields no records instead of
    failing: that is what scanning every tab for an id needs, where an empty or
    a headerless tab is simply not where the id lives.
    """
    header_row = header_row or first_row
    header_index = header_row - first_row
    if header_index < 0 or header_index >= len(values):
        if not strict:
            return {"header": [], "header_row": header_row, "total": 0, "records": []}
        raise OpError(f"Header row {header_row} is outside the loaded range "
                      f"(rows {first_row}–{first_row + len(values) - 1}).", "NoHeaderRow")
    raw = [str(cell).strip() or column_letter(first_column + index)
           for index, cell in enumerate(values[header_index])]
    keys = unique_keys(raw, first_column)
    records = []
    for row_number, row in enumerate(values[header_index + 1:], start=header_row + 1):
        if not any(str(cell).strip() for cell in row):
            continue
        record = {}
        if first_column == 0:
            record["_id"] = str(row[0]).strip() if row else ""
        record["_row"] = row_number
        for index, key in enumerate(keys):
            record[key] = row[index] if index < len(row) else ""
        for index in range(len(keys), len(row)):
            record[column_letter(first_column + index)] = row[index]
        records.append(record)
    total = len(records)
    if offset:
        records = records[offset:]
    if limit:
        records = records[:limit]
    return {"header": keys, "header_row": header_row, "total": total, "records": records}


def shape_block(block: dict, header_row: int = 0, offset: int = 0, limit: int = 0,
                strict: bool = True) -> dict:
    """Shape a `read_values` / `read_many` block, taking the origin of its own range."""
    return shape_records(block["values"], range_start_row(block["range"]),
                         header_row=header_row, offset=offset, limit=limit,
                         first_column=range_start_column(block["range"]), strict=strict)


def get_records(sheet: str, tab: str, cells: str = "", header_row: int = 0,
                offset: int = 0, limit: int = 0) -> dict:
    block = read_values(sheet, tab, cells)
    return {"tab": block["tab"], "range": block["range"],
            **shape_block(block, header_row=header_row, offset=offset, limit=limit)}


def resolve_index(sheet: str, titles: list, header_row: int = 0) -> dict:
    """Shaped blocks for `titles`, reading whatever is not indexed yet in one call.

    This is the read every id resolution goes through, so a batch pays for a
    tab once instead of once per operation. It renders FORMULA, which is what
    both a faithful write-back and a backup of the overwritten cells need. A
    write invalidates what it touched (`invalidate_index`, `patch_index`), so
    the index never answers with values a write of this invocation has changed.
    """
    missing = [t for t in titles if (sheet, header_row, t) not in _TAB_INDEX]
    if missing:
        blocks = read_many(sheet, missing)
        for title in missing:
            block = blocks.get(title) or {"tab": title, "range": a1(title), "values": []}
            _TAB_INDEX[(sheet, header_row, title)] = {
                "tab": block["tab"], "range": block["range"],
                **shape_block(block, header_row=header_row, strict=False)}
    return {t: _TAB_INDEX[(sheet, header_row, t)] for t in titles
            if (sheet, header_row, t) in _TAB_INDEX}


def invalidate_index(sheet: str, title: str) -> None:
    """Forget a tab, so the next resolution reads it again."""
    for key in [k for k in _TAB_INDEX if k[0] == sheet and k[2] == title]:
        del _TAB_INDEX[key]


def patch_index(sheet: str, title: str, row: int, values: dict) -> None:
    """Fold the cells a `set` has just written back into the index."""
    for key, block in _TAB_INDEX.items():
        if key[0] != sheet or key[2] != title:
            continue
        for record in block["records"]:
            if record["_row"] == row:
                record.update(values)


def find_row(sheet: str, row_id: str, tab: str = "", header_row: int = 0) -> dict:
    """Locate the single row whose first column holds `row_id`.

    Ids are unique across the whole spreadsheet, so the tab is optional; giving
    one narrows the read to it. Every tab is read at most once per invocation
    and all of them in a single call, so scanning the whole spreadsheet costs
    one request. A tab with no header row – empty, or a helper one – is skipped
    rather than fatal: it is simply not where the id lives. Finding the id twice
    is a data problem, not something to pick a winner for – it stops here.
    """
    wanted = str(row_id).strip()
    if not wanted:
        raise OpError("An empty id matches nothing – pass the value from the first column.",
                      "EmptyId")
    titles = [resolve_tab(sheet, tab)] if tab else [t["title"] for t in tabs_of(sheet)]
    blocks = resolve_index(sheet, titles, header_row)
    hits = []
    for title in titles:
        loaded = blocks.get(title)
        if not loaded:
            continue
        for record in loaded["records"]:
            if record.get("_id") == wanted:
                hits.append({"tab": loaded["tab"], "header": loaded["header"],
                             "header_row": loaded["header_row"], "record": record})
    if not hits:
        where = f"tab {tab!r}" if tab else "the spreadsheet"
        raise OpError(f"No row with id {wanted!r} in {where}.", "NoSuchRow")
    if len(hits) > 1:
        found = ", ".join(f"{h['tab']} row {h['record']['_row']}" for h in hits)
        raise OpError(f"Id {wanted!r} is not unique – found in {found}. "
                      f"Ids must be unique across the whole spreadsheet; fix the data first.",
                      "AmbiguousId")
    return hits[0]


def column_runs(indexes: list) -> list:
    """Group column indexes into maximal contiguous runs (`[1,2,4]` -> `[(1,2),(4,4)]`).

    A run only ever covers columns that are actually being written, so the cells
    between two named columns are never part of a write.
    """
    runs: list = []
    for index in sorted(set(indexes)):
        if runs and index == runs[-1][1] + 1:
            runs[-1][1] = index
        else:
            runs.append([index, index])
    return [(start, end) for start, end in runs]


def is_formula(value) -> bool:
    """Whether a cell read with FORMULA rendering holds a formula rather than a value.

    A cell an `ARRAYFORMULA` from elsewhere spills into reads back empty, so
    this recognises the formula's own cell, not the range it fills. That is why
    refusing a formula target is the second line of defence and building the
    ranges from named columns only (`column_runs`) is the first.
    """
    return isinstance(value, str) and value.startswith("=")


def plan_set(sheet: str, row_id: str, values: dict, tab: str = "",
             header_row: int = 0, allow_formula_overwrite: bool = False) -> dict:
    """Resolve `row_id` and turn `values` into the ranges a write would send.

    Nothing is written. Only named columns reach the ranges – contiguous ones
    share a range, a gap starts a new one – so a column the caller did not name
    keeps whatever it holds, formula, number or somebody else's edit. A formula
    in a *named* cell is refused instead of quietly replaced.
    """
    if not isinstance(values, dict) or not values:
        raise OpError('`set` expects a JSON object of column: value, e.g. {"answer":"yes"}.',
                      "NoValues")
    hit = find_row(sheet, row_id, tab, header_row)
    header, record = hit["header"], hit["record"]
    unknown = [key for key in values if key not in header]
    if unknown:
        raise OpError(f"Unknown column(s): {', '.join(unknown)}. Header: {', '.join(header)}",
                      "UnknownColumn")
    if header[0] in values:
        raise OpError(f"Column {header[0]!r} holds the row id – it identifies the row and is "
                      f"never overwritten.", "IdColumn")
    if not allow_formula_overwrite:
        formulas = [key for key in values if is_formula(record.get(key))]
        if formulas:
            raise OpError(
                f"Column(s) {', '.join(formulas)} of row {row_id!r} hold a formula "
                f"({'; '.join(str(record.get(key)) for key in formulas)}). A value write would "
                f"replace it – name a different column, or pass --allow-formula-overwrite "
                f'("allow_formula_overwrite": true in a batch) if that is intended.',
                "FormulaTarget")
    row = record["_row"]
    runs = []
    for start, end in column_runs([header.index(key) for key in values]):
        cells = (f"{column_letter(start)}{row}" if start == end
                 else f"{column_letter(start)}{row}:{column_letter(end)}{row}")
        names = [header[index] for index in range(start, end + 1)]
        runs.append({"range": a1(hit["tab"], cells), "columns": names,
                     "values": [[values[name] for name in names]]})
    return {"op": "set", "tab": hit["tab"], "id": record["_id"], "row": row,
            "columns": list(values), "runs": runs}


def plan_update(sheet: str, tab: str, cells: str, values: list) -> dict:
    """The ranges an `update` would send – the caller's own range, verbatim."""
    if not isinstance(values, list) or not values:
        raise OpError("`update` expects a JSON list of rows, e.g. [[\"done\"]].", "NoValues")
    title = resolve_tab(sheet, tab)
    return {"op": "update", "tab": title,
            "runs": [{"range": a1(title, cells), "columns": [], "values": values}]}


def plan_data(plans: list) -> list:
    """The `data` payload of one values:batchUpdate covering every plan, in order."""
    return [{"range": run["range"], "values": run["values"]}
            for plan in plans for run in plan["runs"]]


def values_batch_update(sheet: str, data: list, user_entered: bool = False,
                        include_values: bool = True) -> list:
    """Write any number of ranges – across rows and tabs – in a single request.

    The ranges travel in the body, so no tab title has to survive a URL, and the
    call is all-or-nothing: there is no state where some ranges landed and the
    rest did not. `valueInputOption` is a property of the request, so values
    meant to be stored raw and values meant to be parsed need two of them.
    """
    responses = api("POST", f"{sheet}/values:batchUpdate",
                    payload={"valueInputOption": "USER_ENTERED" if user_entered else "RAW",
                             "includeValuesInResponse": include_values,
                             "responseValueRenderOption": RENDER_FORMULA,
                             "data": data})
    return (responses or {}).get("responses") or []


def finish_plan(sheet: str, plan: dict, responses: list) -> dict:
    """Turn a plan plus what the API echoed back into the operation's result.

    `includeValuesInResponse` means the written cells come back with the write,
    so verifying one does not cost a read. The echoed values are also what the
    in-process index is updated with, so a later operation of the same batch
    resolves against the spreadsheet as it now is.
    """
    written: dict = {}
    updated = 0
    for run, response in zip(plan["runs"], responses):
        updated += response.get("updatedCells") or 0
        echoed = ((response.get("updatedData") or {}).get("values") or [[]])[0]
        for index, name in enumerate(run["columns"]):
            written[name] = echoed[index] if index < len(echoed) else run["values"][0][index]
    out = {"tab": plan["tab"],
           "ranges": [run["range"] for run in plan["runs"]],
           "updated_cells": updated}
    if plan["op"] == "set":
        patch_index(sheet, plan["tab"], plan["row"], written)
        out.update({"id": plan["id"], "row": plan["row"],
                    "columns": plan["columns"], "written": written})
    else:
        invalidate_index(sheet, plan["tab"])
    return out


def set_cells(sheet: str, row_id: str, values: dict, tab: str = "",
              header_row: int = 0, user_entered: bool = False,
              allow_formula_overwrite: bool = False) -> dict:
    """Write named columns of the row carrying `row_id`.

    The row is resolved fresh, so the write lands where the id is now, and only
    the named cells are sent.
    """
    plan = plan_set(sheet, row_id, values, tab, header_row, allow_formula_overwrite)
    responses = values_batch_update(sheet, plan_data([plan]), user_entered)
    return finish_plan(sheet, plan, responses)


def filter_records(records: list, pattern: str, columns: list | None = None,
                   case_sensitive: bool = False) -> list:
    try:
        regex = re.compile(pattern, 0 if case_sensitive else re.IGNORECASE)
    except re.error as err:
        raise OpError(f"Invalid regular expression {pattern!r}: {err}", "BadPattern") from None
    matched = []
    for record in records:
        cells = [
            value for key, value in record.items()
            if key not in RESERVED_KEYS and (not columns or key in columns)
        ]
        if any(regex.search(str(value)) for value in cells):
            matched.append(record)
    return matched


def search_records(sheet: str, tab: str, pattern: str, columns: list | None = None,
                   cells: str = "", header_row: int = 0, limit: int = 0,
                   case_sensitive: bool = False) -> dict:
    loaded = get_records(sheet, tab, cells, header_row=header_row)
    if columns:
        unknown = [c for c in columns if c not in loaded["header"]]
        if unknown:
            raise OpError(f"Unknown column(s): {', '.join(unknown)}. "
                          f"Header: {', '.join(loaded['header'])}", "UnknownColumn")
    matched = filter_records(loaded["records"], pattern, columns, case_sensitive)
    total = len(matched)
    if limit:
        matched = matched[:limit]
    return {
        "tab": loaded["tab"],
        "header": loaded["header"],
        "header_row": loaded["header_row"],
        "searched": loaded["total"],
        "matched": total,
        "records": matched,
    }


def update_values(sheet: str, tab: str, cells: str, values: list,
                  user_entered: bool = False) -> dict:
    """Overwrite the cells of an A1 range, exactly as given."""
    plan = plan_update(sheet, tab, cells, values)
    responses = values_batch_update(sheet, plan_data([plan]), user_entered)
    return finish_plan(sheet, plan, responses)


def existing_ids(sheet: str, header_row: int = 0) -> dict:
    """Every id in the spreadsheet, mapped to the tab and row holding it.

    Ids are unique across the whole spreadsheet, so this reads every tab – one
    call, and free once the invocation has resolved anything at all.
    """
    titles = [t["title"] for t in tabs_of(sheet)]
    found = {}
    for title, block in resolve_index(sheet, titles, header_row).items():
        for record in block["records"]:
            if record.get("_id"):
                found.setdefault(record["_id"], (title, record["_row"]))
    return found


def next_id(sheet: str, header_row: int = 0) -> dict:
    """Survey the ids in use, and the next numeric one where that is defensible.

    `candidate` is only offered when every id is numeric: for a mixed or
    non-numeric scheme there is no defensible next value, and inventing one is
    how a duplicate gets created. It is also above the highest id the
    spreadsheet holds *now*, which is not the highest ever used – see
    `run-gsheet-writer`, "A new row needs a new id".
    """
    found = existing_ids(sheet, header_row)
    numeric = sorted(int(value) for value in found if re.fullmatch(r"\d+", value))
    non_numeric = sorted(value for value in found if not re.fullmatch(r"\d+", value))
    by_tab: dict = {}
    for tab, _ in found.values():
        by_tab[tab] = by_tab.get(tab, 0) + 1
    return {
        "total": len(found),
        "by_tab": by_tab,
        "max_numeric": numeric[-1] if numeric else None,
        "candidate": str(numeric[-1] + 1) if numeric and not non_numeric else None,
        "non_numeric": non_numeric,
    }


def plan_append(sheet: str, tab: str, values: list, cells: str = "",
                no_id_column: bool = False, header_row: int = 0) -> dict:
    """The rows an `append` would add, with the tab resolved and the ids checked.

    The first cell of a new row is its id, and an id already in use – anywhere
    in the spreadsheet, or in another row of this same append – would break the
    identity every answer and ticket refers to. Checking costs the read of every
    tab, which a batch has paid for already. A tab whose first column is not an
    id (`## Sheet structure` has to say so) is appended with `no_id_column`.
    """
    if not isinstance(values, list) or not values:
        raise OpError("`append` expects a JSON list of rows, e.g. [[\"a\",\"b\"]].", "NoValues")
    title = resolve_tab(sheet, tab)
    if not no_id_column:
        taken = existing_ids(sheet, header_row)
        claimed: dict = {}
        for offset, row in enumerate(values, 1):
            new_id = str(row[0]).strip() if row else ""
            if not new_id:
                raise OpError(f"Row {offset} of the append has no id in its first cell. "
                              f"A new row needs a new id, unique across the spreadsheet "
                              f"(`next-id` surveys the ones in use); pass --no-id-column if "
                              f"this tab has no id column.", "MissingId")
            if new_id in taken:
                where, row_number = taken[new_id]
                raise OpError(f"Id {new_id!r} is already in use – {where} row {row_number}. "
                              f"Ids must be unique across the whole spreadsheet.", "DuplicateId")
            if new_id in _PENDING_IDS:
                raise OpError(f"Id {new_id!r} is already claimed by an earlier append of this "
                              f"batch.", "DuplicateId")
            if new_id in claimed:
                raise OpError(f"Id {new_id!r} appears twice in the same append – rows "
                              f"{claimed[new_id]} and {offset}.", "DuplicateId")
            claimed[new_id] = offset
        _PENDING_IDS.update(claimed)
    return {"op": "append", "tab": title, "cells": cells, "rows": values}


def append_rows(sheet: str, title: str, rows: list, cells: str = "",
                user_entered: bool = False) -> dict:
    """Add rows after the last used row of a tab, in one request."""
    out = api("POST", path_range(sheet, title, cells, ":append"),
              params={"valueInputOption": "USER_ENTERED" if user_entered else "RAW",
                      "insertDataOption": "INSERT_ROWS"},
              payload={"values": rows})
    invalidate_index(sheet, title)
    _PENDING_IDS.difference_update(str(row[0]).strip() for row in rows if row)
    updates = (out or {}).get("updates") or {}
    return {"tab": title,
            "updated_range": updates.get("updatedRange", ""),
            "updated_rows": updates.get("updatedRows", 0),
            "updated_cells": updates.get("updatedCells", 0)}


def append_values(sheet: str, tab: str, values: list, cells: str = "",
                  user_entered: bool = False, no_id_column: bool = False) -> dict:
    plan = plan_append(sheet, tab, values, cells, no_id_column)
    return append_rows(sheet, plan["tab"], plan["rows"], cells, user_entered)


def split_append_range(updated_range: str, counts: list) -> list:
    """Per-operation ranges inside the block a single append call wrote.

    The API answers one range for the whole block (`'ToDo'!A15:D17`); the
    operations kept their order and each knows how many rows it contributed, so
    the block divides back among them exactly.
    """
    head, _, cells = updated_range.rpartition("!")
    match = re.match(r"([A-Z]*)(\d+):([A-Z]*)(\d+)$", cells)
    if not match:
        return [updated_range] * len(counts)
    first_col, first_row, last_col, _ = match.groups()
    ranges = []
    row = int(first_row)
    for count in counts:
        ranges.append(f"{head}!{first_col}{row}:{last_col}{row + count - 1}"
                      if head else f"{first_col}{row}:{last_col}{row + count - 1}")
        row += count
    return ranges


def load_ops(source: str) -> list:
    """Read and validate the batch operation list from a file or stdin ('-')."""
    raw = sys.stdin.read() if source == "-" else Path(source).read_text(encoding="utf-8")
    try:
        ops = json.loads(raw)
    except json.JSONDecodeError as err:
        sys.exit(f"Batch input is not valid JSON: {err}")
    if not isinstance(ops, list):
        sys.exit("Batch input must be a JSON list of operations.")
    known = ("read", "records", "search", "row", "set", "update", "append")
    for i, op in enumerate(ops):
        if not isinstance(op, dict):
            sys.exit(f"Operation {i}: expected an object, got {type(op).__name__}.")
        if op.get("op") not in known:
            sys.exit(f"Operation {i}: 'op' must be one of {', '.join(known)}.")
        if op["op"] in ("row", "set"):
            if not str(op.get("id", "")).strip():
                sys.exit(f"Operation {i}: '{op['op']}' needs the row 'id'.")
        elif not isinstance(op.get("tab"), str) or not op["tab"]:
            sys.exit(f"Operation {i}: missing or non-string 'tab'.")
        if op["op"] == "set" and not isinstance(op.get("values"), dict):
            sys.exit(f"Operation {i}: 'set' needs 'values' as an object of column: value.")
        if op["op"] in ("update", "append") and not isinstance(op.get("values"), list):
            sys.exit(f"Operation {i}: '{op['op']}' needs 'values' as a list of rows.")
        if op["op"] == "update" and not op.get("range"):
            sys.exit(f"Operation {i}: 'update' needs the 'range' it writes into.")
        if op["op"] == "search" and not op.get("pattern"):
            sys.exit(f"Operation {i}: 'search' needs a 'pattern'.")
    return ops


def run_read(sheet: str, op: dict):
    """Execute one read operation."""
    kind = op["op"]
    if kind == "read":
        return read_values(sheet, op["tab"], op.get("range", ""))
    if kind == "records":
        return get_records(sheet, op["tab"], op.get("range", ""),
                           header_row=op.get("header_row", 0),
                           offset=op.get("offset", 0), limit=op.get("limit", 0))
    if kind == "search":
        return search_records(sheet, op["tab"], op["pattern"],
                              columns=op.get("columns"), cells=op.get("range", ""),
                              header_row=op.get("header_row", 0), limit=op.get("limit", 0),
                              case_sensitive=op.get("case_sensitive", False))
    return find_row(sheet, op["id"], op.get("tab", ""), header_row=op.get("header_row", 0))


def plan_write(sheet: str, op: dict) -> dict:
    """Plan one write operation without writing anything."""
    if op["op"] == "set":
        return plan_set(sheet, op["id"], op["values"], op.get("tab", ""),
                        header_row=op.get("header_row", 0),
                        allow_formula_overwrite=op.get("allow_formula_overwrite", False))
    if op["op"] == "update":
        return plan_update(sheet, op["tab"], op["range"], op["values"])
    return plan_append(sheet, op["tab"], op["values"], op.get("range", ""),
                       no_id_column=op.get("no_id_column", False),
                       header_row=op.get("header_row", 0))


def op_label(op: dict) -> str:
    return op.get("label") or " ".join(
        str(part) for part in (op["op"], op.get("id") or op.get("tab"), op.get("range"))
        if part)


def entry_of(index: int, operation: dict, status: str, **extra) -> dict:
    return {"index": index, "label": op_label(operation), "status": status, **extra}


def error_entry(index: int, operation: dict, err: Exception) -> dict:
    """One failed operation, labelled so a large batch can be filtered by cause."""
    entry = entry_of(index, operation, "error", error=str(err)[:500])
    if isinstance(err, (requests.ConnectionError, requests.Timeout)):
        # A dead socket is not this operation's fault; flag it so the batch stops
        # instead of replaying the same failure for every operation left.
        entry["error_class"] = type(err).__name__
        entry["aborted"] = True
    elif isinstance(err, GSheetApiError):
        # Machine-filterable across a large batch: group failures by the API's
        # own status instead of pattern-matching the message text.
        entry["error_class"] = err.reason or f"HTTP {err.status}"
        if err.hint:
            entry["hint"] = err.hint
    elif isinstance(err, OpError) and err.error_class:
        entry["error_class"] = err.error_class
    return entry


def op_family(op: dict) -> str:
    """What a batch may merge an operation with.

    Consecutive operations of the same family become a single request. Reads
    have no family, so they execute where they stand and an operation still sees
    what the operations before it wrote. `valueInputOption` is per request, and
    `append` addresses one tab, so both belong to the key.
    """
    parsed = bool(op.get("user_entered"))
    if op["op"] in ("set", "update"):
        return f"values:{parsed}"
    if op["op"] == "append":
        return f"append:{op['tab']}:{op.get('range', '')}:{parsed}"
    return ""


def group_ops(ops: list) -> list:
    """Split the operation list into runs of operations one request can carry."""
    groups: list = []
    for index, op in enumerate(ops):
        family = op_family(op)
        if family and groups and groups[-1]["family"] == family:
            groups[-1]["items"].append((index, op))
        else:
            groups.append({"family": family, "items": [(index, op)]})
    return groups


def dry_run_entry(index: int, op: dict, plan: dict | None, err: Exception | None) -> dict:
    """What a dry run reports: the ranges a write would touch, or why it cannot."""
    if err is not None:
        return error_entry(index, op, err)
    entry = entry_of(index, op, "dry-run", op=op["op"], tab=op.get("tab", ""),
                     id=op.get("id", ""), range=op.get("range", ""))
    if plan is not None:
        entry["tab"] = plan["tab"]
        if plan["op"] == "append":
            entry["rows"] = len(plan["rows"])
        else:
            entry["ranges"] = [run["range"] for run in plan["runs"]]
            entry["row"] = plan.get("row", "")
        entry["values"] = op["values"]
    return entry


def run_write_group(sheet: str, group: dict, dry_run: bool, stop_on_error: bool) -> list:
    """Plan every write of the group, then execute the ones that planned cleanly.

    Planning touches nothing, so an operation that cannot be carried out is
    reported with no part of the group written. What is left executes as one
    all-or-nothing request, which is why a replay can never duplicate half of it.
    """
    entries: list = []
    planned: list = []
    for index, op in group["items"]:
        try:
            plan = plan_write(sheet, op)
        except Exception as err:
            entries.append(dry_run_entry(index, op, None, err) if dry_run
                           else error_entry(index, op, err))
            if stop_on_error or entries[-1].get("aborted"):
                # Nothing of this group has been written yet, so the operations
                # already planned are reported as what they are: not attempted.
                entries.extend(entry_of(i, o, "skipped") for i, o, _ in planned)
                return sorted(entries, key=lambda entry: entry["index"])
            continue
        if dry_run:
            entries.append(dry_run_entry(index, op, plan, None))
        else:
            planned.append((index, op, plan))
    if not planned:
        return entries
    first_op = planned[0][1]
    parsed = bool(first_op.get("user_entered"))
    try:
        if first_op["op"] == "append":
            counts = [len(plan["rows"]) for _, _, plan in planned]
            out = append_rows(sheet, planned[0][2]["tab"],
                              [row for _, _, plan in planned for row in plan["rows"]],
                              planned[0][2]["cells"], parsed)
            ranges = split_append_range(out["updated_range"], counts)
            for (index, op, plan), rows, one in zip(planned, counts, ranges):
                entries.append(entry_of(index, op, "ok", result={
                    "tab": out["tab"], "updated_range": one, "updated_rows": rows,
                    "updated_cells": sum(len(row) for row in plan["rows"])}))
        else:
            plans = [plan for _, _, plan in planned]
            responses = values_batch_update(sheet, plan_data(plans), parsed)
            consumed = 0
            for index, op, plan in planned:
                mine = responses[consumed:consumed + len(plan["runs"])]
                consumed += len(plan["runs"])
                entries.append(entry_of(index, op, "ok",
                                        result=finish_plan(sheet, plan, mine)))
    except Exception as err:
        for index, op, _ in planned:
            entries.append(error_entry(index, op, err))
    return sorted(entries, key=lambda entry: entry["index"])


def report_progress(index: int, total: int, entry: dict) -> None:
    """Log progress to stderr, keeping stdout pure JSON. Errors are always shown."""
    if entry["status"] == "error" or total <= 25 or index % 10 == 0 or index == total:
        print(f"  [{index}/{total}] {entry['label']}: {entry['status']}", file=sys.stderr)


def run_batch(sheet: str, ops: list, stop_on_error: bool = False,
              dry_run: bool = False) -> dict:
    """Run every operation over a single authenticated session.

    Consecutive compatible writes are planned first – ids resolved, columns
    validated, formula targets refused – and then executed as one request, so a
    batch of writes costs one call per group instead of one per operation. Reads
    stay where they are in the list, so read-after-write still reads what the
    write left behind.
    """
    total = len(ops)
    results: list = []
    stopped = False
    for group in group_ops(ops):
        if group["family"]:
            entries = run_write_group(sheet, group, dry_run, stop_on_error)
        else:
            index, op = group["items"][0]
            if dry_run:
                entries = [dry_run_entry(index, op, None, None)]
            else:
                try:
                    entries = [entry_of(index, op, "ok", result=run_read(sheet, op))]
                except Exception as err:
                    entries = [error_entry(index, op, err)]
        results.extend(entries)
        for entry in entries:
            report_progress(entry["index"] + 1, total, entry)
        if any(entry.get("aborted") for entry in entries):
            done = results[-1]["index"] + 1
            print(f"Aborted at operation {done}/{total}: connection to the Sheets API lost. "
                  f"{total - done} operation(s) not attempted.", file=sys.stderr)
            stopped = True
        elif stop_on_error and any(entry["status"] == "error" for entry in entries):
            print(f"Stopped at operation {results[-1]['index'] + 1}/{total} after an error.",
                  file=sys.stderr)
            stopped = True
        if stopped:
            break
    return {
        "total": total,
        "executed": len(results),
        "ok": sum(1 for r in results if r["status"] == "ok"),
        "error": sum(1 for r in results if r["status"] == "error"),
        "skipped": sum(1 for r in results if r["status"] == "skipped"),
        "aborted": any(r.get("aborted") for r in results),
        "dry_run": dry_run,
        "results": results,
    }


def main() -> None:
    p = argparse.ArgumentParser(description="Google Sheets API CLI")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("whoami", help="identity of the configured service account (no API call)")

    tb = sub.add_parser("tabs", help="tabs of the spreadsheet; also verifies the access")
    tb.add_argument("sheet", help="spreadsheet id or URL")

    rv = sub.add_parser("read", help="raw values of a tab or of an A1 range")
    rv.add_argument("sheet")
    rv.add_argument("tab", help="tab title or gid:<number>")
    rv.add_argument("--range", default="", help="A1 range within the tab, e.g. A1:D50")

    rc = sub.add_parser("records", help="rows as records keyed by the header row")
    rc.add_argument("sheet")
    rc.add_argument("tab")
    rc.add_argument("--range", default="")
    rc.add_argument("--header-row", type=int, default=0,
                    help="sheet row holding the header (default: first row of the range)")
    rc.add_argument("--offset", type=int, default=0)
    rc.add_argument("--limit", type=int, default=0)

    se = sub.add_parser("search", help="records matching a regular expression")
    se.add_argument("sheet")
    se.add_argument("tab")
    se.add_argument("pattern", help="regular expression, case-insensitive by default")
    se.add_argument("--columns", default="", help="comma-separated header names to search in")
    se.add_argument("--range", default="")
    se.add_argument("--header-row", type=int, default=0)
    se.add_argument("--limit", type=int, default=0)
    se.add_argument("--case-sensitive", action="store_true")

    ni = sub.add_parser("next-id", help="survey the ids in use and the next numeric one")
    ni.add_argument("sheet")
    ni.add_argument("--header-row", type=int, default=0)

    rw = sub.add_parser("row", help="the single row whose first column holds an id")
    rw.add_argument("sheet")
    rw.add_argument("id", help="value from the first column, unique across the spreadsheet")
    rw.add_argument("--tab", default="", help="restrict the lookup to one tab")
    rw.add_argument("--header-row", type=int, default=0)

    st = sub.add_parser("set", help="write named columns of the row carrying an id")
    st.add_argument("sheet")
    st.add_argument("id")
    st.add_argument("values", help='JSON object of column: value, e.g. \'{"answer":"yes"}\'')
    st.add_argument("--tab", default="")
    st.add_argument("--header-row", type=int, default=0)
    st.add_argument("--user-entered", action="store_true",
                    help="let Sheets parse the values (dates, formulas) instead of storing them raw")
    st.add_argument("--allow-formula-overwrite", action="store_true",
                    help="write over a named cell that currently holds a formula")

    up = sub.add_parser("update", help="overwrite the cells of an A1 range")
    up.add_argument("sheet")
    up.add_argument("tab")
    up.add_argument("range", help="A1 range within the tab, e.g. C7 or C7:D7")
    up.add_argument("values", help="JSON list of rows, e.g. '[[\"done\",\"9123\"]]'")
    up.add_argument("--user-entered", action="store_true")

    ap = sub.add_parser("append", help="add rows after the last used row of a tab")
    ap.add_argument("sheet")
    ap.add_argument("tab")
    ap.add_argument("values", help="JSON list of rows")
    ap.add_argument("--range", default="",
                    help="A1 range whose table is appended to (default: the whole tab)")
    ap.add_argument("--user-entered", action="store_true")
    ap.add_argument("--no-id-column", action="store_true",
                    help="the tab's first column is not an id – skip the uniqueness check")

    bt = sub.add_parser("batch", help="run many operations over a single session")
    bt.add_argument("sheet")
    bt.add_argument("source", help="path to a JSON file with the operation list, or - for stdin")
    bt.add_argument("--stop-on-error", action="store_true",
                    help="abort after the first failing operation (default: continue)")
    bt.add_argument("--dry-run", action="store_true",
                    help="validate and echo the operations without executing them")

    a = p.parse_args()
    sheet = sheet_id_of(a.sheet) if getattr(a, "sheet", "") else ""
    try:
        out, exit_code = dispatch(p, a, sheet)
    except OpError as err:
        sys.exit(str(err))

    json.dump(out, sys.stdout, ensure_ascii=False, indent=2)
    sys.stdout.write("\n")
    sys.exit(exit_code)


def dispatch(p, a, sheet: str):
    exit_code = 0
    if a.cmd == "whoami":
        cfg = get_config()
        out = {"key_file": str(cfg["key_file"]), **read_key_file(cfg["key_file"])}
    elif a.cmd == "tabs":
        out = list_tabs(sheet)
    elif a.cmd == "read":
        out = read_values(sheet, a.tab, a.range)
    elif a.cmd == "records":
        out = get_records(sheet, a.tab, a.range, header_row=a.header_row,
                          offset=a.offset, limit=a.limit)
    elif a.cmd == "search":
        columns = [c.strip() for c in a.columns.split(",") if c.strip()]
        out = search_records(sheet, a.tab, a.pattern, columns=columns, cells=a.range,
                             header_row=a.header_row, limit=a.limit,
                             case_sensitive=a.case_sensitive)
    elif a.cmd == "next-id":
        out = next_id(sheet, header_row=a.header_row)
    elif a.cmd == "row":
        out = find_row(sheet, a.id, a.tab, header_row=a.header_row)
    elif a.cmd == "set":
        require_write_scope()
        out = set_cells(sheet, a.id, json.loads(a.values), a.tab,
                        header_row=a.header_row, user_entered=a.user_entered,
                        allow_formula_overwrite=a.allow_formula_overwrite)
    elif a.cmd == "update":
        require_write_scope()
        out = update_values(sheet, a.tab, a.range, json.loads(a.values),
                            user_entered=a.user_entered)
    elif a.cmd == "append":
        require_write_scope()
        out = append_values(sheet, a.tab, json.loads(a.values), a.range,
                            user_entered=a.user_entered, no_id_column=a.no_id_column)
    elif a.cmd == "batch":
        ops = load_ops(a.source)
        if not a.dry_run and any(op["op"] in WRITE_OPS for op in ops):
            require_write_scope()
        out = run_batch(sheet, ops, stop_on_error=a.stop_on_error, dry_run=a.dry_run)
        exit_code = 1 if out["error"] else 0
    else:  # pragma: no cover
        p.error("unknown command")
    return out, exit_code


if __name__ == "__main__":
    main()
