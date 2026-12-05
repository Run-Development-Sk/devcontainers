# Coding AI Agents

The following coding AI agents may be available in devcontainer:

- **Claude Code** (VS Code extension) and/or `claude` (Claude Code CLI)
- `auggie` (**Augment Code** CLI)
- **Codex** (VS Code extension) and/or `codex` (Codex CLI)
- `agy` (**Antigravity** CLI)

You can download the current version for a given project from [github.com/Run-Development-Sk/devcontainers](https://github.com/Run-Development-Sk/devcontainers) > `features/ai-agents-with-harness`.

Details on how to use individual AI agents are described below.

## Unified configuration

**File `AGENTS.md` and contents of `.agents/` folder is used as one source of truth** for project instructions, rules, skills and subagents across all agents:

- [`AGENTS.md`](../AGENTS.md) in the root directory – main project instructions in the standard [agents.md](https://agents.md/) format. Accepted by:
  - `claude` via [`CLAUDE.md`](../CLAUDE.md) that starts with the `@AGENTS.md` import. Claude Code (2.1.277+) also reads `AGENTS.md` natively, but only when no `CLAUDE.md`, `CLAUDE.local.md` or `.claude/CLAUDE.md` exists in the working directory or above – the import keeps it loaded next to a private `CLAUDE.local.md`, and `AGENTS.md` is never read twice. `CLAUDE.md` may continue with a `## Claude Code specifics` section for Claude-only notes (skills/subagents usage, hooks, permissions); project rules belong to `AGENTS.md`, not there
  - `auggie`
  - `codex`
  - `agy`
- [`.agents/rules/`](../.agents/rules/) – modular workspace rules. Accepted by:
  - `claude` (reference in `AGENTS.md`)
  - `auggie` (via `.augment/rules`, see [temporary workaround](#temporary-workaround-materialized-auggie-folders) below)
  - `codex` (reference in `AGENTS.md`)
  - `agy`
- [`.agents/skills/`](../.agents/skills/) – cross-tool skills in the standard [agentskills.io](https://agentskills.io/) format. Accepted by:
  - `claude` (symlink `.claude/skills`)
  - `auggie`
  - `codex`
  - `agy`
- [`.agents/agents/`](../.agents/agents/) – subagents shared across agents. Accepted by:
  - `claude` (symlink `.claude/agents`), `.md` format
  - `auggie` (via `.augment/agents`, see [temporary workaround](#temporary-workaround-materialized-auggie-folders) below), `.md` format
  - `codex` (symlink `.codex/agents`), `.toml` format
  - `agy`, `.md` format with its own frontmatter schema – the shared files are not adapted to it, see [Subagents](#subagents)
- [`.agents/mcp_config.json`](../.agents/mcp_config.json) – shared JSON configuration of MCP servers. Accepted by:
  - `claude` (symlink `.mcp.json`)
  - `agy`

The commands to create symbolic links are (the path to the linked folder or file is always relative to the location of the link):

```sh
ln -s ../.agents/rules .augment/rules
ln -s ../.agents/agents .augment/agents
ln -s ../.agents/skills .claude/skills
ln -s ../.agents/agents .claude/agents
ln -s ../.agents/agents .codex/agents
ln -s .agents/mcp_config.json .mcp.json
```

### Temporary workaround: materialized Auggie folders

`auggie` (via `.augment/rules` and `.augment/agents`) fails to read any files through a **symlinked directory** — it silently reports zero entries, with no error. A real (non-symlinked) directory in the same location is read correctly. This looks like the tool resolving directory entries by their raw, non-dereferenced type, under which a symlinked directory is reported as neither a file nor a directory and gets silently skipped.

Until this is fixed upstream, [`.devcontainer/post-start-ai-agents.sh`](../.devcontainer/post-start-ai-agents.sh) (wired into `.devcontainer/post-start.sh`) replaces both symlinks with real directories containing a fresh copy of the source files (`.gitkeep` excluded) on every container start. `.augment/rules` and `.augment/agents` are therefore plain, gitignored directories in this repo, not symlinks — their `ln -s` commands above only apply once the workaround is dropped.

The `materialize_dir` calls in `post-start-ai-agents.sh` take a `true`/`false` (`1`/`0`) flag, so each can be switched back to a plain symlink (`false`) — useful for re-testing whether the underlying bug is fixed.

**After editing `.agents/rules/` or `.agents/agents/`, reopen the devcontainer** (so `postStartCommand` re-runs) to get the changes copied into `.augment/rules` / `.augment/agents` — editing the materialized copies directly has no effect, they get overwritten on the next container start.

### Naming convention

Local/shared/project-owned rules, skills, and subagents are namespaced with a `run.` / `run-` prefix so they are clearly distinguishable from third-party or vendor-provided artifacts (e.g. `speckit-*`), which stay unprefixed and must never be renamed:

- **rules** (`.agents/rules/run.<name>.md`) and **subagents** (`.agents/agents/run.<name>.md` / `.toml`) use a dot-separated `run.<name>` file name,
- **skills** (`.agents/skills/run-<name>/SKILL.md`) use a hyphen-separated `run-<name>` directory name; the skill's frontmatter `name:` matches the directory name.

Avoid double-prefixing (`run.run.<name>`, `run-run-<name>`).

### Rules

Workspace rules are in `.agents/rules/*.md` (Markdown with optional YAML frontmatter). Discovery by agent:

| Agent       | Discovery                                                                                                                                                                                                                                                                                                                                                                                                                                                                                   |
| ----------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Antigravity | natively reads `.agents/rules/*.md`                                                                                                                                                                                                                                                                                                                                                                                                                                                         |
| Auggie      | reads `.augment/rules`, materialized as a real directory ([temporary workaround](#temporary-workaround-materialized-auggie-folders))                                                                                                                                                                                                                                                                                                                                                        |
| Claude Code | has a native rules folder (`.claude/rules/*.md`, supports symlinks and path-scoping), but it is not wired into this setup – rules are referenced from `AGENTS.md`: always-apply rules via `@.agents/rules/<file>.md` imports (body loaded into every session), on-demand rules (`agent_requested` / `model_decision` / `glob`) via plain path references in "Rules applicable on demand" (body read only when needed), so `AGENTS.md` stays the single place that selects which rules apply |
| Codex       | has no rules folder; reads the same references from `AGENTS.md`, but does not expand `@`-imports – every entry, always-apply or on-demand, acts as a plain path reference                                                                                                                                                                                                                                                                                                                   |

Auggie and Antigravity use **different frontmatter keys**, but each ignores unknown keys – thus the files work in both from a single location. Auggie distinguishes `type: always_apply|agent_requested|manual` (a `manual` rule is attached by typing `$rule-name`; an unknown `type` falls back to `always_apply` with a warning); Antigravity uses `trigger: always_on|glob (+ globs:)|model_decision|manual`. For `agent_requested` / `model_decision`, the agent decides on activation based on the `description:`. Both frontmatter blocks can be combined in a single file. Antigravity reads only the files directly in `.agents/rules/` and silently discards a rule without frontmatter or with an invalid `trigger`.

Example of a compatible file:

```markdown
---
description: Short description of when the agent should consider this rule
type: agent_requested
trigger: model_decision
---

# Rule Name

- Specific rule or convention.
- …
```

### Hierarchical (nested) `AGENTS.md` / `CLAUDE.md`

Beyond the root-level file, Auggie, Claude Code and Codex can read `AGENTS.md` / `CLAUDE.md` placed in **subdirectories** and treat them as directory-scoped (they apply only when the agent works inside that folder / subtree). This scoping is a matter of _which context gets loaded_, not a hard enforcement — the agent receives the nested rules as text and is expected to respect them; on root-vs-subfolder conflicts the model may not always pick the intended one. Discovery by agent:

| Agent       | Nested `AGENTS.md` / `CLAUDE.md` | Directory-scoped? | How they are loaded                                                                                                                                                                                                                                                                                                    |
| ----------- | -------------------------------- | ----------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Auggie      | yes, natively                    | yes, hierarchical | When working on a file, Auggie looks for `CLAUDE.md` / `AGENTS.md` in the file's directory and **walks up** to parent directories through the workspace root. Branches off that path do not apply.                                                                                                                     |
| Claude Code | yes                              | yes               | The root `CLAUDE.md` is loaded at session start; nested files (below cwd) are loaded **lazily / on demand** – a `CLAUDE.md` when Claude reads, writes or edits a file in that subtree, an `AGENTS.md` only when Claude reads a file there and the subdirectory has no `CLAUDE.md`. Sibling directories are not loaded. |
| Codex       | yes, natively                    | yes, hierarchical | Codex walks from the project root **down to the current working directory**, concatenating files (root → down); files closer to cwd override earlier ones. At most one file per directory (`AGENTS.override.md` takes precedence).                                                                                     |
| Antigravity | no                               | –                 | Reads `AGENTS.md` / `GEMINI.md` in the folder where it is started and in each parent folder up to the repo root, plus the global `~/.gemini/GEMINI.md` / `~/.gemini/AGENTS.md`. Files in subfolders below the workspace folder are not loaded.                                                                         |

Important caveats:

- **Codex discovery is cwd-based, not edited-file-based.** Codex collects `AGENTS.md` only along the path from the project root to the directory it was launched from. If you start `codex` at the repo root and it edits `sub/module/`, it will **not** load `sub/module/AGENTS.md` — this is [intended behavior](https://github.com/openai/codex/issues/13288), not a bug. Auggie and Claude Code, by contrast, follow the file actually being worked on.
- **"Applies only to this folder" is not sandboxed.** For every agent the content is merely appended to the context and the model is expected to honor it. On contradictory root-vs-subfolder rules "flapping" occurs (sometimes the root wins, sometimes the deeper file). The recommended practice is to **state the scope in plain English at the top of each nested `AGENTS.md`** (e.g. "These rules apply only to `services/api/`.") and to phrase the root file as project-wide.
- **Only `AGENTS.md` / `CLAUDE.md` are hierarchical.** The modular rules under `.agents/rules/` (resp. `.augment/rules/`) are **not** discovered per subdirectory — they are anchored at the workspace root and pulled into the root `AGENTS.md` by reference (`@`-import for always-apply rules, plain path reference for on-demand rules). Guidance for everything inside a single subdirectory therefore belongs in an `AGENTS.md` inside that subdirectory (`agy` does not read it), not in `.agents/rules/`. An on-demand rule may list scope paths in its reference, but unlike a nested `AGENTS.md` it is read only when the agent decides it is relevant.

Sources: [Auggie – Rules](https://docs.augmentcode.com/cli/rules), [Codex – AGENTS.md](https://learn.chatgpt.com/docs/agent-configuration/agents-md), [Claude Code – memory](https://code.claude.com/docs/en/memory), [Antigravity – Rules](https://antigravity.google/docs/rules).

### Commands

There are no shared custom slash commands – every entry point is a skill, including an entry point to a subagent (e.g. `run-compare-subagent-outputs`). All four agents support skills, while custom commands are supported by Claude Code and Auggie only. Claude Code and Antigravity invoke a skill as `/run-<name>`, Auggie (1.x) as `/skill:run-<name>`, Codex as `$run-<name>`.

### Subagents

Shared subagents are defined in `.agents/agents/`. Since Claude Code and Auggie use **Markdown** (`.md`) and Codex uses **TOML** (`.toml`), the directory contains both formats for each subagent (`<name>.md` + `<name>.toml`). Each agent selects files in the format it recognizes during discovery and ignores the others.

**Formats:**

- **`.md` (Claude Code, Auggie):** YAML frontmatter with `name`, `description` and optionally `color`, `tools`, `model`; in Claude Code `tools` is a comma-separated string (e.g. `tools: Read, Grep, Glob`) or a YAML list. The body of the file is the system prompt.
- **`.toml` (Codex):** `name`, `description`, `developer_instructions` (system prompt) fields, optionally `model`, `model_reasoning_effort`. The sandbox and approval mode are inherited from the parent session – `sandbox_mode`, `approval_policy`, `model_provider` and `mcp_servers` in the file have no effect.

**Antigravity** (CLI 1.1.6+) reads subagents natively from `.agents/agents/<name>.md` (or `.agents/agents/<name>/agent.md`), with its own frontmatter schema: `name` and `description` (required), `tools` as a list of Antigravity tool names (`run_command`, `read_file`, `edit_file`, `write_file`, …), `model` (`inherit` | `flash` | `pro`), `subagent` (default `true` – the main agent may delegate to the subagent based on its `description`), `mainAgent`, `commandExecutionPolicy`, `mcpServers`, `skills`. The shared `.md` files are written for Claude Code and Auggie and are not adapted to this schema: their Claude Code tool names (`Bash`, `Read`, …) are not valid in Antigravity, and an unknown tool name may make the subagent hang.

**Auggie** reads subagents only from `.augment/agents/` (and the user-level `~/.augment/agents/`), neither from `.agents/agents/` nor from `.claude/agents/` – hence `.augment/agents`, materialized as a real directory ([temporary workaround](#temporary-workaround-materialized-auggie-folders)). A subagent created with its `/agents` wizard in `.augment/agents/` is overwritten on the next container start – create shared subagents in `.agents/agents/` instead.

### What remains agent-specific

The following files and directories cannot be unified into `.agents/` or symlinked (different formats, naming, or discovery mechanisms). Details on each item are in the [Auggie](#auggie), [Claude Code](#claude-code), [Antigravity](#agy), and [Codex](#codex) sections below.

| Agent           | Specific artifacts (not covered by unified configuration)                                                                                                                                                        |
| --------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Auggie**      | `.augment/settings.json` (+ `.local`), `.augmentignore`; MCP via `auggie mcp` subcommands (user-level, or `--project` / `--local`) or `--mcp-config`                                                             |
| **Claude Code** | `CLAUDE.local.md` (private, gitignored), `.claude/settings.json` (+ `.local`; permissions/env/hooks)                                                                                                             |
| **Antigravity** | `GEMINI.md` (alternative workspace context), `.agents/hooks.json` (lifecycle hooks)                                                                                                                              |
| **Codex**       | `AGENTS.override.md` (per-dir override), `.codex/config.toml` (model/sandbox/MCP/hooks), `.codex/hooks.json`, `.codex/rules/*.rules` (sandbox allow/prompt/forbidden), `.agents/plugins/` + `plugins/` (plugins) |

**MCP**: shared JSON configuration is in `.agents/mcp_config.json` (read by Antigravity directly and by Claude Code via the `.mcp.json` symlink above). Auggie configures MCP servers in `mcpServers` of `~/.augment/settings.json`, or per project of `.augment/settings.json` / `.augment/settings.local.json` (commands `auggie mcp add|add-json|list|remove`, with `--project` / `--local` for the project files), or ad hoc with `--mcp-config` (inline JSON or a file in the same `{"mcpServers": {…}}` shape); it reads neither `.mcp.json` nor `.agents/mcp_config.json`. Codex uses TOML – `[mcp_servers]` in `.codex/config.toml` – sharing via symlink is not possible.

**Hooks** (lifecycle interceptors – `PreToolUse`, `PostToolUse`, `Stop` etc.):

| Agent           | File (project-level)                                                | Format                                                                    |
| --------------- | ------------------------------------------------------------------- | ------------------------------------------------------------------------- |
| **Antigravity** | `.agents/hooks.json`                                                | `{ "<hook-name>": { "PreToolUse": [{ "matcher": "…", "hooks": […] }] } }` |
| **Claude Code** | `.claude/settings.json` (or `.claude/settings.local.json`)          | `{ "hooks": { "PreToolUse": [{ "matcher": "…", "hooks": […] }] } }`       |
| **Codex**       | `.codex/hooks.json` **or** inline `[hooks]` in `.codex/config.toml` | JSON (same schema) / TOML: `[[hooks.PreToolUse]]`                         |
| **Auggie**      | `.augment/settings.json` (or `.augment/settings.local.json`)        | `{ "hooks": { "PreToolUse": [{ "matcher": "…", "hooks": […] }] } }`       |

Claude Code and Auggie share the same JSON schema – only the file location differs; Antigravity nests the same event structure under a hook name and matches its own tool names (e.g. `run_command`). Codex also offers an equivalent TOML syntax; if both `hooks.json` and inline `[hooks]` exist in the same layer, Codex loads both and issues a warning – one per layer is recommended. Codex runs a project hook only after it is trusted in `/hooks`.

### Notes

- **Windows**: git symlinks work reliably on Linux/macOS. The devcontainer runs on Linux, so this issue is avoided. For a native Windows clone, `git config core.symlinks=true` is required, and the user must have `SeCreateSymbolicLinkPrivilege` and all directories must be set as safe ones:
  - Set `git config --global core.symlinks true` - this only needs to be done once globally, at the beginning.
  - Turn on "Settings" (`Win + I`) > "System" > "Advanced" > "For developers" - this only needs to be done once globally, at the beginning.
  - Set `git config --global safe.directory '*'` - this only needs to be done once globally, at the beginning.
- **Local overrides**: files matching `*.local.md`, `*.local.json`, `*.local.toml` are in `.gitignore` – use them for your private notes/settings that do not belong in the repository.
- **Skill format**: each skill is a `.agents/skills/<name>/SKILL.md` directory with YAML frontmatter `name` and `description` (a common requirement for Auggie CLI, Codex, and Antigravity).
- **Antigravity tmp files**: Antigravity occasionally references files created in the `~/.gemini/antigravity-cli/brain` directory. To simplify access to these files, a symlink is created: `tmp/.antigravity → ~/.gemini/antigravity-cli/brain`.
- **User prompts**: `.agents/user-prompts/` holds the user's prompt files – `0000-basic.md` with prompts that point an agent to a task described in `.agents/user-prompts/<NNNN-name>.md`.
- **AI agent terminal label**: If you run multiple agents in separate VS Code terminals, rename each terminal (`F2`) to the agent's name so you can tell them apart at a glance.

The sections below describe installation, logging in, as well as all configuration options for individual agents.

### Videotutorials

AI agents unified configuration and usage:

<video src="//shared.run.sk/videotutorials/tut-ai-agents.mp4" width="770" controls>
    <a href="//shared.run.sk/videotutorials/tut-ai-agents.mp4">Pozrieť video</a>
</video>
<br>

Addition and update of devcontainers and/or devcontainers features to project:

<video src="//shared.run.sk/videotutorials/tut-devcontainers-addition-and-update.mp4" width="770" controls>
    <a href="//shared.run.sk/videotutorials/tut-devcontainers-addition-and-update.mp4">Pozrieť video</a>
</video>
<br>

## Project management

The project management skills work with the project's tickets in Odoo 19 CE PM over the JSON-RPC API and, where the project keeps them, with its Google spreadsheet and Google document (see `## Project management` in [`AGENTS.md`](../AGENTS.md)). A project that does not use them skips the setup below.

### 1. Odoo instance config (`.devcontainer/.env`)

Create the project's `.devcontainer/.env` (gitignored) if it does not exist yet and add the `ODOO_*`, `GSHEET_*` and `GDOC_*` variables from `.devcontainer/.env.init`. Fill in `ODOO_URL`, `ODOO_DB`, `ODOO_USERNAME` and `ODOO_API_KEY`; only `.agents/skills/run-odoo-rpc/scripts/odoo_client.py` reads them.

**`ODOO_API_KEY`:** The API key is created in Odoo: user menu (top right) → **My Profile** → **Account Security** tab → **New API Key**. The key inherits the rights of that user, so use an account that may read and write the project's tickets.

### 2. Managed project config (`docs/pm-project-info.md`)

[`docs/pm-project-info.md`](pm-project-info.md) is the single source of truth for domain data. Fill in the keys – keep the format of the lines, agents cite them literally, and a key that does not apply keeps its line with the value `–`:

- `PM_PROJECT_NAME`, `PM_PROJECT_ID` – always,
- `PM_PROJECT_PATH` – usually `.` (the project itself),
- `PM_PROJECT_DOCS_PATH` – the project documentation,
- `PM_PROJECT_BRANCH_PATTERN` – if the project's branch names carry the ticket id (e.g. `<id>[/<subject>]`),
- `PM_PROJECT_MASTER_TICKET` – if one ticket holds the list of requirements,
- `PM_AREA_TICKET_PREFIX` – if the tickets are grouped into main areas by area tickets, the prefix of their names (default `OBLASŤ:`).

**`PM_PROJECT_ID`:** Open the Project app in Odoo: project card → vertical ellipsis menu (⋮) → **Settings** → the id is in the URL after `id=` (`…/web#id=123&model=project.project&view_type=form`). Alternatively ask Odoo by name once the access above works:

```bash
python .agents/skills/run-odoo-rpc/scripts/odoo_client.py \
  search_read project.project '[["name","ilike","<part of the name>"]]' \
  '["id","name"]'
```

Then describe the project in the `## Description` section, its areas in the `## Areas` and the meaning of its work states (PM stages) in the `## Work states` and notes.

### 3. `docs/pm-project-rules.md`

Rules that apply **only to this project** and go beyond the general ones in `.agents/rules/run.pm-rules.md` – ticket conventions, mandatory fields, work-state sequences the team wants enforced, abbreviations that narrow a question to a part of the documentation. If the project needs none, leave the `## Rules` section as `<none>`.

### 4. `docs/pm-project-log.md`

Start keeping the course of the project here: long-term goals, the current state of development, next steps, availability of the team. Entries go under `## YYYY-MM-DD` headings, **newest first** – the agent reads the newest one for context. An empty log (no dated entry) is simply ignored.

### 5. Project Google spreadsheet (`docs/pm-project-info.md`, `.devcontainer/.env`)

Optional – only if the project keeps questions, answers or work items in a Google spreadsheet. The agent reads it as a **service account**, a headless identity that the spreadsheet gets shared with. The Sheets API is free of charge; only per-minute quotas apply.

In the [Google Cloud Console](https://console.cloud.google.com/):

1. pick or create a project – the Sheets API needs no billing account,
2. enable the API: **APIs & Services** → **Library** → **Google Sheets API** → **Enable** (or `gcloud services enable sheets.googleapis.com`),
3. **IAM & Admin** → **Service Accounts** → **Create service account**. It needs no IAM role – access comes from sharing the spreadsheet, not from IAM,
4. on that account → **Manage keys** → **Add key** → **Create new key** → **JSON**, and save the file as `.devcontainer/gsheet-sa-key.json` (gitignored) or anywhere outside the repository.

Put its path into `GSHEET_SA_KEY_FILE` in `.devcontainer/.env` and print the address to share the spreadsheet with:

```bash
python .agents/skills/run-gsheet-api/scripts/gsheet_client.py whoami
```

Share the spreadsheet with that address in Sheets → **Share**: **Viewer** is enough for reading, **Editor** only if the agent should write answers or ticket ids back (`run-gsheet-writer`).

Then fill `PM_PROJECT_SHEET_ID` in `docs/pm-project-info.md` (the part of the spreadsheet URL after `/d/`), describe the tabs in its `## Sheet structure` section, and verify the access:

```bash
python .agents/skills/run-gsheet-api/scripts/gsheet_client.py tabs <PM_PROJECT_SHEET_ID>
```

A `404` here means the spreadsheet is not shared with the service account – the API does not distinguish that from a wrong id. A missing `google-auth` package means the python dependencies from `.devcontainer/requirements.txt` are not installed yet – rebuild the devcontainer (or install them once by hand with `pip install -r .devcontainer/requirements.txt --break-system-packages`).

If the project keeps no Google spreadsheet, leave `GSHEET_SA_KEY_FILE` empty and `PM_PROJECT_SHEET_ID` at `–` – the agent then never mentions one.

### 6. Project Google document (`docs/pm-project-info.md`, `.devcontainer/.env`)

Optional – only if the project keeps a specification, meeting notes or other agreements in a Google document. Access works exactly as for the Google spreadsheet in step 5 (a service account the document is shared with), and the same account and key can serve both:

1. in the same Google Cloud project, enable **Google Docs API** (**APIs & Services** → **Library**, or `gcloud services enable docs.googleapis.com`),
2. put the key path into `GDOC_SA_KEY_FILE` in `.devcontainer/.env` – the `GSHEET_SA_KEY_FILE` key, or a new one created as in step 5 and saved as `.devcontainer/gdoc-sa-key.json` (gitignored),
3. share the document with the address printed by `python .agents/skills/run-gdoc-api/scripts/gdoc_client.py whoami`: **Viewer** for reading, **Editor** only if the agent should write into it (`run-gdoc-writer`).

Then fill `PM_PROJECT_DOC_ID` in `docs/pm-project-info.md` (the part of the document URL after `/d/`), describe its tabs and main sections in its `## Doc structure` section, and verify the access:

```bash
python .agents/skills/run-gdoc-api/scripts/gdoc_client.py info <PM_PROJECT_DOC_ID>
```

A `404` means the document is not shared with the service account, a `403` mentioning the API that the Docs API is not enabled. If the project keeps no Google document, leave `GDOC_SA_KEY_FILE` empty and `PM_PROJECT_DOC_ID` at `–` – the agent then never mentions one.

### Everyday use

- `run-pm-plan-next` – plan the next work (state → WIP and blockers → breakdown proposal → assignees). The output is always a proposal for approval.
- `run-pm-project-answer-questions` – Q&A about the project, answered only from its documentation, the answers recorded in its Google spreadsheet and its Google document.
- Other skills: `run-pm-tickets` (read and summarize), `run-pm-ticket-writer` (create and update, after approval), `run-pm-project-codebase`, `run-odoo-rpc`, and – where the project has a Google spreadsheet or a Google document – `run-gsheet-api` / `run-gdoc-api` (read) and `run-gsheet-writer` / `run-gdoc-writer` (write, after approval).

A skill is invoked as described in [Commands](#commands). Two habits the agents follow and you can rely on: **nothing is written to Odoo, the spreadsheet or the document without your approval**, and read data is cached in the project's `tmp/` for at most 24 hours (`.agents/rules/run.data-cache.md`) – ask for fresh data to bypass it.

## Plans

Every agent is used through a personal account (your individual login with the provider, see
"Logging In" sections below). Which **plan** pays for that usage is a separate choice:

- **Individual plan** – an individually paid, capped tier tied to your personal account (private
  use).
- **Company plan** – a shared, company-paid tier your personal account is added to as a member
  (work use); either metered API billing (pay per use) or a flat seat-based subscription (with
  pay-as-you-go overflow once included credits are exhausted).

The following notes summarize subscription options and their relative value, as of December 2026:

- `claude`
  - [Individual plan](https://claude.ai/):
    - 1 seat
    - usage included in the subscription, with 5-hour and weekly reset windows; optional usage credits pay as you go beyond it (with spend limits)
    - the Free plan does not include Claude Code
  - [Company API plan](https://platform.claude.com/) (metered API billing):
    - unlimited seats
    - "pay as you go"
  - [Company subscription plan](https://claude.com/pricing#team-&-enterprise) (Team):
    - from 2 to 150 seats
    - when the included usage is exhausted then "pay as you go" (usage credits)
- `auggie`
  - [Company plan](https://www.augmentcode.com/pricing) (flat subscription, no per-seat charge; Standard $20/month or Business $100/month):
    - up to 50 seats sharing the usage included in the price ($20 or $100 a month, measured in dollars)
    - when the included usage is exhausted then "pay as you go" (top-ups pooled across the team, valid 12 months; LLM usage at the provider's list price plus a 40% fee)
    - more than 50 users only with the Enterprise plan (custom price)
- `codex`
  - [Individual plan](https://chatgpt.com/pricing/) (Plus or higher):
    - 1 seat
    - usage included in the subscription, with 5-hour and weekly reset windows
    - the Free and Go plans have only limited Codex access (the CLI comes with Plus and higher plans)
  - [Company subscription plan](https://chatgpt.com/pricing/?type=team) (Business):
    - from 2 seats; Standard or Premium seats, both include Codex
    - when the included usage is exhausted then "pay as you go" (credits, optionally reloaded automatically)
    - usage-based "Codex" seats are a legacy type that new workspaces cannot get since 2026-06-24
  - [Company API plan](https://platform.openai.com/) (metered API billing with API keys):
    - "pay as you go"
- `agy`
  - [Individual plan](https://antigravity.google/pricing):
    - 1 seat
    - free baseline agent quota refreshed weekly; paid Google AI plans raise it
  - [Company plan](https://console.cloud.google.com/) (metered API billing; personal account + project + billing + API enabled):
    - unlimited seats
    - "pay as you go" from the start: the $300 Google Cloud free-trial credit does not pay for Gemini platform (Vertex AI) services for accounts that sign up or upgrade on or after 2026-11-16, nor for partner models

Approximate value ranking, depending on the models in use (July 2026):

- `codex` > Individual plan or Company plan with Standard/Premium seats
- `claude` > Individual plan
- `auggie` > Company plan
- `claude` > Company plan
- `codex` > Company plan with usage-based "Codex" seats or API keys

## Claude Code

### Installation

The VS Code extension is installed **automatically** in the devcontainer using `.devcontainer/devcontainer.json` > `"customizations"` > `"vscode"` > `"extensions"` > `"anthropic.claude-code"`.

The CLI (`claude`) is installed **automatically** in the devcontainer using `.devcontainer/post-create-ai-agents.sh` > `# install Claude Code CLI`.

### Logging In

#### Company subscription plan

In this plan you use prepaid credits (constrained to 5 hours / 1 weeks windows) with a fallback to pay as you go.

You need to create a personal account on [claude.ai](https://claude.ai) (Individual plan). For private use, pay for one of [individual plans](https://claude.com/pricing). **For work use**, request to have your personal user added to the [company users](https://claude.ai/admin-settings/members) (Company plan).

When logging into `claude` > `/login` (or `claude auth login`), choose the Claude account with subscription (Pro, Max, Team or Enterprise), use the personal account created on [claude.ai](https://claude.ai), and choose the right organization.

On the Company plan, you can track [credits consumed by individual users](https://claude.ai/admin-settings/usage).

##### Initial Company plan setup

You need to create an account on [claude.ai](https://claude.ai) and pay for [team plan](https://claude.com/pricing#team-&-enterprise):

- [Turn on usage credits](https://claude.ai/admin-settings/usage) to allow "pay as you go" fallback.
- [Set email domains associated with your organization](https://claude.ai/admin-settings/organization) > "Domains"
- [Invite members](https://claude.ai/admin-settings/members) or [send invitation link](https://claude.ai/admin-settings/organization) > "Invite link"

#### Company API plan

In this plan you pay as you go. API key are generated automatically on each Claude Code login. But there is also possibility to create API key manually if needed.

You need to create a personal account on [platform.claude.com](https://platform.claude.com/) (Individual plan). For private use, pay for one of the plans. **For work use**, request to have your personal user added to the [company users](https://platform.claude.com/settings/members) (Company plan; with the role `Claude Code` or `Developer`).

When logging into `claude` > `/login` (or `claude auth login --console`), choose the Anthropic Console account (API usage billing), use the personal account created on [platform.claude.com](https://platform.claude.com/), and choose the organization.

On the Company plan, you can track [credits consumed by individual users](https://platform.claude.com/cost?group_by=key_id).

### Commands

Commands ("slash commands") for standard work with the `claude` CLI are:

- **select model:** `/model`
- **set default model:** no separate action needed — the model selected via `/model` persists across sessions
- **allow full permissions:**
  - fast version: `claude --dangerously-skip-permissions`
  - slower version: `/config` > `Default permission mode` > `Auto`, or toggle on the fly using `Shift Tab`
  - controlled version: `/permissions` > `Allow`|`Ask`|`Deny`|... > `Bash`, `Bash(npm *)`, `Edit`, `Edit(src/**)`, `Write`, `Read`, `WebFetch`, `WebSearch`, `NotebookEdit`, `Skill`, `Workflow`, `Monitor`, ...
- **new line in prompt:** `Alt Enter`
- **select conversation:** `/resume`
- **new conversation:** `/clear`
- **rename conversation:** `/rename`
- **save conversation:** saves automatically
- **compact conversation:** `/compact`
- **create a copy of conversation:** `/branch` switches into a branch of the conversation, to come back to parent conversation use `/resume`
- **fork conversation:** `/fork` copies the conversation into a new background session in the agent view while you keep working in the current one (arrow left `<-` on an empty prompt line opens the agent view); `/subtask` runs a forked subagent within the current session, see [docs](https://code.claude.com/docs/en/commands)
- **copy last response:** `/copy`, `/copy [N]` to select a specific response
- **save conversation to file:** `/export`, you can also use the added `/run-save-chat` skill. Before running `/run-save-chat`, it is recommended to create a copy of the conversation using `/branch` so that the history of the original conversation remains untouched
- **code-review:** `/code-review` or you can use the added `/run-review-changes` skill
- **list and select skill:** `/skills`
- **show usage/credits:**
  - `/usage` – current 5h and week window token usage
  - web: [claude.ai](https://claude.ai/) → profile → Settings → Usage
- **update:** `claude update`
- **debugging:** `claude --debug-file ./claude-debug.log`
- **exit work:** `/exit`

See also other added skills in `.agents/skills`.

For keyboard shortcuts [see](https://code.claude.com/docs/en/interactive-mode).

### Configuration

Claude Code can be configured as follows:

| File / folder                     | Purpose                                                                                     | Note                                                                                                                                                                                                                                                             |
| --------------------------------- | ------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `CLAUDE.md`                       | Main project instructions: architecture, build/test commands, coding conventions, workflow. | Project `CLAUDE.md` can be in the root or as `.claude/CLAUDE.md`; Claude loads it as persistent instructions. ([Claude API Docs][claude-1])                                                                                                                      |
| `.claude/CLAUDE.md`               | Alternative location for project instructions.                                              | Same purpose as root `CLAUDE.md`, just stored in `.claude/`. ([Claude API Docs][claude-1])                                                                                                                                                                       |
| `CLAUDE.local.md`                 | Your private project notes/preferences.                                                     | Claude loads it together with `CLAUDE.md`; should be in `.gitignore`. ([Claude API Docs][claude-1])                                                                                                                                                              |
| `AGENTS.md`                       | Project instructions shared with other coding agents.                                       | Read natively (2.1.277+) only when no `CLAUDE.md`, `CLAUDE.local.md` or `.claude/CLAUDE.md` exists; `@path` imports in it are expanded. In this setup `CLAUDE.md` imports it, see [Unified configuration](#unified-configuration). ([Claude API Docs][claude-1]) |
| `.claude/rules/*.md`              | Modular rules, e.g., coding style, testing, security, API rules.                            | Rules can be split into subdirectories and can be path-scoped. Not used in this unified setup – rules live in `.agents/rules/` (see [Rules](#rules)). ([Claude API Docs][claude-1])                                                                              |
| `.claude/settings.json`           | Shared project settings: permissions, env, hooks, plugins, exclusion of sensitive files.    | Shared project settings stored in the repository. ([Claude API Docs][claude-2])                                                                                                                                                                                  |
| `.claude/settings.local.json`     | Local overrides for a specific project.                                                     | Claude Code adds it to the global git excludes the first time it writes a setting there; a file created by hand has to be gitignored manually. ([Claude API Docs][claude-2])                                                                                     |
| `.claude/skills/<skill>/SKILL.md` | Skills: repeatable workflows, checklists, and specialized knowledge.                        | Skills can be called via `/skill-name`; both `.claude/commands/*.md` and `.claude/skills/<name>/SKILL.md` create a slash command. ([Claude API Docs][claude-3])                                                                                                  |
| `.claude/commands/*.md`           | Legacy custom slash commands.                                                               | Still supported, but custom commands have been merged with skills; new items are better placed in skills. ([Claude API Docs][claude-3])                                                                                                                          |
| `.claude/agents/*.md`             | Custom subagents with independent prompt, tool access, and permissions.                     | Project subagents live in `.claude/agents/`; used for specialized tasks and isolated context. ([Claude API Docs][claude-4])                                                                                                                                      |
| `.mcp.json`                       | Project MCP servers shared with the team.                                                   | Project-scoped MCP configuration is saved in `.mcp.json` in the project root. ([Claude API Docs][claude-5])                                                                                                                                                      |
| `.gitignore`                      | Protection against committing local Claude files and sensitive data.                        | To block Claude Code from accessing sensitive files, also use `permissions.deny` in `.claude/settings.json`. ([Claude API Docs][claude-2])                                                                                                                       |

[claude-1]: https://code.claude.com/docs/en/memory "How Claude remembers your project - Claude Code Docs"
[claude-2]: https://code.claude.com/docs/en/settings "Claude Code settings - Claude Code Docs"
[claude-3]: https://code.claude.com/docs/en/skills "Extend Claude with skills - Claude Code Docs"
[claude-4]: https://code.claude.com/docs/en/sub-agents "Create custom subagents - Claude Code Docs"
[claude-5]: https://code.claude.com/docs/en/mcp "Connect Claude Code to tools via MCP - Claude Code Docs"

In the directory structure, it looks like this:

```
repo/
  AGENTS.md                # read natively only without CLAUDE.md
  CLAUDE.md
  CLAUDE.local.md          # local, do not commit
  .mcp.json                # shared MCP servers

  .claude/
    CLAUDE.md              # alternative to root CLAUDE.md
    settings.json          # shared project settings
    settings.local.json    # local project settings, do not commit

    rules/
      general.md
      frontend/react.md
      backend/api.md

    skills/
      deploy-staging/
        SKILL.md
        scripts/
        examples.md

    commands/              # legacy; still supported
      review.md
      fix-issue.md

    agents/
      code-reviewer.md
      debugger.md
      security-auditor.md
```

## Auggie

### Installation

The CLI (`auggie`) is installed **automatically** in the devcontainer using `.devcontainer/post-create-ai-agents.sh` > `# install Auggie CLI (Augment Code)`.

### Logging In

You need to create a personal account on [app.augmentcode.com](https://app.augmentcode.com/). For private use, pay for one of the plans (Individual plan). **For work use**, request to have your personal user added to the [company users](https://cosmos.augmentcode.com/account/team) (Company plan).

When logging into `auggie`, use the personal account created on [app.augmentcode.com](https://app.augmentcode.com/).

On the Company plan, you can track [credits consumed by individual users](https://app.augmentcode.com/organization-dashboard).

### Commands

Commands ("slash commands") for standard work with the `auggie` CLI are:

- **select model:** `/model`
- **set default model:** `/settings` > the `defaultModel` setting
- **allow full permissions:**
  - no allow-all switch; tool permissions are rules (`toolPermissions` of type `allow`, `deny`, `ask-user`, …) in `~/.augment/settings.json`, `.augment/settings.json` or `.augment/settings.local.json` – without a matching rule the CLI follows its default behaviour
  - controlled version: `/permissions` shows the active rules from every source and adds, edits or removes them; `auggie --permission <tool>:<type>` sets a rule for one run
- **new line in prompt:** `Shift Enter`
- **select conversation:** `/resume`, in its list `Ctrl D` deletes and `Ctrl R` renames a conversation
- **new conversation:** `/new`
- **rename conversation:** `/name <name>`
- **save conversation:** saves automatically
- **compact conversation:** `/compact`; compaction also runs automatically
- **create a copy of conversation:** `/fork`, to come back to parent conversation use `/resume`
- **copy last response:** `/copy`
- **save conversation to file:** `/export` (HTML or JSONL), or the added `/skill:run-save-chat` skill. Before running it, it is recommended to create a copy of the conversation using `/fork` so that the history of the original conversation remains untouched
- **code-review:** has no built-in command, but you can use the added `/skill:run-review-changes` skill
- **list and select skill:** no skill browser; a skill is invoked as `/skill:<name>`
- **show usage/credits:** `/session` (session info and stats), `auggie session stats [sessionId]` (cost and credit usage of a session); consumption on the web dashboard [app.augmentcode.com](https://app.augmentcode.com/)
- **update:** `auggie upgrade` (`auggie update` updates extension packages)
- **debugging:** `auggie --log-level debug --log-file ./auggie-debug.log` ([docs](https://docs.augmentcode.com/cli/reference#diagnostics)). Useful e.g. to debug indexing failure (to identify problematic files)
- **exit work:** `/exit`

See also other added skills in `.agents/skills`.

Keyboard shortcuts:

- beginning of line: `Ctrl A`
- end of line: `Ctrl E`
- move back one word: `Alt B`
- move forward one word: `Alt F`
- delete from cursor to beginning of line: `Ctrl U`
- delete from cursor to end of line: `Ctrl K`
- delete previous word: `Ctrl W`

`/hotkeys` lists all shortcuts; they can be remapped in `~/.augment/keybindings.json`.

See also [official docs](https://docs.augmentcode.com/cli/interactive).

### Configuration

Auggie can be configured as follows:

| File / folder                     | Purpose                                        | Note                                                                                                                                                                                                                                                                                                                                                                                                                                        |
| --------------------------------- | ---------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `.augment/rules/*.md`             | Project rules                                  | Rules in `.augment/rules` are Markdown files; supported types are **always_apply**, **agent_requested** and **manual** (attached by typing `$rule-name`). Workspace rules are intended to be committed to the repository. In this setup, `.augment/rules` is materialized as a real directory rather than symlinked, see the [temporary workaround](#temporary-workaround-materialized-auggie-folders). ([docs.augmentcode.com][augment-1]) |
| `AGENTS.md`                       | Hierarchical rules                             | Can be in root and subdirectories; Auggie searches for it in the current and parent directories when working with a file. ([docs.augmentcode.com][augment-2], [agents.md](https://agents.md/))                                                                                                                                                                                                                                              |
| `CLAUDE.md`                       | Hierarchical rules compatible with Claude Code | Works similarly to `AGENTS.md`; only `AGENTS.md` and `CLAUDE.md` appear hierarchically, not `.augment/rules` in subdirectories. ([docs.augmentcode.com][augment-2])                                                                                                                                                                                                                                                                         |
| `.augment/skills/<name>/SKILL.md` | Skills                                         | Each skill is its own directory with `SKILL.md`; must have YAML frontmatter `name` and `description`. ([docs.augmentcode.com][augment-3])                                                                                                                                                                                                                                                                                                   |
| `.claude/skills/<name>/SKILL.md`  | Skills compatible with Claude Code             | Auggie can discover them as workspace skills. ([docs.augmentcode.com][augment-3])                                                                                                                                                                                                                                                                                                                                                           |
| `.agents/skills/<name>/SKILL.md`  | Standard agentskills.io format                 | Also supported as workspace skills. ([docs.augmentcode.com][augment-3])                                                                                                                                                                                                                                                                                                                                                                     |
| `.augment/commands/*.md`          | Custom slash commands                          | Triggered via `/security-review` in interactive mode or `auggie command security-review`; e.g., `.augment/commands/security-review.md` → `/security-review`. ([docs.augmentcode.com][augment-4])                                                                                                                                                                                                                                            |
| `.augment/commands/foo/bar.md`    | Namespaced commands                            | E.g., `.augment/commands/frontend/component.md` → `/frontend:component`. ([docs.augmentcode.com][augment-4])                                                                                                                                                                                                                                                                                                                                |
| `.claude/commands/*.md`           | Claude-compatible commands                     | Auggie automatically recognizes them for compatibility with existing Claude Code setups. ([docs.augmentcode.com][augment-4])                                                                                                                                                                                                                                                                                                                |
| `.augment/agents/*.md`            | Subagents                                      | Project subagents; Auggie does not read `.agents/agents` or `.claude/agents`. In this setup, `.augment/agents` is materialized as a real directory rather than symlinked, see the [temporary workaround](#temporary-workaround-materialized-auggie-folders). ([docs.augmentcode.com][augment-6])                                                                                                                                            |
| `.augmentignore`                  | Files to exclude from indexing                 | Works similarly to `.gitignore`; Auggie indexes the workspace except for files in `.gitignore` and `.augmentignore`. You can also use `!` to include gitignored files. ([docs.augmentcode.com][augment-5])                                                                                                                                                                                                                                  |

[augment-1]: https://docs.augmentcode.com/cli/rules "Rules & Guidelines - Auggie"
[augment-2]: https://docs.augmentcode.com/cli/rules "Rules & Guidelines - Auggie"
[augment-3]: https://docs.augmentcode.com/cli/skills "Skills - Auggie CLI"
[augment-4]: https://docs.augmentcode.com/cli/custom-commands "Custom Commands - Auggie"
[augment-5]: https://docs.augmentcode.com/cli/setup-auggie/workspace-indexing "Workspace indexing - Auggie"
[augment-6]: https://docs.augmentcode.com/cli/subagents "Subagents - Auggie CLI"

In the directory structure, it looks like this:

```
repo/
  .augmentignore
  AGENTS.md
  CLAUDE.md

  .augment/
    rules/
      general.md
      frontend/react.md
    skills/
      deploy-guide/
        SKILL.md
    commands/
      security-review.md
      frontend/
        component.md
    settings.json          # mostly Auggie/CLI and advanced shared settings
    settings.local.json    # local, do not commit
    agents/                # subagents, mostly Auggie/CLI
      code-review.md

  .claude/
    skills/
      some-skill/
        SKILL.md
    commands/
      some-command.md

  .agents/
    skills/
      some-standard-skill/
        SKILL.md
```

## Codex

### Installation

The VS Code extension is installed **automatically** in the devcontainer using `.devcontainer/devcontainer.json` > `"customizations"` > `"vscode"` > `"extensions"` > `"openai.chatgpt"`.

The CLI (`codex`) is installed **automatically** in the devcontainer using `.devcontainer/post-create-ai-agents.sh` > `# install Codex CLI`.

### Logging In

#### Company subscription plan

In this plan you use prepaid credits (constrained to 5 hours / 1 weeks windows) with a fallback to pay as you go.

You need to create a personal account on [chatgpt.com](https://chatgpt.com/) (Individual plan). The Free and Go plans have only **limited Codex access** (per [Codex pricing](https://learn.chatgpt.com/docs/pricing), the CLI comes with Plus and higher plans), so pay for one of the [plans](https://chatgpt.com/pricing/). **For work use**, request to have your personal user added to the [company users](https://chatgpt.com/admin/members) (Company plan).

When logging into `codex`, select `1. Sign in with ChatGPT` (or `2. Sign in with Device Code` if the first option does not work – a beta that must be enabled in the ChatGPT security or workspace settings), use the personal account created on [chatgpt.com](https://chatgpt.com/), and select company/organization when logging in via the browser.

On the Company plan, you can track [credits consumed by individual users](https://chatgpt.com/admin/usage).

##### Initial Company plan setup

You need to create an account on [chatgpt.com](https://chatgpt.com/) and pay for [business plan](https://chatgpt.com/pricing/?type=team):

- [Invite members](https://chatgpt.com/admin/members) with a Standard or Premium seat (both include Codex).
- [Allow automatic reload of credits](https://chatgpt.com/admin/billing?tab=plan) > "Credits balance" > "Automatic reload"

#### Company API plan

In this plan you pay as you go. There are two possible way of "pay as you go":

1. The same as "Company subscription plan" but with usage-based "Codex" seats – a legacy seat type that new workspaces cannot get since 2026-06-24. No API keys are generated, the company pays for spent credits (there are no prepaid).
2. You need to create an account on [platform.openai.com](https://platform.openai.com) (Company plan), generate API keys manually and provide them to team members.

### Project trust

On the first start in a project, `codex` asks whether to trust it – confirm it. In an untrusted project Codex silently ignores the project-level `AGENTS.md` (since CLI 0.150.0) and the project `.codex/` layer (its `config.toml`, subagents, hooks and rules), so it works without the project rules. The decision is stored per project path in the user-level `~/.codex/config.toml`, where it can be checked or fixed:

```toml
[projects."/path/to/workspace"]
trust_level = "trusted"
```

Headless `codex exec` saves the trust with the `--trust` flag (since CLI 0.169.0). In the devcontainer, `~/.codex` is a mounted volume, so the trust survives a rebuild as long as the workspace path stays the same.

### Commands

Commands ("slash commands") for standard work with the `codex` CLI are:

- **select model:** `/model`
- **set default model:** no separate action needed — the model selected via `/model` persists across sessions
- **allow full permissions:**
  - fast version: `codex --dangerously-bypass-approvals-and-sandbox`
  - slower version: `/permissions` > `Full Access`
- **new line in prompt:** `Alt Enter`
- **select conversation:** `/resume`
- **new conversation:** `/new`, `/clear`
- **rename conversation:** `/rename`
- **save conversation:** saves automatically
- **compact conversation:** `/compact`
- **create a copy of conversation:** `/fork`, to come back to parent conversation use `/resume`
- **copy last response:** `/copy`
- **save conversation to file:** `/export` (Markdown to the clipboard or a file, e.g. `/export session.md`), or the added `$run-save-chat` skill. Before running it, it is recommended to create a copy of the conversation using `/fork` so that the history of the original conversation remains untouched
- **code-review:** `/review` (reviews the working tree), or the added `$run-review-changes` skill
- **list and select skill:** `/skills` or start typing by `$`
- **show usage/credits:**
  - `/status` – current 5h and week window token usage
  - `/statusline` – customization of a persistent status line showing live usage in the terminal
- **update:** `codex update`
- **debugging:** `RUST_LOG=debug codex -c log_dir=./.codex-log`
- **exit work:** `/exit`

See also other added skills in `.agents/skills`.

See also [official docs](https://learn.chatgpt.com/docs/developer-commands?surface=cli).

### Configuration

| File / folder                              | Purpose                                                                                                               | Note                                                                                                                                                                                                                                                  |
| ------------------------------------------ | --------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `AGENTS.md`                                | Main project instructions for Codex: build/test commands, architecture, conventions, what “done” means.               | Codex reads `AGENTS.md` before starting work; it looks for it in the project from the root to the current directory and aggregates instructions hierarchically. ([OpenAI Developers][codex-1])                                                        |
| `AGENTS.override.md`                       | Optional override for instructions in a given directory.                                                              | Has priority over `AGENTS.md` during discovery; Codex takes at most one instruction file per directory. ([OpenAI Developers][codex-1])                                                                                                                |
| `*/AGENTS.md`                              | Instructions for a specific subdirectory, module, or service.                                                         | Files closer to the active workplace are loaded later, so they can override more general rules from the root. ([OpenAI Developers][codex-1])                                                                                                          |
| `.codex/config.toml`                       | Project settings for Codex: model, approvals, sandbox, MCP servers, inline hooks, skill overrides, subagent settings. | Codex uses `~/.codex/config.toml` for user config and `.codex/config.toml` for project overrides; project `.codex/` layers are loaded only in trusted projects. ([OpenAI Developers][codex-2])                                                        |
| `.codex/hooks.json`                        | Lifecycle hooks for the project, e.g., prompt validation, logging, checks after a tool call, or at the end of a turn. | Codex looks for hooks alongside active config layers as `hooks.json` or inline `[hooks]` in `config.toml`; project hooks are loaded only in trusted projects and run only after you trust them in `/hooks`. ([OpenAI Developers][codex-3])            |
| `.codex/rules/*.rules`                     | Rules for allowing, prompting for, or forbidding commands outside the sandbox.                                        | `.rules` are experimental `prefix_rule()` command rules (decisions `allow`, `prompt`, `forbidden`); Codex scans `rules/` alongside the active config layer, including `<repo>/.codex/rules/`. ([OpenAI Developers][codex-4])                          |
| `.codex/agents/*.toml`                     | Project custom subagents / custom agents with their own model, skills, and developer instructions.                    | Project custom agents are separate TOML files in `.codex/agents/`; mandatory fields are `name`, `description`, `developer_instructions`. ([OpenAI Developers][codex-5])                                                                               |
| `.agents/skills/<skill>/SKILL.md`          | Repo skills: repeatable workflows, runbooks, checklists, and specialized procedures.                                  | Codex reads repo skills from `.agents/skills` from the current directory to the repository root; a skill is a folder with `SKILL.md` and optional `scripts/`, `references/`, `assets/`. ([OpenAI Developers][codex-6])                                |
| `.agents/plugins/marketplace.json`         | Repo marketplace plugin catalog for the team/project.                                                                 | A repo-scoped marketplace can be saved to `$REPO_ROOT/.agents/plugins/marketplace.json`; entries point to plugin folders, often under `./plugins/`. ([OpenAI Developers][codex-7])                                                                    |
| `plugins/<plugin>/plugin.json`             | Manifest of a plugin (Agent Plugins schema).                                                                          | Preferred manifest location; `.codex-plugin/plugin.json` remains a compatibility fallback and Claude-compatible manifests are accepted. A plugin can package skills, MCP servers, hooks, app integrations, and assets. ([OpenAI Developers][codex-7]) |
| `plugins/<plugin>/skills/<skill>/SKILL.md` | Skills packaged in a plugin.                                                                                          | A plugin manifest can point to a `skills` directory and thus distribute one or more skills. ([OpenAI Developers][codex-7])                                                                                                                            |
| `plugins/<plugin>/hooks/hooks.json`        | Hooks packaged in a plugin.                                                                                           | A plugin can contain lifecycle hooks; the user must review and trust them before execution. ([OpenAI Developers][codex-7])                                                                                                                            |
| `plugins/<plugin>/mcp.json`                | MCP servers packaged in a plugin.                                                                                     | In a standard project, MCP is configured via `.codex/config.toml`; a plugin carries its servers in `mcp.json` (each with a transport `type`) or in a Claude-style `.mcp.json`. ([OpenAI Developers][codex-8])                                         |
| `plugins/<plugin>/.app.json`               | App / connector mappings for the plugin.                                                                              | A plugin structure can contain `.app.json` for app or connector integrations. ([OpenAI Developers][codex-7])                                                                                                                                          |

[codex-1]: https://learn.chatgpt.com/docs/agent-configuration/agents-md "Custom instructions with AGENTS.md – Codex | OpenAI Developers"
[codex-2]: https://learn.chatgpt.com/docs/config-file/config-basic "Config basics – Codex | OpenAI Developers"
[codex-3]: https://learn.chatgpt.com/docs/hooks "Hooks – Codex | OpenAI Developers"
[codex-4]: https://learn.chatgpt.com/docs/agent-configuration/rules "Rules – Codex | OpenAI Developers"
[codex-5]: https://learn.chatgpt.com/docs/agent-configuration/subagents "Subagents – Codex | OpenAI Developers"
[codex-6]: https://learn.chatgpt.com/docs/build-skills "Agent Skills – Codex | OpenAI Developers"
[codex-7]: https://developers.openai.com/plugins/build/plugins "Build plugins – Codex | OpenAI Developers"
[codex-8]: https://learn.chatgpt.com/docs/extend/mcp?surface=cli "Model Context Protocol – Codex | OpenAI Developers"

In the directory structure, it looks like this:

```
repo/
  AGENTS.md
  AGENTS.override.md          # optional, temporary override
  services/
    api/
      AGENTS.md               # optional, subdirectory-specific

  .codex/
    config.toml               # project Codex config; trusted projects only
    hooks.json
    rules/
      default.rules
    agents/
      code-reviewer.toml
      explorer.toml

  .agents/
    skills/
      deploy-staging/
        SKILL.md
        scripts/
        references/
        assets/
      review-changes/
        SKILL.md
    plugins/
      marketplace.json

  plugins/
    my-plugin/
      plugin.json
      skills/
        my-skill/
          SKILL.md
      hooks/
        hooks.json
      mcp.json
      .app.json
      assets/
```

## Agy

### Installation

The official VS Code extension "Antigravity for Visual Studio Code" (`Google.google-antigravity`, running on the `agy` backend) is not installed in the devcontainer.

The CLI (`agy`) is installed **automatically** in the devcontainer using `.devcontainer/post-create-ai-agents.sh` > `# install Antigravity CLI`.

### Logging In

You need to create a google account on [accounts.google.com](https://accounts.google.com) - i.e., having a standard personal google account is sufficient. **Antigravity can be used for free** via your personal google account (Individual plan), but you must expect limits and availability based on capacity, or you can pay for one of the [plans](https://antigravity.google/pricing). **For work use**, request to have your personal user added to the [company users](https://console.cloud.google.com/iam-admin/iam) with the role `roles/aiplatform.user` (Company plan).

When logging into `agy` (CLI 1.4.11+; to switch an existing login, run `/logout` first), select `Use a Google Cloud project` > `Continue with Google Cloud`, use the personal account created on [accounts.google.com](https://accounts.google.com), choose the billing model `Pay As You Go`, enter `project-605967c9-39ce-4929-b5b` as the project ID and a region (`global`, `us` or `eu`).

On the Company plan, you can track the [current price (consumption) for services used](https://console.cloud.google.com/billing/reports).

#### Initial Company plan setup

For the google account you decide to use for the Company plan, you need to do the following in the [Google Cloud Console](https://console.cloud.google.com/):

- [Create a project](https://console.cloud.google.com/projectcreate), e.g., `Run AI`.
- [Link a billing account to it](https://console.cloud.google.com/billing), e.g., `Run billing`.
- Enable the `aiplatform.googleapis.com` API (shown as "Gemini Enterprise API" or "Agent Platform API"): [console](https://console.cloud.google.com/apis/dashboard?cloudshell=true) (the `|>_|` icon in the top right) > `gcloud services enable aiplatform.googleapis.com`

### Commands

Commands ("slash commands") for standard work with the `agy` CLI are:

- **select model:** `/model`
- **set default model:** no separate action needed — the model selected via `/model` persists across sessions
- **allow full permissions:**
  - fast version: `agy --dangerously-skip-permissions`
  - slower version: `/config` > `Tool Permission` > `always-proceed`
  - controlled version: `/permissions` > `Project` (or `Shared`, `Global`) > `allow` > `command(*)`, `read_file(*)`, `write_file(*)`, `read_url(*)`, `mcp(*)`
- **new line in prompt:** `Alt Enter`, `Shift Enter` or `Ctrl J`
- **select conversation:** `/resume`
- **new conversation:** `/clear`
- **rename conversation:** `/rename`
- **save conversation:** saves automatically
- **compact conversation:** `/compact`
- **create a copy of conversation:** `/fork`
- **copy last response:** `/copy`
- **save conversation to file:** has no built-in command, but you can use the added `/run-save-chat` skill. Before running `/run-save-chat`, it is recommended to create a copy of the conversation using `/fork` so that the history of the original conversation remains untouched
- **code-review:** has no built-in command, but you can use the added `/run-review-changes` skill
- **list and select skill:** `/skills`
- **show usage/credits:**
  - `/usage` (alias `/quota`) – weekly and 5-hour quota per model group
  - `/credits` – credit balance
- **update:** `agy update`
- **debugging:** `agy --log-file ./agy-debug.log`; for more detail set `{"verbosity": "high"}` in `.gemini/antigravity-cli/settings.json`
- **exit work:** `/exit`

See also other added skills in `.agents/skills`.

See also [official docs](https://antigravity.google/docs/cli/using)

### Configuration

Antigravity can be configured as follows:

| File / folder                     | Purpose                                                                                 | Note                                                                                                                                                                                                                                         |
| --------------------------------- | --------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---- | ------------------------------------------------------------------------- |
| `GEMINI.md`                       | Workspace context / general project instructions for Gemini/Antigravity CLI.            | Antigravity CLI supports workspace context files `GEMINI.md` as well as `AGENTS.md`. ([Google Antigravity][agy-1])                                                                                                                           |
| `AGENTS.md`                       | Tool-agnostic project instructions for coding agents.                                   | Antigravity CLI reads `AGENTS.md` in the folder where it is started and in each parent folder up to the repo root; AGENTS.md is a general open format for agent instructions. ([Google Antigravity][agy-3], [agents.md](https://agents.md/)) |
| `.agents/rules/*.md`              | Workspace rules: project rules for code style, architecture, testing, and security.     | Workspace rules live directly in `.agents/rules/`; global rules are in `~/.gemini/GEMINI.md` or `~/.gemini/AGENTS.md`. ([Google Antigravity][agy-3])                                                                                         |
| `.agents/skills/<skill>/SKILL.md` | Project skills: repeatable abilities/workflows packaged as a directory with `SKILL.md`. | Antigravity currently defaults to `.agents/skills`; a skill is a folder containing `SKILL.md`. ([Google Antigravity][agy-4], [medium][agy-5])                                                                                                |
| `.agents/agents/<name>.md`        | Subagents: custom agents the main agent can delegate to.                                | Also as `.agents/agents/<name>/agent.md`; global ones in `~/.gemini/config/agents/`. The shared files of this setup are written for Claude Code and Auggie, see [Subagents](#subagents). ([Google Antigravity][agy-8])                       |
| `.agents/hooks.json`              | Hooks: local shell scripts run at specified points in the agent execution cycle.        | The file maps hook names to their event configurations (`SessionStart`, `PreToolUse`, `PostToolUse`, `PreInvocation`, `PostInvocation`, `Stop`); global hooks are in `~/.gemini/config/hooks.json`. ([Google Antigravity][agy-6])            |
| `.agents/mcp_config.json`         | Workspace MCP configuration.                                                            | The global file (CLI and IDE) is `~/.gemini/config/mcp_config.json`, managed by `agy mcp add                                                                                                                                                 | list | remove`; a project `.mcp.json` is not read. ([Google Antigravity][agy-7]) |

[agy-1]: https://antigravity.google/docs/cli/gcli-migration "Migrating from Gemini CLI"
[agy-3]: https://antigravity.google/docs/rules "Google Antigravity - Rules"
[agy-4]: https://antigravity.google/docs/skills "Agent Skills"
[agy-5]: https://medium.com/google-cloud/tutorial-getting-started-with-antigravity-skills-864041811e0d "Tutorial : Getting Started with Google Antigravity Skills"
[agy-6]: https://antigravity.google/docs/hooks "Hooks"
[agy-7]: https://antigravity.google/docs/mcp "Antigravity Editor: MCP Integration"
[agy-8]: https://antigravity.google/docs/subagents "Subagents"

In the directory structure, it looks like this:

```
repo/
  GEMINI.md
  AGENTS.md

  .agents/
    rules/
      code-style.md
      testing.md
      security.md

    skills/
      deploy-staging/
        SKILL.md
        scripts/
        resources/
        examples/

    agents/
      code-reviewer.md

    hooks.json
    mcp_config.json          # workspace MCP; the global one is ~/.gemini/config/mcp_config.json
```
