# youtube-channel-format

YouTube channel format: the contract of a channel repo and its reference
reader, the `channel_format` package. The format is specified in
[docs/spec-v1.md](docs/spec-v1.md) and the
[phase contract](docs/phase-contract.md); new channels start from
[template/](template/). The backlog is in the issues (epic #1).

## Requirements

- [uv](https://docs.astral.sh/uv/) (Python >= 3.13 is installed by uv)
- git
- [gitleaks](https://github.com/gitleaks/gitleaks)

## Commands

| Command | What it does |
| --- | --- |
| `sh scripts/setup.sh` | Checks tools, installs dependencies, enables the versioned hooks. Idempotent. |
| `uv run ruff format .` | Formats the code. |
| `uv run ruff check .` | Lint and import order. |
| `uv run pyright` | Strict type checking. |
| `uv run pytest` | Tests. |
| `sh scripts/verify.sh` | The full gate; exactly what CI runs. |

## Contributing

Work starts from a GitHub issue, on a short branch `<type>/<n>-<slug>` from
`develop`, and lands through a pull request. See [AGENTS.md](AGENTS.md).

## License

Proprietary. All rights reserved. See [LICENSE](LICENSE).
