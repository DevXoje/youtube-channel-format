# 0001. Python with uv, ruff, pyright strict and pytest

Status: accepted

## Context

The repository needs a reproducible toolchain whose local gate equals CI,
consistent with life-os.

## Decision

- Python >= 3.13 managed by uv; `uv.lock` is committed and CI installs with
  `uv sync --locked`.
- ruff for formatting and lint, pyright in strict mode, pytest for tests.
- gitleaks (pinned version, checksum verified in CI) as the secret scanner. It
  needs no external service or API key, unlike GitGuardian.
- `scripts/verify.sh` is the only quality gate; CI runs exactly that script.

## Consequences

Contributors need uv, git and gitleaks installed; `scripts/setup.sh` checks
them. No coverage threshold yet: it is set after the first product code is
measured.

Planned in #17 (real ffmpeg integration tests for the media checks), not done
yet: contributors will also need ffmpeg (`ffmpeg` and `ffprobe`). It stays
optional locally: without it those tests are skipped with a warning. CI will
install a pinned ffmpeg binary with its checksum verified, like gitleaks, so the
tests always run there.
