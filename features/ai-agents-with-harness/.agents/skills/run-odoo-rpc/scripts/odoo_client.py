#!/usr/bin/env python3
"""Thin RPC wrapper over Odoo 19 CE.

Reads configuration from the environment / .devcontainer/.env. Secrets are
never printed and never passed via command-line arguments.

Configuration variables:
  ODOO_API_KEY      – API key (required)
  ODOO_URL          – server URL, default https://www.run.sk
  ODOO_DB           – database name (required for authentication)
  ODOO_USERNAME     – user login (required for authentication)
  ODOO_RPC_TIMEOUT  – per-call timeout in seconds (default 180)
  ODOO_LANG         – language code put into the call context (e.g. sk_SK)

Transport is Odoo's JSON-RPC endpoint (`/jsonrpc`). It reaches the same
`dispatch_rpc()` as any other Odoo RPC entry point, so authentication, access
rights and record rules behave identically, and the reply is JSON — a method
returning nothing comes back as `null` instead of failing to serialize.

The process authenticates once and reuses the session for every subsequent
call, so a `batch` run of hundreds of operations costs a single login.

Every `execute_kw` call carries `context.lang` from ODOO_LANG; the reasons and
caveats are in "Translatable fields" in `.agents/skills/run-odoo-rpc/SKILL.md`.

Usage (output is JSON on stdout, progress on stderr):
  python odoo_client.py search_read project.task \
      '[["project_id","=",<PM_PROJECT_ID>]]' '["id","name","stage_id"]' --limit 50
  python odoo_client.py read project.task '[<id>]' '["name","description"]'
  python odoo_client.py create project.task '{"name":"X","project_id":<PM_PROJECT_ID>}'
  python odoo_client.py write project.task '[<id>]' '{"stage_id":4}'
  python odoo_client.py call project.task message_unsubscribe '[[<id>],[7,14]]'
  python odoo_client.py batch ops.json --dry-run

Batch input is a JSON list of operations; `args`, `kwargs` and `label` are
optional:

  [
    {"model": "project.task", "method": "write",
     "args": [[1, 2, 3], {"user_ids": [[5, 0, 0]]}], "label": "clear assignees"},
    {"model": "project.task", "method": "message_unsubscribe",
     "args": [[9054], [7, 14]]}
  ]
"""
import argparse
import json
import os
import sys
from pathlib import Path

import requests

ENV_FILE = Path(__file__).resolve().parents[4] / ".devcontainer" / ".env"

# Per-call ceiling in seconds. Generous, because a wide search_read or a write
# over hundreds of records legitimately takes a while; raise it via
# ODOO_RPC_TIMEOUT for anything heavier. Exceeding it aborts a batch (see
# run_batch), so it is a "the server stopped answering" limit, not a nudge.
DEFAULT_TIMEOUT = 180

_SESSION = None


class OdooRpcError(RuntimeError):
    """A JSON-RPC error reply from Odoo.

    `name` carries the server-side exception class (e.g. `odoo.exceptions.
    AccessError`), which is what callers should branch on; the human-readable
    text is in `message` and the traceback, when the server sends one, in
    `debug`.
    """

    def __init__(self, error: dict):
        data = error.get("data") or {}
        self.name = data.get("name", "")
        self.message = data.get("message") or error.get("message") or "unknown RPC error"
        self.debug = data.get("debug", "")
        super().__init__(f"{self.name}: {self.message}" if self.name else self.message)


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


def get_lang() -> str:
    """Return the configured context language (ODOO_LANG), or "" if unset.

    Reads only the environment, without authenticating, so a `batch --dry-run`
    can echo the language it would send without needing a live session.
    """
    load_env_file(ENV_FILE)
    return os.environ.get("ODOO_LANG", "").strip()


def get_config() -> dict:
    load_env_file(ENV_FILE)
    cfg = {
        "url": os.environ.get("ODOO_URL", "").rstrip("/"),
        "db": os.environ.get("ODOO_DB", ""),
        "username": os.environ.get("ODOO_USERNAME", ""),
        "api_key": os.environ.get("ODOO_API_KEY", ""),
        "lang": get_lang(),
    }
    missing = [k for k in ("db", "username", "api_key") if not cfg[k]]
    if missing:
        names = {
            "db": "ODOO_DB",
            "username": "ODOO_USERNAME",
            "api_key": "ODOO_API_KEY",
        }
        sys.exit("Missing configuration: " + ", ".join(names[m] for m in missing))
    raw_timeout = os.environ.get("ODOO_RPC_TIMEOUT", "")
    if raw_timeout:
        try:
            cfg["timeout"] = int(raw_timeout)
        except ValueError:
            sys.exit(f"ODOO_RPC_TIMEOUT must be a whole number of seconds, got {raw_timeout!r}.")
        if cfg["timeout"] <= 0:
            sys.exit("ODOO_RPC_TIMEOUT must be greater than 0.")
    else:
        cfg["timeout"] = DEFAULT_TIMEOUT
    return cfg


def jsonrpc(http: requests.Session, url: str, service: str, method: str, args: list,
            timeout: int = DEFAULT_TIMEOUT):
    """Post a single JSON-RPC call to /jsonrpc and return its `result`."""
    payload = {
        "jsonrpc": "2.0",
        "method": "call",
        "params": {"service": service, "method": method, "args": args},
        "id": 0,
    }
    response = http.post(f"{url}/jsonrpc", json=payload, timeout=timeout)
    response.raise_for_status()
    try:
        body = response.json()
    except ValueError:
        # A non-JSON body means something in front of Odoo answered (proxy error
        # page, login redirect); the status line alone would not say what.
        raise RuntimeError(
            f"{url}/jsonrpc did not return JSON (HTTP {response.status_code}): "
            f"{response.text[:200]}"
        ) from None
    if "error" in body:
        raise OdooRpcError(body["error"])
    return body.get("result")


def connect(cfg: dict):
    http = requests.Session()
    uid = jsonrpc(http, cfg["url"], "common", "login",
                  [cfg["db"], cfg["username"], cfg["api_key"]], timeout=cfg["timeout"])
    if not uid:
        sys.exit("Authentication failed (check DB/username/API key).")
    return uid, http


def get_session(force_new: bool = False):
    """Return the cached (cfg, uid, http) triple, authenticating on first use."""
    global _SESSION
    if _SESSION is None or force_new:
        cfg = get_config()
        uid, http = connect(cfg)
        _SESSION = (cfg, uid, http)
    return _SESSION


def with_lang(kwargs: dict | None, lang: str) -> dict:
    """Return a copy of `kwargs` carrying `context.lang`, without overriding a
    `lang` the caller passed explicitly — see "Translatable fields" in
    `.agents/skills/run-odoo-rpc/SKILL.md`.
    """
    kwargs = dict(kwargs or {})
    if not lang:
        return kwargs
    context = dict(kwargs.get("context") or {})
    context.setdefault("lang", lang)
    kwargs["context"] = context
    return kwargs


def execute(model: str, method: str, args: list, kwargs: dict | None = None):
    cfg, uid, http = get_session()
    return jsonrpc(http, cfg["url"], "object", "execute_kw",
                   [cfg["db"], uid, cfg["api_key"], model, method, args,
                    with_lang(kwargs, cfg["lang"])],
                   timeout=cfg["timeout"])


def load_ops(source: str) -> list:
    """Read and validate the batch operation list from a file or stdin ('-')."""
    raw = sys.stdin.read() if source == "-" else Path(source).read_text(encoding="utf-8")
    try:
        ops = json.loads(raw)
    except json.JSONDecodeError as err:
        sys.exit(f"Batch input is not valid JSON: {err}")
    if not isinstance(ops, list):
        sys.exit("Batch input must be a JSON list of operations.")
    for i, op in enumerate(ops):
        if not isinstance(op, dict):
            sys.exit(f"Operation {i}: expected an object, got {type(op).__name__}.")
        for key in ("model", "method"):
            if not isinstance(op.get(key), str) or not op[key]:
                sys.exit(f"Operation {i}: missing or non-string '{key}'.")
        if not isinstance(op.get("args", []), list):
            sys.exit(f"Operation {i}: 'args' must be a list.")
        if not isinstance(op.get("kwargs", {}), dict):
            sys.exit(f"Operation {i}: 'kwargs' must be an object.")
    return ops


def report_progress(index: int, total: int, entry: dict) -> None:
    """Log progress to stderr, keeping stdout pure JSON. Errors are always shown."""
    if entry["status"] == "error" or total <= 25 or index % 10 == 0 or index == total:
        print(f"  [{index}/{total}] {entry['label']}: {entry['status']}", file=sys.stderr)


def run_batch(ops: list, stop_on_error: bool = False, dry_run: bool = False,
              lang: str = "") -> dict:
    """Run every operation over a single authenticated session.

    `lang` is only used by the dry-run echo, so the previewed `kwargs` show the
    `context.lang` that a real run would inject via `execute`.
    """
    total = len(ops)
    results = []
    for index, op in enumerate(ops, 1):
        label = op.get("label") or f"{op['model']}.{op['method']}"
        if dry_run:
            results.append({
                "index": index - 1,
                "label": label,
                "status": "dry-run",
                "model": op["model"],
                "method": op["method"],
                "args": op.get("args", []),
                "kwargs": with_lang(op.get("kwargs") or {}, lang),
            })
            continue
        try:
            value = execute(op["model"], op["method"], op.get("args", []), op.get("kwargs") or {})
            entry = {"index": index - 1, "label": label, "status": "ok", "result": value}
        except Exception as err:  # server-side errors and transport failures alike
            entry = {"index": index - 1, "label": label, "status": "error", "error": str(err)[:500]}
            if isinstance(err, (requests.ConnectionError, requests.Timeout)):
                # A dead socket is not this operation's fault; flag it so the loop
                # below stops instead of replaying the same failure N more times.
                # Timeout is included but is not a ConnectionError subclass
                # (ReadTimeout is not), so both must be named explicitly.
                entry["error_class"] = type(err).__name__
                entry["aborted"] = True
            elif isinstance(err, OdooRpcError):
                # Machine-filterable across a large batch: group failures by class
                # instead of pattern-matching the message text.
                entry["error_class"] = err.name
                if err.debug:
                    # Server tracebacks run to several KB each, which would bury
                    # the results in stdout; stderr keeps them for diagnosis.
                    print(f"  [{index}/{total}] {label} traceback:\n{err.debug}", file=sys.stderr)
        results.append(entry)
        report_progress(index, total, entry)
        if entry.get("aborted"):
            # The transport is down, not the operation: every remaining call would
            # fail the same way. Stop, but keep the partial report so the caller
            # knows exactly how far the batch got.
            print(f"Aborted at operation {index}/{total}: connection to Odoo lost. "
                  f"{total - index} operation(s) not attempted.", file=sys.stderr)
            break
        if entry["status"] == "error" and stop_on_error:
            print(f"Stopped at operation {index}/{total} after an error.", file=sys.stderr)
            break
    return {
        "total": total,
        "executed": len(results),
        "ok": sum(1 for r in results if r["status"] == "ok"),
        "error": sum(1 for r in results if r["status"] == "error"),
        "aborted": any(r.get("aborted") for r in results),
        "dry_run": dry_run,
        "results": results,
    }


def main() -> None:
    p = argparse.ArgumentParser(description="Odoo RPC CLI")
    sub = p.add_subparsers(dest="cmd", required=True)

    sr = sub.add_parser("search_read")
    sr.add_argument("model")
    sr.add_argument("domain", help="JSON domain, e.g. '[[\"project_id\",\"=\",42]]'")
    sr.add_argument("fields", help="JSON list of fields")
    sr.add_argument("--limit", type=int, default=0)
    sr.add_argument("--order", default="")

    rd = sub.add_parser("read")
    rd.add_argument("model")
    rd.add_argument("ids", help="JSON list of ids")
    rd.add_argument("fields", help="JSON list of fields")

    cr = sub.add_parser("create")
    cr.add_argument("model")
    cr.add_argument("values", help="JSON dict of values")

    wr = sub.add_parser("write")
    wr.add_argument("model")
    wr.add_argument("ids", help="JSON list of ids")
    wr.add_argument("values", help="JSON dict of values")

    cl = sub.add_parser("call", help="call an arbitrary model method")
    cl.add_argument("model")
    cl.add_argument("method")
    cl.add_argument("args", nargs="?", default="[]", help="JSON list of positional arguments")
    cl.add_argument("--kwargs", default="{}", help="JSON dict of keyword arguments")

    bt = sub.add_parser("batch", help="run many operations over a single session")
    bt.add_argument("source", help="path to a JSON file with the operation list, or - for stdin")
    bt.add_argument("--stop-on-error", action="store_true",
                    help="abort after the first failing operation (default: continue)")
    bt.add_argument("--dry-run", action="store_true",
                    help="validate and echo the operations without executing them")

    a = p.parse_args()
    exit_code = 0

    if a.cmd == "search_read":
        kw = {"fields": json.loads(a.fields)}
        if a.limit:
            kw["limit"] = a.limit
        if a.order:
            kw["order"] = a.order
        out = execute(a.model, "search_read", [json.loads(a.domain)], kw)
    elif a.cmd == "read":
        out = execute(a.model, "read", [json.loads(a.ids), json.loads(a.fields)])
    elif a.cmd == "create":
        out = execute(a.model, "create", [json.loads(a.values)])
    elif a.cmd == "write":
        out = execute(a.model, "write", [json.loads(a.ids), json.loads(a.values)])
    elif a.cmd == "call":
        out = execute(a.model, a.method, json.loads(a.args), json.loads(a.kwargs))
    elif a.cmd == "batch":
        out = run_batch(load_ops(a.source), stop_on_error=a.stop_on_error,
                        dry_run=a.dry_run, lang=get_lang())
        exit_code = 1 if out["error"] else 0
    else:  # pragma: no cover
        p.error("unknown command")

    json.dump(out, sys.stdout, ensure_ascii=False, indent=2)
    sys.stdout.write("\n")
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
