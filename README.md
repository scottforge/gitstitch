# Gitstitch

Merge `.gitignore` and `.gitattributes` templates from upstream sources into your own projects.

## Usage

Gitstitch needs Python 3.14 and Git.

Configuration is stored in `gitstitch.toml` in the root of the repository.

### Sync

The `sync` command downloads the latest templates from GitHub and updates the local cache.

- The `.gitignore` file is based on curated [GitHub gitignore templates](https://github.com/github/gitignore).
- The `.gitattributes` file is based on curated [GitHub gitattributes templates](https://github.com/gitattributes/gitattributes).

To sync and preview templates, run the following commands:
```bash
uv sync --locked
uv run gitstitch sync
uv run gitstitch check
```

> Source checkouts default to `../gitignore` and `../gitattributes`, relative to the manifest.
> Only `sync` uses the network.
> Use `--manifest PATH` before the `sync` command to work from another directory.

### Generate

To write the templates to the target repository, run:
```bash
uv run gitstitch generate <target> --write
```

> Omit the project `<target>` name to select every project in the manifest.

## Development

### Setup

Install [uv](https://docs.astral.sh/uv/) and create the local environment:
```bash
uv python install 3.14
uv sync
```

### Testing

Run the isolated test suite with coverage reporting:
```bash
uv run pytest --cov=src --cov-report=term-missing
```

### Linting

Run formatting, linting, and type checks with:
```bash
uv run ruff format --check
uv run ruff check
uv run ty check
```

Fix the formatting, linting, and type issues with:
```bash
uv run ruff format
uv run ruff check --fix
uv run ty check --fix
```

### Pre-commit hook

Before each commit, the hook runs fixes for Ruff formatting, Ruff linting, and ty.

Install the optional pre-commit hook:
```bash
uv run pre-commit install
```

To run every hook manually:
```bash
uv run pre-commit run --all-files
```

## License

The upstream attributes templates retain their [MIT notice](LICENSE.gitattributes).
