# Releases

Versioning follows SemVer and is automated with
[release-please](https://github.com/googleapis/release-please-action).

## How it works

- Workflow: `.github/workflows/release-please.yml`, runs on every push to `main` and opens the release PR against `main` (`target-branch: main`, because `develop` is the default branch).
  The action is pinned to the commit SHA of `v5.0.2`; permissions are scoped to the job
  (`contents`, `issues`, `pull-requests`: write) and only the built-in `GITHUB_TOKEN` is used.
- Config: `release-please-config.json` (`release-type: python`,
  `bump-minor-pre-major: true`, so a breaking change bumps the minor while < 1.0.0).
- Current version: `.release-please-manifest.json`.
- Single version source: `version` in `pyproject.toml`. release-please also updates the
  project's own entry in `uv.lock` (`extra-files`), so `uv sync --locked` keeps passing.

## What a release publishes

Each merge to `main` with releasable commits (`feat`, `fix` or a breaking change) opens or
updates a release PR with the new version and
`CHANGELOG.md` (generated from Conventional Commits; never edited by hand).
Merging that PR is a human decision and creates the `vX.Y.Z` tag and the GitHub Release.
No package is published to an index.

## Notes

- The repository must allow GitHub Actions to create pull requests
  (*Settings > Actions > General*).
- PRs created with `GITHUB_TOKEN` do not trigger CI: before merging the release PR,
  run `sh scripts/verify.sh` (includes `uv sync --locked`) on its branch.
