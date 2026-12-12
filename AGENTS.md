# Agent workflow

## CLI and generated files

- The installed entry point is `gitstitch.cli:main`. Keep diffs and status output on stdout and CLI errors on stderr.
- `manifest.py` resolves profile inheritance and paths relative to the manifest. `generate.py` plans all selected outputs through `sources.py` and `render.py` before `output.py` writes any. The batch is not atomic if a later write fails.
- `check` and `generate` read pinned Git objects, not working-tree files.
  The lock records commit IDs only. Those objects must already exist in the local source checkouts (`../gitignore` and `../gitattributes` by default, relative to the manifest).
- Only `sync` uses the network. It can advance `commit = 'latest'` pins in the committed `gitstitch.toml.lock`, changing what `check` compares against.
  `sync --pull` also attempts to fast-forward source working trees. A dirty checkout can be skipped even when the pin advances.
- Use `uv run gitstitch check gitstitch` to check only this repo (exit 1 on drift or error).
  `generate` only previews unless given `--write`. Omitting the profile selects all destinations, including the sibling `../template-python` in the root manifest.
  Put `--manifest PATH` before the subcommand when using a fixture manifest.

## Python and tooling

- Read the [style guide](docs/spec/style-guide.md) before editing Python. Target Python 3.14 even though CI also tests 3.15.
- Write complete Google-style docstrings for functions and methods in `src/`, including private ones.
- Follow the [exceptions policy](docs/tool-decisions.md#exceptions-policy): put narrow exceptions in `pyproject.toml`. CI uses ty, while the supplied VS Code settings use BasedPyright.
- Log exception details and tracebacks at `ERROR` with `logger.exception()`. Use `CRITICAL` for a brief fatal-failure notice without a traceback so it stays terse at `--log-level CRITICAL`.

## Setup and verification

- For local development, use `uv sync` and `uv run` without `--locked`.
- Focused test: `uv run pytest tests/unit/test_manifest.py::test_project_inherits_outputs_through_forward_references`. Run `uv run pytest tests/integration` for CLI tests. They need Git and the installed console script, but use temporary local Git origins without network access.
- Match [CI's 80% coverage gate](.github/workflows/test.yml) with `uv run pytest --cov --cov-report=term-missing`. Coverage includes branches and CLI subprocesses.
- `uv run prek run --all-files --stage pre-commit` can apply Ruff and ty fixes. Switch to `--stage pre-push` to include both test suites. For non-mutating Python checks, use `uv run` with `ruff check`, `ruff format --check`, and `ty check`.
- Run `uv run prek validate-config prek.toml` after hook edits. For workflow edits, run `uv run prek run actionlint --all-files --stage pre-commit`.
- For packaging changes, run `uv lock --check`, `uv build --no-sources`, then `uv run twine check --strict "dist/*"`. The [build workflow](.github/workflows/build.yml) smoke-tests the installed wheel in a fresh venv from outside the checkout.
