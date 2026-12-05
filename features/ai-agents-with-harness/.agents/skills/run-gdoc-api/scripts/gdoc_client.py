#!/usr/bin/env python3
"""Thin REST wrapper over the Google Docs API v1.

Reads configuration from the environment / .devcontainer/.env. The service
account key is never printed and never passed via command-line arguments; the
only identity detail the script prints is the account's e-mail address, which
is what the document has to be shared with.

Configuration variables:
  GDOC_SA_KEY_FILE  – path to the service account key JSON (required)
  GDOC_API_TIMEOUT  – per-call timeout in seconds (default 60)

The document is addressed by an argument – its id, or a full Docs URL from
which the id is extracted. It is domain data of the managed project, so it
lives in docs/pm-project-info.md ($PM_PROJECT_DOC_ID), never in .env.

A document is read whole – every tab in one call – and shaped into paragraphs
that know their tab and their section, the chain of headings above them. A tab
is named by its title or its id (`t.…`, the `tab` parameter of a Docs URL), a
section by its heading text or its heading id (`h.…`).

Writes address text, never positions: `replace` names the exact text it
changes, which must occur once in its scope and inside one paragraph, and
`append` adds paragraphs at the end of a section or of a tab. Positions are
computed from a fresh read, and the write carries the revision id of that read,
so the API refuses it if anybody edited the document in between. All writes of
one invocation go out as a single all-or-nothing request, and an operation that
cannot be planned stops the request before anything is written.

An invocation that only reads authenticates with the read-only scope, so it
cannot modify the document even when asked to; `replace`, `append` and `batch`
request the read-write scope, their dry run included.

`raw` prints the API response as it is, and `info`, `outline`, `text` and
`search` take such a saved response with `--from-file` instead of calling the
API, which is how they run over the cache. Writes have no such option: they
are always planned from a fresh read.

Usage (output is JSON on stdout):
  python gdoc_client.py whoami
  python gdoc_client.py raw <doc> > saved.json
  python gdoc_client.py outline <doc> --from-file saved.json
  python gdoc_client.py info <doc>
  python gdoc_client.py outline <doc> --tab '<tab>'
  python gdoc_client.py text <doc> --section '<heading>'
  python gdoc_client.py search <doc> '<regex>' --section '<heading>'
  python gdoc_client.py replace <doc> '<old text>' '<new text>' --dry-run
  python gdoc_client.py append <doc> '<line>' --section '<heading>' --style NORMAL_TEXT
  python gdoc_client.py batch <doc> ops.json --dry-run
  python gdoc_client.py batch <doc> ops.json --expect-revision <revision id>

Batch input is a JSON list of write operations against the one document;
`label`, `tab` and `section` are optional:

  [
    {"op": "replace", "old": "due 30 June", "new": "due 15 July",
     "section": "Milestones", "label": "milestone date"},
    {"op": "append", "section": "Open questions",
     "paragraphs": [{"text": "Who signs off the import?", "style": "NORMAL_TEXT"}]}
  ]
"""
import argparse
import json
import os
import re
import sys
from pathlib import Path

import requests

ENV_FILE = Path(__file__).resolve().parents[4] / ".devcontainer" / ".env"

API_ROOT = "https://docs.googleapis.com/v1/documents"

SCOPE_READ = "https://www.googleapis.com/auth/documents.readonly"
SCOPE_WRITE = "https://www.googleapis.com/auth/documents"

# Per-call ceiling in seconds. A whole document comes back in one response, so
# the limit is about the API answering at all, not about the amount of data.
DEFAULT_TIMEOUT = 60

WRITE_COMMANDS = ("replace", "append", "batch")
WRITE_OPS = ("replace", "append")

# How pending suggestions appear in a read. A read for a person shows the
# document without them – what has actually been agreed. A read that plans a
# write shows them inline, because that is the index space the write applies to.
VIEW_READ = "PREVIEW_WITHOUT_SUGGESTIONS"
VIEW_WRITE = "SUGGESTIONS_INLINE"

# Heading styles and their level in the section tree; TITLE sits above
# HEADING_1. Any other style is body text and never bounds a section.
HEADING_LEVELS = {"TITLE": 0, **{f"HEADING_{n}": n for n in range(1, 7)}}

# Paragraph styles an appended paragraph may get.
STYLES = ("NORMAL_TEXT", "SUBTITLE", *HEADING_LEVELS)

# Character emphasis an appended paragraph would otherwise inherit from the
# text it is inserted after – a link above all. Fonts and colours are kept, so
# the new text looks like the rest of the document.
RESET_TEXT_FIELDS = "link,bold,italic,underline,strikethrough"

# Stand-in for a paragraph element that is not text – a person chip, an image,
# a footnote reference. It keeps one character per document position, so text
# offsets map back to document indexes, and text typed by a caller never
# matches across it.
OBJECT_CHAR = "\ufffc"

# Characters the API strips from inserted text. Counted in a write, they would
# put every request planned after them off by their number \u2013 onto text nobody
# meant to touch.
STRIPPED_CHARS = re.compile("[\u0000-\u0008\u000c-\u001f\ue000-\uf8ff]")

# Where a read with suggestions inline lists the pending ones \u2013 on a paragraph
# element (text suggested in, out or restyled) and on the paragraph itself (its
# style, its bullet, an object anchored to it).
SUGGESTION_KEYS = ("suggestedInsertionIds", "suggestedDeletionIds", "suggestedTextStyleChanges",
                   "suggestedParagraphStyleChanges", "suggestedBulletChanges",
                   "suggestedPositionedObjectIds")

# Scope of the whole invocation, raised to read-write before the first call of
# a command that writes.
_SCOPE = SCOPE_READ

_SESSION = None


class GDocApiError(RuntimeError):
    """An error reply from the Docs API.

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

    @property
    def revision_changed(self) -> bool:
        """The write was refused because the document changed after it was read."""
        return self.status == 400 and "revision" in self.message.lower()

    def _hint(self) -> str:
        if self.status == 404:
            return ("document not found, or not shared with the service account – "
                    "the API hides both cases behind the same reply; run `whoami` and "
                    "share the document with that address")
        if self.status == 403 and "has not been used in project" in self.message:
            return "the Docs API is not enabled for the service account's Google Cloud project"
        if self.status == 403:
            return ("the service account may not do this – a read needs Viewer, "
                    "a write needs Editor on the document")
        if self.revision_changed:
            return "the document changed after it was read – run the dry run again"
        if self.status == 401:
            return "the service account key is invalid, revoked or deleted"
        if self.status == 429:
            return "API quota exceeded – retry later, and cache reads instead of repeating them"
        return ""


class OpError(RuntimeError):
    """A problem with one operation – text not found, an unknown section.

    Raised instead of exiting: a batch reports it against the operation that
    caused it, while a single read command turns it into the process error.
    `error_class` is the machine-filterable label.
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
    key_file = os.environ.get("GDOC_SA_KEY_FILE", "").strip()
    if not key_file:
        sys.exit("Missing configuration: GDOC_SA_KEY_FILE")
    path = Path(key_file).expanduser()
    if not path.is_absolute():
        path = ENV_FILE.parents[1] / path
    if not path.is_file():
        sys.exit(f"Service account key file not found: {key_file}")
    raw_timeout = os.environ.get("GDOC_API_TIMEOUT", "")
    if raw_timeout:
        try:
            timeout = int(raw_timeout)
        except ValueError:
            sys.exit(f"GDOC_API_TIMEOUT must be a whole number of seconds, got {raw_timeout!r}.")
        if timeout <= 0:
            sys.exit("GDOC_API_TIMEOUT must be greater than 0.")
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


def doc_id_of(value: str) -> str:
    """Accept either a bare document id or a full Docs URL."""
    match = re.search(r"/document/d/([A-Za-z0-9_-]+)", value)
    return match.group(1) if match else value.strip()


def api(method: str, path: str, params: dict | None = None, payload: dict | None = None):
    cfg, http = get_session()
    response = http.request(method, f"{API_ROOT}/{path}", params=params, json=payload,
                            timeout=cfg["timeout"])
    if response.status_code >= 400:
        raise GDocApiError(response.status_code, response.text)
    if not response.content:
        return None
    try:
        return response.json()
    except ValueError:
        raise RuntimeError(
            f"The Docs API did not return JSON (HTTP {response.status_code}): "
            f"{response.text[:200]}") from None


def utf16_len(text: str) -> int:
    """Length in UTF-16 code units – the unit of every document index."""
    return len(text.encode("utf-16-le")) // 2


def flatten_tabs(tabs: list | None, level: int = 0) -> list:
    """Every tab of the document in reading order, a child tab after its parent."""
    flat = []
    for tab in tabs or []:
        props = tab.get("tabProperties") or {}
        body = (tab.get("documentTab") or {})
        flat.append({"tab_id": props.get("tabId", ""), "title": props.get("title", ""),
                     "level": level,
                     "content": (body.get("body") or {}).get("content") or [],
                     "lists": body.get("lists") or {}})
        flat.extend(flatten_tabs(tab.get("childTabs"), level + 1))
    return flat


def paragraphs_of(content: list, in_table: bool = False):
    """Every paragraph of a body, table cells included, in document order.

    A table of contents is skipped: it only repeats the headings.
    """
    for element in content:
        if "paragraph" in element:
            yield element, in_table
        elif "table" in element:
            for row in element["table"].get("tableRows") or []:
                for cell in row.get("tableCells") or []:
                    yield from paragraphs_of(cell.get("content") or [], True)


def paragraph_chars(element: dict) -> tuple:
    """Plain text of a paragraph, the document index of each character, and
    whether it carries a pending suggestion.

    Indexes count UTF-16 code units, as the API does, so a character outside
    the Basic Multilingual Plane advances them by two. An element that is not
    text takes OBJECT_CHAR for each position it occupies.
    """
    chars: list = []
    indexes: list = []
    suggested = any(element["paragraph"].get(key) for key in SUGGESTION_KEYS)
    for part in element["paragraph"].get("elements") or []:
        start = part.get("startIndex", 0)
        run = part.get("textRun")
        detail = run if run is not None else next(
            (value for value in part.values() if isinstance(value, dict)), {})
        if any(detail.get(key) for key in SUGGESTION_KEYS):
            suggested = True
        if run is not None:
            position = start
            for char in run.get("content", ""):
                chars.append(char)
                indexes.append(position)
                position += utf16_len(char)
        else:
            for position in range(start, part.get("endIndex", start + 1)):
                chars.append(OBJECT_CHAR)
                indexes.append(position)
    return "".join(chars), indexes, suggested


def render_part(part: dict) -> str:
    """One paragraph element as Markdown text."""
    if "textRun" in part:
        run = part["textRun"]
        text = run.get("content", "").replace("\u000b", "\n")
        url = ((run.get("textStyle") or {}).get("link") or {}).get("url")
        body = text.rstrip("\n")
        return f"[{body}]({url}){text[len(body):]}" if url and body.strip() else text
    if "person" in part:
        props = part["person"].get("personProperties") or {}
        return props.get("name") or props.get("email") or ""
    if "richLink" in part:
        props = part["richLink"].get("richLinkProperties") or {}
        return f"[{props.get('title') or props.get('uri', '')}]({props.get('uri', '')})"
    if "dateElement" in part:
        return (part["dateElement"].get("dateElementProperties") or {}).get("displayText", "")
    if "footnoteReference" in part:
        return f"[^{part['footnoteReference'].get('footnoteNumber', '')}]"
    if "inlineObjectElement" in part:
        return "[image]"
    if "equation" in part:
        return "[equation]"
    return ""


def render_inline(element: dict) -> str:
    """The text of a paragraph as Markdown, without its block prefix."""
    parts = element["paragraph"].get("elements") or []
    return "".join(render_part(part) for part in parts).rstrip("\n")


def is_ordered(lists: dict, bullet: dict) -> bool:
    levels = (((lists.get(bullet.get("listId", "")) or {}).get("listProperties") or {})
              .get("nestingLevels") or [])
    nesting = bullet.get("nestingLevel", 0)
    glyph = levels[nesting].get("glyphType", "") if nesting < len(levels) else ""
    return glyph not in ("", "GLYPH_TYPE_UNSPECIFIED", "NONE")


def render_paragraph(element: dict, lists: dict) -> str:
    """A paragraph as one Markdown block – a heading, a list item or plain text."""
    text = render_inline(element)
    if not text.strip():
        return ""
    para = element["paragraph"]
    style = (para.get("paragraphStyle") or {}).get("namedStyleType", "NORMAL_TEXT")
    if style in HEADING_LEVELS:
        return "#" * max(HEADING_LEVELS[style], 1) + " " + text
    bullet = para.get("bullet")
    if bullet:
        marker = "1." if is_ordered(lists, bullet) else "-"
        return "  " * bullet.get("nestingLevel", 0) + f"{marker} {text}"
    return text


def render_table(table: dict, lists: dict) -> str:
    """A table as a Markdown table, its first row taken as the header."""
    rows = []
    for row in table.get("tableRows") or []:
        cells = []
        for cell in row.get("tableCells") or []:
            parts = [render_paragraph(element, lists)
                     for element, _ in paragraphs_of(cell.get("content") or [])]
            cells.append("<br>".join(p for p in parts if p)
                         .replace("|", "\\|").replace("\n", "<br>"))
        rows.append("| " + " | ".join(cells) + " |")
    if rows:
        width = len(table["tableRows"][0].get("tableCells") or [])
        rows.insert(1, "|" + " --- |" * width)
    return "\n".join(rows)


def render_range(tab: dict, start: int, end: int) -> str:
    """The top-level blocks of a tab that start inside [start, end), as Markdown."""
    chunks: list = []
    for element in tab["content"]:
        if not start <= element.get("startIndex", 0) < end:
            continue
        if "paragraph" in element:
            text = render_paragraph(element, tab["lists"])
            if text:
                chunks.append((bool(element["paragraph"].get("bullet")), text))
        elif "table" in element:
            chunks.append((False, render_table(element["table"], tab["lists"])))
    out = ""
    for index, (is_item, text) in enumerate(chunks):
        if index:
            out += "\n" if is_item and chunks[index - 1][0] else "\n\n"
        out += text
    return out


def tab_blocks(tab: dict) -> list:
    """Every paragraph of a tab with its plain text, style and section.

    `chain` is the list of headings above the paragraph, a heading being the
    last link of its own chain. A heading inside a table opens no section.
    """
    blocks: list = []
    chain: list = []
    for element, in_table in paragraphs_of(tab["content"]):
        para = element["paragraph"]
        style = (para.get("paragraphStyle") or {}).get("namedStyleType", "NORMAL_TEXT")
        text, indexes, suggested = paragraph_chars(element)
        level = None if in_table else HEADING_LEVELS.get(style)
        if level is not None:
            chain = [h for h in chain if h["level"] < level] + [{
                "level": level, "text": text.strip(),
                "heading_id": (para.get("paragraphStyle") or {}).get("headingId", "")}]
        blocks.append({"element": element, "start": element.get("startIndex", 0),
                       "end": element.get("endIndex", 0), "style": style, "level": level,
                       "in_table": in_table, "bullet": para.get("bullet"),
                       "text": text, "indexes": indexes, "suggested": suggested,
                       "chain": list(chain)})
    return blocks


def plain(block: dict) -> str:
    """The text of a paragraph without its closing newline."""
    return block["text"].rstrip("\n")


def section_name(chain: list) -> str:
    return " > ".join(h["text"] for h in chain)


def fetch(doc: str, view: str = VIEW_READ) -> dict:
    """The whole document – every tab – as the API returns it, in one call."""
    return api("GET", doc, params={"includeTabsContent": "true", "suggestionsViewMode": view})


def read_saved(doc: str, path: str) -> dict:
    """A response `raw` saved to a file, checked to be the document asked for."""
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as err:
        raise OpError(f"Cannot read the saved document {path}: {err} – save it again with "
                      f"`raw`.", "BadFile") from None
    if not isinstance(raw, dict) or raw.get("documentId") != doc:
        raise OpError(f"{path} does not hold document {doc} – save it again with `raw`.",
                      "WrongDocument")
    return raw


def load(doc: str, view: str = VIEW_READ, raw: dict | None = None) -> dict:
    """Shape the whole document – every tab – read from the API, or from `raw` when given."""
    if raw is None:
        raw = fetch(doc, view)
    tabs = flatten_tabs(raw.get("tabs"))
    for tab in tabs:
        tab["blocks"] = tab_blocks(tab)
        tab["end"] = tab["content"][-1].get("endIndex", 0) if tab["content"] else 0
    return {"document_id": raw.get("documentId", doc), "title": raw.get("title", ""),
            "revision_id": raw.get("revisionId"), "tabs": tabs}


def select_tabs(model: dict, ref: str = "") -> list:
    """The tab named by its id or title, or every tab when none is named."""
    if not ref:
        return model["tabs"]
    hits = [tab for tab in model["tabs"] if ref in (tab["tab_id"], tab["title"])]
    known = ", ".join(f"{t['title']} ({t['tab_id']})" for t in model["tabs"]) or "none"
    if not hits:
        raise OpError(f"No tab {ref!r} in the document. Tabs: {known}", "NoSuchTab")
    if len(hits) > 1:
        raise OpError(f"Tab title {ref!r} is not unique – name the tab by its id. Tabs: {known}",
                      "AmbiguousTab")
    return hits


def find_section(tabs: list, query: str) -> dict:
    """The one heading matching `query` and the range of its section.

    A heading matches by its text (case-insensitive) or its heading id. The
    section runs up to the next heading of the same or a higher level, or to
    the end of the tab, so it includes its subsections; `body_end` is where its
    own text ends, at its first subheading. Two matching headings stop here
    instead of a guess.
    """
    wanted = query.strip()
    hits = []
    for tab in tabs:
        headings = [block for block in tab["blocks"] if block["level"] is not None]
        for index, heading in enumerate(headings):
            own = heading["chain"][-1]
            if wanted.casefold() != own["text"].casefold() and wanted != own["heading_id"]:
                continue
            end = next((h["start"] for h in headings[index + 1:]
                        if h["level"] <= heading["level"]), tab["end"])
            body_end = headings[index + 1]["start"] if index + 1 < len(headings) else tab["end"]
            hits.append({"tab": tab, "heading": heading, "start": heading["start"], "end": end,
                         "body_end": min(end, body_end)})
    if not hits:
        raise OpError(f"No heading {query!r} in the document – `outline` lists the headings.",
                      "NoSuchSection")
    if len(hits) > 1:
        found = "; ".join(f"{h['tab']['title']}: {section_name(h['heading']['chain'])} "
                          f"({h['heading']['chain'][-1]['heading_id']})" for h in hits)
        raise OpError(f"Heading {query!r} is not unique – {found}. Name it by its heading id.",
                      "AmbiguousSection")
    return hits[0]


def scope_of(model: dict, tab_ref: str = "", section: str = "") -> tuple:
    """The (tab, start, end) ranges an operation works in, and the section hit."""
    tabs = select_tabs(model, tab_ref)
    if section:
        hit = find_section(tabs, section)
        return [(hit["tab"], hit["start"], hit["end"])], hit
    return [(tab, 0, tab["end"]) for tab in tabs], None


def info(model: dict) -> dict:
    return {"document_id": model["document_id"], "title": model["title"],
            "revision_id": model["revision_id"],
            "tabs": [{"tab_id": t["tab_id"], "title": t["title"], "level": t["level"]}
                     for t in model["tabs"]]}


def outline(model: dict, tab_ref: str = "") -> dict:
    headings = [
        {"tab": tab["title"], "tab_id": tab["tab_id"], "level": block["level"],
         "style": block["style"], "text": block["chain"][-1]["text"],
         "heading_id": block["chain"][-1]["heading_id"]}
        for tab in select_tabs(model, tab_ref)
        for block in tab["blocks"] if block["level"] is not None]
    return {"document_id": model["document_id"], "title": model["title"], "headings": headings}


def read_text(model: dict, tab_ref: str = "", section: str = "") -> dict:
    scope, hit = scope_of(model, tab_ref, section)
    out = {"document_id": model["document_id"], "title": model["title"],
           "revision_id": model["revision_id"]}
    if hit:
        out["section"] = section_name(hit["heading"]["chain"])
    out["tabs"] = [{"tab_id": tab["tab_id"], "title": tab["title"],
                    "text": render_range(tab, start, end)} for tab, start, end in scope]
    return out


def search(model: dict, pattern: str, tab_ref: str = "", section: str = "",
           limit: int = 0, case_sensitive: bool = False) -> dict:
    try:
        regex = re.compile(pattern, 0 if case_sensitive else re.IGNORECASE)
    except re.error as err:
        raise OpError(f"Invalid regular expression {pattern!r}: {err}", "BadPattern") from None
    scope, _ = scope_of(model, tab_ref, section)
    searched = 0
    matched = []
    for tab, start, end in scope:
        for block in tab["blocks"]:
            if not start <= block["start"] < end:
                continue
            searched += 1
            rendered = render_inline(block["element"])
            if regex.search(rendered):
                chain = block["chain"]
                matched.append({"tab": tab["title"], "tab_id": tab["tab_id"],
                                "section": section_name(chain),
                                "heading_id": chain[-1]["heading_id"] if chain else "",
                                "style": block["style"], "in_table": block["in_table"],
                                "text": rendered})
    total = len(matched)
    return {"document_id": model["document_id"], "pattern": pattern, "searched": searched,
            "matched": total, "paragraphs": matched[:limit] if limit else matched}


def at(index: int, tab_id: str) -> dict:
    return {"index": index, "tabId": tab_id}


def span(start: int, end: int, tab_id: str) -> dict:
    return {"startIndex": start, "endIndex": end, "tabId": tab_id}


def where_of(tab_ref: str, section: str) -> str:
    if section:
        return f"section {section!r}"
    return f"tab {tab_ref!r}" if tab_ref else "the document"


def check_insertable(text: str, what: str) -> None:
    found = sorted({f"U+{ord(c):04X}" for c in STRIPPED_CHARS.findall(text)})
    if found:
        raise OpError(f"{what} holds characters the API would strip ({', '.join(found)}) – "
                      f"remove them; a CR from Windows line ends is the usual one.",
                      "StrippedCharacter")


def char_bounds(text: str) -> set:
    """The offsets in `text` that lie between whole characters as a reader sees
    them – the boundaries of Unicode's extended grapheme clusters (UAX #29)."""
    try:
        import regex
    except ImportError:
        sys.exit("The regex package is missing (it is in .devcontainer/requirements.txt): "
                 "pip install regex")
    return {0, *(match.end() for match in regex.finditer(r"\X", text))}


def plan_replace(model: dict, op: dict) -> dict:
    """Locate the one occurrence of `old` and the requests that turn it into `new`.

    The new text is inserted right after the old one, so it takes the style of
    the text it replaces rather than of whatever precedes it, and the old text
    is then deleted in front of it – a range the insertion does not move. The
    API moves an insertion that falls inside a grapheme cluster past it, so
    the old text has to begin and end between whole characters.
    """
    old, new = op.get("old"), op.get("new")
    if not isinstance(old, str) or not old or not isinstance(new, str):
        raise OpError("`replace` needs the exact current text in 'old' and its replacement "
                      "in 'new'.", "NoText")
    if any(c in old + new for c in "\n\u000b"):
        raise OpError("`replace` works inside one paragraph – neither 'old' nor 'new' may hold "
                      "a line break; new paragraphs are `append`'s job.", "CrossesParagraph")
    check_insertable(new, "'new'")
    if old == new:
        raise OpError("'old' and 'new' are the same text.", "NoChange")
    tab_ref, section = op.get("tab", ""), op.get("section", "")
    scope, _ = scope_of(model, tab_ref, section)
    found = []
    for tab, start, end in scope:
        for block in tab["blocks"]:
            if not start <= block["start"] < end:
                continue
            position = block["text"].find(old)
            while position != -1:
                found.append((tab, block, position))
                position = block["text"].find(old, position + 1)
    where = where_of(tab_ref, section)
    if not found:
        raise OpError(f"Text {old!r} not found in {where}. It has to match the plain text of "
                      f"one paragraph exactly, case included – no Markdown, and no chip, image "
                      f"or footnote inside it.", "NoSuchText")
    if len(found) > 1:
        sections = "; ".join(sorted({f"{t['title']}: {section_name(b['chain']) or '(top)'}"
                                     for t, b, _ in found}))
        raise OpError(f"Text {old!r} occurs {len(found)} times in {where} ({sections}). Quote "
                      f"more of the surrounding text, or narrow it with a section.",
                      "AmbiguousText")
    tab, block, position = found[0]
    if block["suggested"]:
        raise OpError(f"The paragraph holding {old!r} has a pending suggestion – a direct edit "
                      f"would interleave with it. Have the suggestion accepted or rejected "
                      f"first.", "PendingSuggestion")
    bounds = char_bounds(block["text"])
    if position not in bounds or position + len(old) not in bounds:
        raise OpError(f"Text {old!r} begins or ends inside a character – a letter with its "
                      f"combining accent, an emoji sequence or a flag. Quote the whole "
                      f"character.", "SplitsCharacter")
    tab_id = tab["tab_id"]
    start = block["indexes"][position]
    end = block["indexes"][position + len(old) - 1] + utf16_len(old[-1])
    requests = [{"deleteContentRange": {"range": span(start, end, tab_id)}}]
    if new:
        requests.insert(0, {"insertText": {"text": new, "location": at(end, tab_id)}})
    before = plain(block)
    return {"op": "replace", "tab": tab, "position": start, "end": end, "chain": block["chain"],
            "paragraph": before,
            "paragraph_after": before[:position] + new + before[position + len(old):],
            "old": old, "new": new, "requests": requests,
            "block_start": block["start"], "offset": position}


def plan_append(model: dict, op: dict) -> dict:
    """The requests that add paragraphs at the end of a section or of a tab.

    A section is appended to at the end of its own text, in front of its first
    subheading, so the new paragraphs belong to it and not to a subsection.
    A new paragraph copies the style of the one it is split from, so every
    appended paragraph gets its named style set explicitly, inherited bullets
    are removed and inherited character emphasis is reset.
    """
    paragraphs = op.get("paragraphs")
    if not isinstance(paragraphs, list) or not paragraphs:
        raise OpError("`append` needs 'paragraphs', a list of {\"text\": …, \"style\": …}.",
                      "NoText")
    normalized = []
    for index, item in enumerate(paragraphs, 1):
        if not isinstance(item, dict) or not isinstance(item.get("text"), str):
            raise OpError(f"Paragraph {index} needs its 'text' as a string.", "NoText")
        if any(c in item["text"] for c in "\n\u000b"):
            raise OpError(f"Paragraph {index} holds a line break – give each paragraph as its "
                          f"own item.", "CrossesParagraph")
        check_insertable(item["text"], f"Paragraph {index}")
        style =item.get("style") or "NORMAL_TEXT"
        if style not in STYLES:
            raise OpError(f"Paragraph {index}: unknown style {style!r}. Styles: "
                          f"{', '.join(STYLES)}", "UnknownStyle")
        normalized.append({"text": item["text"], "style": style})
    tab_ref, section = op.get("tab", ""), op.get("section", "")
    chain: list = []
    if section:
        _, hit = scope_of(model, tab_ref, section)
        tab, end, chain = hit["tab"], hit["body_end"], hit["heading"]["chain"]
    else:
        tabs = select_tabs(model, tab_ref)
        if len(tabs) > 1:
            raise OpError(f"The document has {len(tabs)} tabs – name the one to append to with "
                          f"'tab' (`info` lists them).", "AmbiguousTab")
        tab, end = tabs[0], tabs[0]["end"]
    tab_id = tab["tab_id"]
    joined = "\n".join(p["text"] for p in normalized)
    anchor = next((e for e in tab["content"] if e.get("endIndex") == end), None)
    if anchor is not None and "paragraph" in anchor:
        # After the last paragraph: split it just before its closing newline.
        requests = [{"insertText": {"text": "\n" + joined, "location": at(end - 1, tab_id)}}]
        inherited = anchor
    else:
        # After a table: open the new paragraphs in front of the next one.
        requests = [{"insertText": {"text": joined + "\n", "location": at(end, tab_id)}}]
        inherited = next((e for e in tab["content"] if e.get("startIndex", 0) == end), {})
    if "paragraph" in inherited and paragraph_chars(inherited)[2]:
        raise OpError(f"The paragraph the new ones are split from "
                      f"({render_inline(inherited)[:60]!r}) has a pending suggestion – a direct "
                      f"edit would interleave with it. Have the suggestion accepted or rejected "
                      f"first.", "PendingSuggestion")
    size = utf16_len(joined)
    if (inherited.get("paragraph") or {}).get("bullet"):
        requests.append({"deleteParagraphBullets": {"range": span(end, end + size + 1, tab_id)}})
    if size:
        requests.append({"updateTextStyle": {"range": span(end, end + size, tab_id),
                                             "textStyle": {}, "fields": RESET_TEXT_FIELDS}})
    offset = end
    for item in normalized:
        length = utf16_len(item["text"]) + 1
        requests.append({"updateParagraphStyle": {
            "range": span(offset, offset + length, tab_id),
            "paragraphStyle": {"namedStyleType": item["style"]}, "fields": "namedStyleType"}})
        offset += length
    after = ""
    if anchor is not None and "paragraph" in anchor:
        after = render_inline(anchor)
    return {"op": "append", "tab": tab, "position": end, "chain": chain, "after": after,
            "paragraphs": normalized, "requests": requests}


PLANNERS = {"replace": plan_replace, "append": plan_append}


def op_label(op: dict) -> str:
    if op.get("label"):
        return op["label"]
    if op.get("op") == "replace":
        return f"replace {str(op.get('old', ''))[:40]!r}"
    return f"append to {op.get('section') or op.get('tab') or 'the end'}"


def describe(index: int, op: dict, plan: dict, status: str) -> dict:
    """What an operation will do (or did), in the terms a reviewer checks."""
    entry = {"index": index, "label": op_label(op), "status": status, "op": plan["op"],
             "tab": plan["tab"]["title"], "section": section_name(plan["chain"])}
    if plan["op"] == "replace":
        entry.update({"old": plan["old"], "new": plan["new"], "paragraph": plan["paragraph"],
                      "paragraph_after": plan["paragraph_after"]})
    else:
        entry.update({"after": plan["after"], "paragraphs": plan["paragraphs"]})
    return entry


# What a call to the API can fail with: a broken connection or an unreadable
# response (requests), an error reply (`GDocApiError`) or a reply that is not
# JSON (`api`) – the last two are RuntimeErrors.
API_FAILURES = (requests.RequestException, RuntimeError)

UNKNOWN_OUTCOME_HINT = ("the request may or may not have reached the document – run the dry "
                        "run again to see it as it is, never repeat the write blindly")


def outcome_unknown(err: Exception) -> bool:
    """Whether a write that failed with `err` may have been applied all the same.

    Only a refusal – a 4xx reply – says for sure that nothing was written; a
    server error, a broken connection or an unreadable reply leave it open.
    """
    return not isinstance(err, GDocApiError) or err.status >= 500


def error_entry(index: int, op: dict, err: Exception) -> dict:
    entry = {"index": index, "label": op_label(op), "status": "error", "op": op.get("op", ""),
             "error": str(err)[:500]}
    if isinstance(err, GDocApiError):
        # Grouped by the API's own status; a revision mismatch gets the same
        # label as the one `--expect-revision` reports, since the cure is the same.
        entry["error_class"] = ("RevisionChanged" if err.revision_changed
                                else err.reason or f"HTTP {err.status}")
        if err.hint:
            entry["hint"] = err.hint
    elif isinstance(err, OpError):
        if err.error_class:
            entry["error_class"] = err.error_class
    else:
        entry["error_class"] = type(err).__name__
    return entry


def overlaps(planned: list) -> list:
    """Indexes of replaces whose text overlaps an earlier replace in the same tab."""
    clashing = []
    ranges: dict = {}
    for index, _, plan in planned:
        if plan["op"] != "replace":
            continue
        mine = ranges.setdefault(plan["tab"]["tab_id"], [])
        if any(plan["position"] < end and start < plan["end"] for start, end in mine):
            clashing.append(index)
        mine.append((plan["position"], plan["end"]))
    return clashing


def heading_id_of(block: dict) -> str:
    return (block["element"]["paragraph"].get("paragraphStyle") or {}).get("headingId", "")


def tab_paragraphs(model: dict, tab_id: str) -> list:
    """Every paragraph of a tab as its text and its heading id."""
    tab = next((t for t in model["tabs"] if t["tab_id"] == tab_id), None)
    return [{"text": plain(block), "heading_id": heading_id_of(block)}
            for block in tab["blocks"]] if tab else []


def expected_paragraphs(tab: dict, plans: list) -> list:
    """The paragraphs a tab should hold once `plans` are applied to it.

    Worked out from what each operation means – this text becomes that one,
    these paragraphs come at that point – and not from the document indexes the
    requests use, so a misplaced request shows up as a mismatch. `plans` are
    in batch order, which is the order appends at one point end up in. A
    paragraph that was there before keeps its heading id; a new one has
    `heading_id: None`, as the API gives it one of its own choosing.
    """
    texts = {block["start"]: plain(block) for block in tab["blocks"]}
    for plan in sorted((p for p in plans if p["op"] == "replace"), key=lambda p: -p["offset"]):
        text = texts[plan["block_start"]]
        texts[plan["block_start"]] = (text[:plan["offset"]] + plan["new"]
                                      + text[plan["offset"] + len(plan["old"]):])

    def added(group: list) -> list:
        return [{"text": item["text"], "heading_id": None}
                for plan in group for item in plan["paragraphs"]]

    pending = [p for p in plans if p["op"] == "append"]
    paragraphs: list = []
    for block in tab["blocks"]:
        paragraphs += added([p for p in pending if p["position"] <= block["start"]])
        pending = [p for p in pending if p["position"] > block["start"]]
        paragraphs.append({"text": texts[block["start"]], "heading_id": heading_id_of(block)})
    return paragraphs + added(pending)


def first_mismatch(found: list, expected: list) -> dict | None:
    """The first paragraph where a tab differs from what was planned, or None.

    A paragraph that was there before has to keep its heading id as well –
    links to a heading and a section addressed by `h.…` depend on it.
    """
    for index in range(max(len(found), len(expected))):
        have = found[index] if index < len(found) else None
        want = expected[index] if index < len(expected) else None
        if have is None or want is None or have["text"] != want["text"] or (
                want["heading_id"] is not None and have["heading_id"] != want["heading_id"]):
            return {"paragraph": index, "expected": want, "found": have}
    return None


def run_batch(doc: str, ops: list, dry_run: bool = False, expect_revision: str = "") -> dict:
    """Plan every write against one fresh read, then send them as one request.

    The operations are applied from the end of the document backwards, so the
    positions each was planned at stay valid while the others are applied; at
    the same position a replace goes first, and appends keep their list order.
    The request carries the revision id of the read, so an edit made by anybody
    in between makes the API refuse the whole request.

    A failed write is reported per operation instead of raised. `written` is
    `false` when the API refused the request and `null` when the outcome is
    unknown – a server error, a broken connection, an unreadable reply – because
    the request may then have been applied all the same.

    After the write the document is read again: `verified` says whether the
    operation's tab now reads exactly as planned, every other paragraph of it
    untouched and every heading keeping its heading id; `verify_mismatch`
    shows the first difference of each tab that does not. An edit somebody
    makes right after the write is a mismatch too.
    When the re-read fails, the results stay `ok` with `verified: null` and the
    reason in `verify_error`.
    """
    model = load(doc, VIEW_WRITE)
    revision = model["revision_id"]
    if expect_revision and revision != expect_revision:
        raise OpError(f"The document is at revision {revision}, not {expect_revision} – it "
                      f"changed after the dry run. Run the dry run again and review it.",
                      "RevisionChanged")
    entries: list = []
    planned: list = []
    for index, op in enumerate(ops):
        try:
            plan = PLANNERS[op["op"]](model, op)
        except OpError as err:
            entries.append(error_entry(index, op, err))
            continue
        planned.append((index, op, plan))
        entries.append(describe(index, op, plan, "dry-run" if dry_run else "planned"))
    for index in overlaps(planned):
        entries[index] = error_entry(index, ops[index], OpError(
            "Its text overlaps the text of an earlier replace in this batch.", "Overlap"))
    failed = any(entry["status"] == "error" for entry in entries)
    out = {"document_id": model["document_id"], "title": model["title"],
           "revision_id": revision, "dry_run": dry_run, "total": len(ops)}
    if failed and not dry_run:
        for entry in entries:
            if entry["status"] == "planned":
                entry["status"] = "skipped"
    if dry_run or failed:
        return {**out, "written": False, "results": entries}
    if not revision:
        raise OpError("The API returned no revision id, so the write cannot be pinned to what "
                      "was read – the service account needs Editor on the document.",
                      "NoRevision")
    order = sorted(planned, key=lambda item: (-item[2]["position"],
                                              item[2]["op"] != "replace", -item[0]))
    try:
        reply = api("POST", f"{doc}:batchUpdate",
                    payload={"requests": [r for _, _, plan in order for r in plan["requests"]],
                             "writeControl": {"requiredRevisionId": revision}})
    except API_FAILURES as err:
        unknown = outcome_unknown(err)
        for index, op, _ in planned:
            entries[index] = error_entry(index, op, err)
            if unknown:
                entries[index]["hint"] = UNKNOWN_OUTCOME_HINT
        return {**out, "written": None if unknown else False, "results": entries}
    out.update({"written": True, "new_revision_id":
                ((reply or {}).get("writeControl") or {}).get("requiredRevisionId")})
    try:
        after = load(doc, VIEW_WRITE)
    except API_FAILURES as err:
        after = None
        out["verify_error"] = f"The write went through, but re-reading it failed: {err}"[:500]
    mismatches: dict = {}
    if after is not None:
        for tab in {plan["tab"]["tab_id"]: plan["tab"] for _, _, plan in planned}.values():
            plans = [plan for _, _, plan in planned if plan["tab"] is tab]
            mismatches[tab["tab_id"]] = first_mismatch(tab_paragraphs(after, tab["tab_id"]),
                                                       expected_paragraphs(tab, plans))
        differing = [{"tab": tab["title"], "tab_id": tab["tab_id"], **mismatches[tab["tab_id"]]}
                     for tab in model["tabs"] if mismatches.get(tab["tab_id"])]
        if differing:
            out["verify_mismatch"] = differing
    for index, _, plan in planned:
        entries[index]["status"] = "ok"
        entries[index]["verified"] = (None if after is None
                                      else mismatches[plan["tab"]["tab_id"]] is None)
    if after is not None and not out["new_revision_id"]:
        out["new_revision_id"] = after["revision_id"]
    return {**out, "results": entries}


def load_ops(source: str) -> list:
    """Read and validate the batch operation list from a file or stdin ('-')."""
    raw = sys.stdin.read() if source == "-" else Path(source).read_text(encoding="utf-8")
    try:
        ops = json.loads(raw)
    except json.JSONDecodeError as err:
        sys.exit(f"Batch input is not valid JSON: {err}")
    if not isinstance(ops, list) or not ops:
        sys.exit("Batch input must be a non-empty JSON list of operations.")
    for i, op in enumerate(ops):
        if not isinstance(op, dict):
            sys.exit(f"Operation {i}: expected an object, got {type(op).__name__}.")
        if op.get("op") not in WRITE_OPS:
            sys.exit(f"Operation {i}: 'op' must be one of {', '.join(WRITE_OPS)}.")
    return ops


def main() -> None:
    p = argparse.ArgumentParser(description="Google Docs API CLI")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("whoami", help="identity of the configured service account (no API call)")

    rw = sub.add_parser("raw", help="the API response as it is – what the cache holds")
    rw.add_argument("doc", help="document id or URL")

    inf = sub.add_parser("info", help="title, revision and tabs; also verifies the access")
    inf.add_argument("doc", help="document id or URL")

    ol = sub.add_parser("outline", help="the headings of the document")
    ol.add_argument("doc")
    ol.add_argument("--tab", default="", help="tab title or id (t.…)")

    tx = sub.add_parser("text", help="the document, a tab or a section as Markdown")
    tx.add_argument("doc")
    tx.add_argument("--tab", default="")
    tx.add_argument("--section", default="", help="heading text or heading id (h.…)")

    se = sub.add_parser("search", help="paragraphs matching a regular expression")
    se.add_argument("doc")
    se.add_argument("pattern", help="regular expression, case-insensitive by default")
    se.add_argument("--tab", default="")
    se.add_argument("--section", default="")
    se.add_argument("--limit", type=int, default=0)
    se.add_argument("--case-sensitive", action="store_true")

    for read_cmd in (inf, ol, tx, se):
        read_cmd.add_argument("--from-file", default="",
                              help="read a response saved by `raw` instead of calling the API")

    for name, help_text in (("replace", "change one exact occurrence of a text"),
                            ("append", "add paragraphs at the end of a section or a tab"),
                            ("batch", "run many writes as one all-or-nothing request")):
        cmd = sub.add_parser(name, help=help_text)
        cmd.add_argument("doc")
        if name == "replace":
            cmd.add_argument("old", help="the current text, unique in its scope")
            cmd.add_argument("new", help="its replacement; empty deletes it")
        elif name == "append":
            cmd.add_argument("text", help="the new text, one paragraph per line")
            cmd.add_argument("--style", default="NORMAL_TEXT", choices=STYLES)
        else:
            cmd.add_argument("source", help="path to a JSON file with the operations, or - for stdin")
        if name != "batch":
            cmd.add_argument("--tab", default="")
            cmd.add_argument("--section", default="")
        cmd.add_argument("--expect-revision", default="",
                         help="refuse to write unless the document is still at this revision")
        cmd.add_argument("--dry-run", action="store_true",
                         help="plan and report the writes without executing them")

    a = p.parse_args()
    doc = doc_id_of(a.doc) if getattr(a, "doc", "") else ""
    if a.cmd in WRITE_COMMANDS:
        require_write_scope()
    try:
        out, exit_code = dispatch(a, doc)
    except OpError as err:
        sys.exit(str(err))

    json.dump(out, sys.stdout, ensure_ascii=False, indent=2)
    sys.stdout.write("\n")
    sys.exit(exit_code)


def dispatch(a, doc: str):
    if a.cmd == "whoami":
        cfg = get_config()
        return {"key_file": str(cfg["key_file"]), **read_key_file(cfg["key_file"])}, 0
    if a.cmd in WRITE_COMMANDS:
        if a.cmd == "replace":
            ops = [{"op": "replace", "old": a.old, "new": a.new,
                    "tab": a.tab, "section": a.section}]
        elif a.cmd == "append":
            ops = [{"op": "append", "tab": a.tab, "section": a.section,
                    "paragraphs": [{"text": line, "style": a.style}
                                   for line in a.text.split("\n")]}]
        else:
            ops = load_ops(a.source)
        out = run_batch(doc, ops, dry_run=a.dry_run, expect_revision=a.expect_revision)
        return out, 1 if any(r["status"] == "error" for r in out["results"]) else 0
    if a.cmd == "raw":
        return fetch(doc), 0
    model = load(doc, raw=read_saved(doc, a.from_file) if a.from_file else None)
    if a.cmd == "info":
        return info(model), 0
    if a.cmd == "outline":
        return outline(model, a.tab), 0
    if a.cmd == "text":
        return read_text(model, a.tab, a.section), 0
    return search(model, a.pattern, a.tab, a.section, a.limit, a.case_sensitive), 0


if __name__ == "__main__":
    main()
