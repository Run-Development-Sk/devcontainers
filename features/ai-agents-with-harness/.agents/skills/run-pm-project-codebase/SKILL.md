---
name: run-pm-project-codebase
description: >-
  Orientation in the source code of the managed project at $PM_PROJECT_PATH,
  regardless of its technology – finding the relevant files, reading its
  documentation and linking findings and git branches to tickets. Use when
  technical context from the managed project's source is needed, or to find
  the branches of a ticket or the ticket of a branch.
---

# run-pm-project-codebase

Skill for obtaining technical context from the managed project's source code.
This workspace is the AI/orchestration layer; the real code lives at
`$PM_PROJECT_PATH` (defined in `docs/pm-project-info.md`).

## When to use

- checking the existing implementation before proposing a solution,
- finding modules, models, views, configuration, permissions,
- reading the project documentation,
- linking a requirement/ticket to a specific place in the code,
- finding the branches (and their changes) of a ticket, or the ticket of a
  branch.

## Procedure

1. Read `docs/pm-project-info.md`. If `$PM_PROJECT_PATH` is not set, the source
   code is not linked – say so and do not look for it elsewhere.
2. Read the source project's own agent instructions if present
   (`$PM_PROJECT_PATH/AGENTS.md`, `CLAUDE.md`, `README`), then its
   documentation at `$PM_PROJECT_DOCS_PATH`.
3. Search the code with `rg` (ripgrep):
   ```bash
   rg -n "<search_term>" "<PM_PROJECT_PATH>"
   rg --files "<PM_PROJECT_PATH>" | rg "<pattern>"
   ```
4. Orient yourself by the conventions of the given stack. For an Odoo module:
   `__manifest__.py` (dependencies, data), `models/`, `views/`, `security/`
   (`ir.model.access.csv`, record rules).
5. Link git branches to tickets – only when `$PM_PROJECT_BRANCH_PATTERN` is
   set. Turn the whole pattern into a regex: `<id>` becomes the ticket id
   (ticket -> branches) or the named group `(?P<id>[0-9]+)` (branch ->
   ticket), any other `<name>` becomes `.+`, `[…]` becomes `(…)?`, `(a|b)`
   stays, and every other character is literal (escape regex metacharacters
   such as `.`). Match it against the whole ref name,
   `^refs/(heads|remotes/[^/]+)/<regex>$`, so the pattern itself decides what
   may precede and follow the id – ticket `8200` does not match
   `ticket-82001`. For `(ticket|tiket)-<id>[-<suffix>]`:

   - ticket -> branches:
     `^refs/(heads|remotes/[^/]+)/(ticket|tiket)-8200(-.+)?$`,
   - branch -> ticket:
     `^refs/(heads|remotes/[^/]+)/(ticket|tiket)-(?P<id>[0-9]+)(-.+)?$`.

   A branch name that does not match carries no ticket – do not guess one.

   `<base>` is the default branch: `origin/HEAD`, or `main` / `master`
   (whichever exists) when `origin/HEAD` is not set.

   ```bash
   git -C "<PM_PROJECT_PATH>" symbolic-ref --short refs/remotes/origin/HEAD
   # ticket -> branches (local and remote) and their changes against <base>
   git -C "<PM_PROJECT_PATH>" branch -a --format='%(refname)' | rg '<regex>'
   git -C "<PM_PROJECT_PATH>" log --oneline <base>..<branch>
   git -C "<PM_PROJECT_PATH>" diff --stat <base>...<branch>
   # branch -> ticket id, then load the ticket via run-pm-tickets
   git -C "<PM_PROJECT_PATH>" symbolic-ref HEAD | rg -o -r '$id' '<regex>'
   ```

## Rules

- Respect the source project's own rules (its `AGENTS.md`).
- **Do not change** the source project unless the user explicitly asks for it;
  a task belonging to this workspace, or a proposal-only prompt ("navrhni"),
  never modifies it (`.agents/rules/run.explicit-change-only.md`).
- Link findings to tickets (via `run-pm-tickets`) and feed them into planning
  (`run-pm-plan-next`).

## Related

- `run-pm-tickets`, `run-pm-plan-next`, `run-pm-project-answer-questions`,
- `docs/pm-project-info.md` (`$PM_PROJECT_PATH`, `$PM_PROJECT_DOCS_PATH`,
  `$PM_PROJECT_BRANCH_PATTERN`).
