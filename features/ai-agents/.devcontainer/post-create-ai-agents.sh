#!/bin/bash

CURRENT_USER=$(whoami)

# per-agent install toggles: AI_AGENTS_INSTALL_<AGENT>=0 in .devcontainer/.env skips
# that agent's installation; any other value, or no entry at all, installs it
ENV_FILE="$(dirname "${BASH_SOURCE[0]}")/.env"
if [ -f "$ENV_FILE" ]; then
  eval "$(grep -E '^AI_AGENTS_INSTALL_(CLAUDE|AGY|CODEX|AUGGIE)=' "$ENV_FILE" || true)"
fi

if [ "${AI_AGENTS_INSTALL_CLAUDE:-1}" != "0" ]; then
  # install Claude Code CLI
  echo "" && echo "Installing Claude Code CLI... (to skip add 'AI_AGENTS_INSTALL_CLAUDE=0' to .devcontainer/.env)"
  # - fix ownership of volume-mounted dir (docker-compose.yml creates it as root if not pre-existing in image)
  sudo chown "$CURRENT_USER:$CURRENT_USER" "$HOME/.claude"
  # - persist ~/.claude.json inside the mounted ~/.claude volume
  mkdir -p "$HOME/.claude"
  if [ ! -L "$HOME/.claude.json" ]; then
    # if not symlink, then set up persistence
    if [ -f "$HOME/.claude.json" ]; then
      # if existing file (created by installation or VS Code extension)
      # them move it under .claude folder
      mv "$HOME/.claude.json" "$HOME/.claude/.claude.json"
    else
      # if file does not exist then create a placeholder with valid empty JSON
      echo '{}' > "$HOME/.claude/.claude.json"
    fi
    ln -s "$HOME/.claude/.claude.json" "$HOME/.claude.json"
  fi
  # - install
  curl -fsSL https://claude.ai/install.sh | bash
  echo "Claude Code CLI (claude): $(claude --version || true) installed"
else
    echo "" && echo "Skipping installation of Claude Code CLI... (to install remove 'AI_AGENTS_INSTALL_CLAUDE=0' from .devcontainer/.env)"
fi

if [ "${AI_AGENTS_INSTALL_CODEX:-1}" != "0" ]; then
  # install Codex CLI
  echo "" && echo "Installing Codex CLI... (to skip add 'AI_AGENTS_INSTALL_CODEX=0' to .devcontainer/.env)"
  # - fix ownership of volume-mounted dir (docker-compose.yml creates it as root if not pre-existing in image)
  sudo chown "$CURRENT_USER:$CURRENT_USER" "$HOME/.codex"
  # - install (official installer first; falls back to npm if it fails)
  if ! curl -fsSL https://chatgpt.com/codex/install.sh | CODEX_NON_INTERACTIVE=1 bash; then
    echo "Official Codex installer failed, falling back to npm install..."
    npm install -g @openai/codex
  fi
  echo "Codex CLI (codex): $(codex --version || true) installed"
else
    echo "" && echo "Skipping installation of Codex CLI... (to install remove 'AI_AGENTS_INSTALL_CODEX=0' from .devcontainer/.env)"
fi

if [ "${AI_AGENTS_INSTALL_AUGGIE:-1}" != "0" ]; then
  # install Auggie CLI (Augment Code)
  # NOTE: Node is pre-installed via nvm in the Dockerfile, so npm is available without sudo
  echo "" && echo "Installing Auggie CLI... (to skip add 'AI_AGENTS_INSTALL_AUGGIE=0' to .devcontainer/.env)"
  # - fix ownership of volume-mounted dir (docker-compose.yml creates it as root if not pre-existing in image)
  sudo chown "$CURRENT_USER:$CURRENT_USER" "$HOME/.augment"
  # - install
  npm install -g @augmentcode/auggie
  echo "Auggie CLI (auggie): $(auggie --version || true) installed"
else
    echo "" && echo "Skipping installation of Auggie CLI... (to install remove 'AI_AGENTS_INSTALL_AUGGIE=0' from .devcontainer/.env)"
fi

if [ "${AI_AGENTS_INSTALL_AGY:-1}" != "0" ]; then
  # install Antigravity CLI
  echo "" && echo "Installing Antigravity CLI... (to skip add 'AI_AGENTS_INSTALL_AGY=0' to .devcontainer/.env)"
  # - fix ownership of volume-mounted dir (docker-compose.yml creates it as root if not pre-existing in image)
  sudo chown "$CURRENT_USER:$CURRENT_USER" "$HOME/.gemini"
  # - install
  curl -fsSL https://antigravity.google/cli/install.sh | bash
  echo "Antigravity CLI (agy): $(agy --version || true) installed"
  # - ensure brain directory exists and create symlink to project tmp folder
  mkdir -p "$HOME/.gemini/antigravity-cli/brain"
  if [ ! -L "tmp/.antigravity" ] && [ ! -e "tmp/.antigravity" ]; then
    ln -s "$HOME/.gemini/antigravity-cli/brain" "tmp/.antigravity"
  fi
else
    echo "" && echo "Skipping installation of Antigravity CLI... (to install remove 'AI_AGENTS_INSTALL_AGY=0' from .devcontainer/.env)"
fi
