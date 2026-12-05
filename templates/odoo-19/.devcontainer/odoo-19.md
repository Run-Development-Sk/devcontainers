# Odoo 19 CE

Odoo 19 CE devcontainer [`odoo-19`](https://github.com/Run-Development-Sk/devcontainers).
Adds Odoo 19 CE development environment to project.

## Installation

Copy the contents of the `templates/odoo-19` folder into the project folder.

In a project upgraded from an older version of this template, also:

- if the project uses the `ai-agents` or `ai-agents-with-harness` feature,
  apply the `.devcontainer/docker-compose.yml` step of its descriptor
  (`.devcontainer/ai-agents.md` or `.devcontainer/ai-agents-with-harness.md`)
  again: the copy of this template overwrites the file, including the agents'
  volumes (and, with `ai-agents`, the AI harness mount),
- run `bash .devcontainer/migrate-volumes.sh` on the host before rebuilding the
  devcontainer. It copies the data of the renamed volumes of the `app` service
  into the volumes of the current names; its header describes the details.
  Once the rebuilt devcontainer works with the migrated data, remove the former
  volumes by the `docker volume rm` command the script prints,
- rename the `ODOO_PORT_*_MAPPING` variables in `.devcontainer/.env` to
  `APP_PORT_*_MAPPING`.

In a newly installed project, delete `.devcontainer/migrate-volumes.sh`: there
are no former volumes to migrate.

Reopen project in devcontainer.

## Removal

Delete everything that was added on installation, but ignore installation removals.

Reopen project in locally.
