# AGENTS.md

Rules for agents and people working in this repository. Each rule names the
check that enforces it, when one exists.

## Project

youtube-channel-format. Stack and tooling decisions: [docs/adr/](docs/adr/).

## Verify

- `sh scripts/setup.sh` once per clone (enables `.githooks`). Orca runs it
  automatically on new worktrees via the `setup` hook in `orca.yaml`.
- `sh scripts/verify.sh` is the gate: `uv sync --locked`, ruff format and
  lint, pyright strict, pytest, gitleaks. CI (`.github/workflows/ci.yml`)
  runs exactly this script; never add a CI check that has no local command.
- Never weaken a check to pass: no deleted tests, no lowered thresholds, no
  `--no-verify`.

## Branch policy

Same model as life-os: feature branch → `develop` → `main`, always through
pull requests.

- `develop` is the integration branch and the base for every feature PR.
- `main` only receives PRs from `develop`.
- Branches are short-lived: `<type>/<issue>-<slug>` with Conventional Commit
  types (`feat`, `fix`, `chore`, `docs`, `ci`...).
- Direct commits on `main`/`develop` are blocked by `.githooks/pre-commit`;
  direct pushes to them by `.githooks/pre-push` (tests:
  `tests/test_git_hooks.py`). Local hooks prevent accidents; server-side
  branch protection is authoritative.
- Update a branch with `git merge origin/develop`; never rebase or force-push
  shared branches.

## Delivery

- Work comes from a GitHub issue; the PR says `Closes #<n>` with evidence per
  acceptance criterion and what was left out.
- Conventional Commits. Merge is a human decision.

## Secrets

Nothing secret is versioned (`.env` is ignored). `pre-commit` scans staged
changes with gitleaks; `verify.sh` scans the history. A finding is a real
failure: remove it from the commit and rotate the credential.
