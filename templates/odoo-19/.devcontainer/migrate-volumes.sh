#!/bin/bash
# Copies the data of the named volumes of the `app` service from their former
# names to the names in docker-compose.yml. Needed once in a project upgraded
# from an older version of this template, before the devcontainer is rebuilt.
#
# Run it on the host (docker is not available inside the devcontainer):
#   bash .devcontainer/migrate-volumes.sh [<compose-project-name>]
#
# Without the argument the compose project name (the prefix of the volume
# names) is derived from the project folder name the same way as the
# Dev Containers extension derives it.
# The running containers of the project are stopped first. The former volumes
# are kept; the script prints the command to remove them.

set -eo pipefail

# keep Git Bash on Windows from rewriting container paths such as /from
export MSYS_NO_PATHCONV=1

# <former name>:<name in docker-compose.yml>
VOLUME_RENAMES=(
    odoo-data:app-data
    odoo-developer-preserved:app-preserved
    odoo-developer-vscode-global-storage:app-vscode-global-storage
    odoo-developer-claude-code:app-claude-code
    odoo-developer-gemini:app-gemini
    odoo-developer-codex:app-codex
    odoo-developer-augment:app-augment
)
HELPER_IMAGE=alpine

if ! command -v docker >/dev/null 2>&1; then
    echo "docker not found - run this script on the host, not inside the devcontainer" >&2
    exit 1
fi

volume_exists() {
    docker volume inspect "$1" >/dev/null 2>&1
}

if [ -n "$1" ]; then
    PROJECT="$1"
else
    PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
    # "<project folder name>_devcontainer", lowercased, only [-_a-z0-9] kept
    PROJECT="$(basename "${PROJECT_DIR}" | LC_ALL=C tr '[:upper:]' '[:lower:]' | LC_ALL=C tr -cd 'a-z0-9_-')_devcontainer"
fi

FORMER_VOLUMES=""
for RENAME in "${VOLUME_RENAMES[@]}"; do
    if volume_exists "${PROJECT}_${RENAME%%:*}"; then
        FORMER_VOLUMES="${FORMER_VOLUMES} ${PROJECT}_${RENAME%%:*}"
    fi
done

if [ -z "${FORMER_VOLUMES}" ]; then
    echo "No volume with a former name found for compose project '${PROJECT}'."
    CANDIDATES="$(for RENAME in "${VOLUME_RENAMES[@]}"; do
        docker volume ls --filter "label=com.docker.compose.volume=${RENAME%%:*}" --format '{{.Label "com.docker.compose.project"}}'
    done | sort -u)"
    if [ -n "${CANDIDATES}" ]; then
        echo "Compose projects with volumes of the former names:"
        echo "${CANDIDATES}" | sed 's/^/  /'
        echo "Run the script again with the project name: bash .devcontainer/migrate-volumes.sh <compose-project-name>"
        exit 1
    fi
    echo "Nothing to migrate."
    exit 0
fi

RUNNING="$(docker ps -q --filter "label=com.docker.compose.project=${PROJECT}")"
if [ -n "${RUNNING}" ]; then
    echo "Stopping the running containers of compose project '${PROJECT}'..."
    # shellcheck disable=SC2086 # one argument per container id
    docker stop ${RUNNING} >/dev/null
fi

for RENAME in "${VOLUME_RENAMES[@]}"; do
    FORMER="${PROJECT}_${RENAME%%:*}"
    CURRENT="${PROJECT}_${RENAME##*:}"
    if ! volume_exists "${FORMER}"; then
        continue
    fi
    if ! volume_exists "${CURRENT}"; then
        # with these labels docker compose adopts the volume as its own
        docker volume create \
            --label "com.docker.compose.project=${PROJECT}" \
            --label "com.docker.compose.volume=${RENAME##*:}" \
            "${CURRENT}" >/dev/null
    elif [ -n "$(docker run --rm -v "${CURRENT}:/to" "${HELPER_IMAGE}" ls -A /to)" ]; then
        read -r -p "Volume ${CURRENT} already contains data. Overwrite its files of the same name with ${FORMER}? [y/N] " ANSWER || true
        if [[ ! "${ANSWER}" =~ ^[yY]$ ]]; then
            echo "Skipped ${FORMER}"
            continue
        fi
    fi
    echo "Copying ${FORMER} -> ${CURRENT}"
    docker run --rm -v "${FORMER}:/from:ro" -v "${CURRENT}:/to" "${HELPER_IMAGE}" cp -a /from/. /to/
done

echo ""
echo "Done. Rebuild the devcontainer and check the migrated data, then remove the former volumes:"
echo "  docker volume rm${FORMER_VOLUMES}"
