# AI agents

Devcontainer feature [`ai-agents`](https://github.com/Run-Development-Sk/devcontainers).
Adds `claude`, `codex`, `agy` and `auggie` CLI AI agents.

The agents' configuration (rules, skills, subagents, `AGENTS.md`, `CLAUDE.md`,
`.mcp.json`) is **not part of this feature** – it is materialized from the
project's **AI harness** repository, mounted into the devcontainer at
`_shared/ai-harness`. See the `run-ai-harness` repository
([Run-Development-Sk/run-ai-harness](https://github.com/Run-Development-Sk/run-ai-harness))
for the harness hierarchy, creating a project harness and the setup steps.

## Installation

Copy the contents of the `features/ai-agents` folder into the project folder.

Add the following to the end of the `.devcontainer/post-create.sh` file:

```sh
# AI agents: install
bash "$(dirname "${BASH_SOURCE[0]}")/post-create-ai-agents.sh"
```

Add the following to the end of the `.devcontainer/post-start.sh` file
(adjust `/mnt` to the project's workspace folder):

```sh
# AI harness: materialize the AI artifacts from the mounted harness repo
if [ -f "/mnt/_shared/ai-harness/scripts/sync-workspace.sh" ]; then
    bash /mnt/_shared/ai-harness/scripts/sync-workspace.sh /mnt
else
    echo "" && echo "No AI harness found"
fi
```

Add the following to the `.devcontainer/docker-compose.yml` file:

1. To the `volumes` of the `app` service:

   - the project's AI harness repository, next to the other `_shared` mounts;
     the container path is always `_shared/ai-harness`, whatever the repo is
     called (adjust `/mnt` to the project's workspace folder):

     ```yaml
     - ../../<my-project>-ai-harness:/mnt/_shared/ai-harness:cached
     ```

   - the named volumes that keep the agents' config/login/settings across
     rebuilds, after the other named volumes (adjust `/home/developer` to the
     home folder of the container user):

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
# AI harness - materialized from _shared/ai-harness by its
# scripts/sync-workspace.sh (post-start); never edit or commit these copies
/AGENTS.md
/CLAUDE.md
/.agents/
/.claude/
/.codex/
/.augment/
/.mcp.json
# ignore local overrides (per-developer notes/settings, never commit)
*.local.md
*.local.json
*.local.toml
# service account keys of run-gsheet-api and run-gdoc-api (secrets, never commit)
/.devcontainer/gsheet-sa-key.json
/.devcontainer/gdoc-sa-key.json
```

In a project upgraded from an older version of this feature, also:

- replace the agents' named volumes that an older template version defines in
  `.devcontainer/docker-compose.yml` (mounted at `.claude`, `.gemini`,
  `.codex` and `.augment` in the home folder) by the ones above; the
  template's `.devcontainer/migrate-volumes.sh` copies their data,
- remove `.devcontainer/post-start-ai-agents.sh` and its call in
  `.devcontainer/post-start.sh` (the harness sync replaces it),
- `git rm -r` the committed AI artifacts now provided by the harness:
  `AGENTS.md`, `CLAUDE.md`, `.agents/`, `.claude/`, `.codex/`, `.mcp.json`
  (project-specific content moves into the project's harness repo first),
- remove the old `.augment/rules` entry from `.gitignore` (covered by the
  `/.augment/` entry above).

Rebuild the devcontainer.

## Removal

Delete everything that was added on installation, but ignore installation removals.

Rebuild the devcontainer.
