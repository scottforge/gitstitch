# Gitstitch

Merge `.gitignore` and `.gitattributes` templates from upstream sources into your own projects.

## Features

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

## Usage

Configuration is stored in `gitstitch.toml` in the root of the repository.

Install the required Python version and project dependencies, then run the project:
```bash
uv python install 3.14
uv sync
uv run template-python
```

## Development

### Testing

Run the test suite with coverage reporting:
```bash
uv run pytest --cov=src --cov-report=term-missing
```

### Linting

Check for formatting, linting, and type issues with:
```bash
uv run ruff format --check
uv run ruff check
uv run ty check
```

Apply available automatic fixes:
```bash
uv run ruff format
uv run ruff check --fix
uv run ty check --fix
```

> Some issues may require manual fixes.

### Prek hooks

Several hooks are configured in `prek.toml`:
- The `pre-commit` hook runs Ruff formatting, Ruff linting, and type checks.
- The `pre-push` hook runs tests before pushing to the remote repository.

Validate and install all hooks with:
```bash
uv run prek validate-config prek.toml
uv run prek install
```

To run all hooks manually:
```bash
# Check all existing files
uv run prek run --all-files
```
uv run pre-commit run --all-files
```

## License

This project is licensed under the MIT License.
See the [LICENSE](LICENSE) file for details.
