# AI agents with harness

Devcontainer feature [`ai-agents-with-harness`](https://github.com/Run-Development-Sk/devcontainers).
Adds `claude`, `codex`, `agy` and `auggie` CLI AI agents in the form of a [unified configuration](../docs/ai-agents.md).

Unlike the `ai-agents` feature, which materializes the AI artifacts from a
separate AI harness repository mounted at `_shared/ai-harness`, this feature
carries the AI artifacts itself (rules, skills, subagents, `AGENTS.md`,
`CLAUDE.md`) and links them for the individual agents by symlinks. The data of
the managed project for the project management skills (`docs/pm-project-*.md`)
is part of the project too. Use one of the two features, not both.

## Installation

Copy the contents of the `features/ai-agents-with-harness` folder into the project folder.

Add the following to the end of the `.devcontainer/post-create.sh` file:

```sh
# AI agents: install
bash "$(dirname "${BASH_SOURCE[0]}")/post-create-ai-agents.sh"
```

Add the following to the end of the `.devcontainer/post-start.sh` file:

```sh
# AI agents: materialize the symlinked dirs that auggie can't read as a symlink
bash "$(dirname "${BASH_SOURCE[0]}")/post-start-ai-agents.sh"
```

Add the following to the `.devcontainer/docker-compose.yml` file:

1. To the `volumes` of the `app` service, after the other named volumes, the
   named volumes that keep the agents' config/login/settings across rebuilds
   (adjust `/home/developer` to the home folder of the container user):

   ```yaml
   # Store Claude Code config/login/settings
   - app-claude-code:/home/developer/.claude
   # Store Antigravity / Gemini config/login/settings
   - app-gemini:/home/developer/.gemini
   # Store Codex config/login/settings
   - app-codex:/home/developer/.codex
   # Store Auggie config/login/settings
   - app-augment:/home/developer/.augment
   ```

2. To the top-level `volumes`:

   ```yaml
   app-claude-code:
   app-gemini:
   app-codex:
   app-augment:
   ```

Add the following to the `.devcontainer/.env.init` file:

```sh
#
# Odoo 19 CE instance access, required by
# .agents/skills/run-odoo-rpc/scripts/odoo_client.py
#
ODOO_URL=https://www.run.sk
ODOO_API_KEY=???
ODOO_DB=rungroup
ODOO_USERNAME=???@run.sk
ODOO_RPC_TIMEOUT=180
# Language of the RPC call context; see .agents/skills/run-odoo-rpc/SKILL.md.
ODOO_LANG=sk_SK

#
# Google Sheets access, required by
# .agents/skills/run-gsheet-api/scripts/gsheet_client.py. Leave the key file
# empty if the managed project keeps no Google spreadsheet (PM_PROJECT_SHEET_ID in
# docs/pm-project-info.md is then `–` as well).
#
# The key file is a secret: keep it out of the repository, or use the
# gitignored path .devcontainer/gsheet-sa-key.json. A relative path is resolved
# from the repository root. Creating the service account and sharing the
# spreadsheet with it: docs/ai-agents.md > Project management, step 5.
#
GSHEET_SA_KEY_FILE=
GSHEET_API_TIMEOUT=60

#
# Google Docs access, required by
# .agents/skills/run-gdoc-api/scripts/gdoc_client.py. Leave the key file empty
# if the managed project keeps no Google document (PM_PROJECT_DOC_ID in
# docs/pm-project-info.md is then `–` as well).
#
# It may be the same service account key as GSHEET_SA_KEY_FILE. Otherwise keep
# it out of the repository, or use the gitignored path
# .devcontainer/gdoc-sa-key.json. A relative path is resolved from the
# repository root. Setup: docs/ai-agents.md > Project management, step 6.
#
GDOC_SA_KEY_FILE=
GDOC_API_TIMEOUT=60

# Domain data of the managed project (PM_PROJECT_* / PM_*) does not belong
# here – it is in docs/pm-project-info.md.

# define API key for run-transcribe skill
#TRANSCRIBE_OPENAI_API_KEY=???
# per-agent install toggles: 0 skips the agent's installation on container
# creation; any other value, or no entry at all, installs it
#AI_AGENTS_INSTALL_CLAUDE=0
#AI_AGENTS_INSTALL_AGY=0
#AI_AGENTS_INSTALL_CODEX=0
#AI_AGENTS_INSTALL_AUGGIE=0
```

Add the following to the `.gitignore` file:

```sh
#
# AI agents
#
# ignore the materialized copies of .agents/rules and .agents/agents (auggie
# symlinked-dirs workaround), recreated on every container start by post-start-ai-agents.sh
.augment/rules
.augment/agents
# ignore local overrides (per-developer notes/settings, never commit)
*.local.md
*.local.json
*.local.toml
# service account keys of run-gsheet-api and run-gdoc-api (secrets, never commit)
/.devcontainer/gsheet-sa-key.json
/.devcontainer/gdoc-sa-key.json
```

Add the following to the `.devcontainer/requirements.txt` file:

```sh
# AI agents: python dependencies of the skill scripts
requests
google-auth  # service account authentication for run-gsheet-api and run-gdoc-api
regex  # grapheme clusters, so a run-gdoc-api write never splits a character
```

If `CLAUDE.md` is still a symlink to `AGENTS.md`, the copy wrote the new `CLAUDE.md`
through it into `AGENTS.md`. In that case delete the `CLAUDE.md` symlink and copy
`AGENTS.md` and `CLAUDE.md` of this feature again.

Remove files if they exist:

- `.agents/agents/run.compare-solutions.md`
- `.agents/agents/run.compare-solutions.toml`
- `.agents/agents/scripts/run.compare-solutions-fanout.sh`
- `.agents/commands/run.compare-solutions.md`
- `.agents/rules/run.dry-and-brief.md`
- `.devcontainer/agents.md`
- `.devcontainer/post-create-agents.sh`, remove also mention in `.devcontainer/post-create.sh`
- `.devcontainer/post-start-agents.sh`, remove also mention in `.devcontainer/post-start.sh`
- `.agents/commands/run.<name>.md` for every `run-<name>` skill of this feature (the skill is
  invoked directly), then `.agents/commands/` and the `.claude/commands` symlink if no other
  command remains there

If an older template version defines the agents' named volumes in
`.devcontainer/docker-compose.yml` (mounted at `.claude`, `.gemini`, `.codex`
and `.augment` in the home folder), replace them by the ones above; the
template's `.devcontainer/migrate-volumes.sh` copies their data.

To use the project management skills (Odoo 19 CE PM, the project's Google spreadsheet and Google
document), set them up per [Project management](../docs/ai-agents.md#project-management) in
`docs/ai-agents.md`.

Rebuild the devcontainer.

## Removal

Delete everything that was added on installation, but ignore installation removals.

Rebuild the devcontainer.
