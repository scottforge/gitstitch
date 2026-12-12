# Agent workflow

## Logging and CLI output

- The entry point is `gitstitch.main:main`.
- Use `logging.getLogger(__name__)` for messages and diagnostics. Use `DEBUG` for tracing, `INFO` for routine messages, and `WARNING` for recoverable problems. Do not use `print()` or `sys.stdout.write()` for diagnostics.
- Log exception details and tracebacks at `ERROR` with `logger.exception()`. Use `CRITICAL` for a brief fatal-failure notice without a traceback so it stays terse at `--log-level CRITICAL`.
- Keep end-user output on stdout regardless of log level and diagnostics on stderr. `argparse` handles help and usage exits.

## Python and tooling

- Read the [style guide](docs/spec/style-guide.md) before editing Python. Target Python 3.14 even though CI also tests 3.15.
- Write complete google-style docstrings to all functions and methods in `src/` and `scripts/`, even if they are private.
- Follow the [exceptions policy](docs/tool-decisions.md#exceptions-policy) instead of weakening checks to pass. CI uses ty, while the provided VS Code settings use BasedPyright for extra feedback. For example, use `_ =` when deliberately discarding a call result that BasedPyright flags.

## Setup and verification

- Use `uv sync` and `uv run` for local work. CI and installed prek hooks use `--locked`, so run `uv sync` if the lockfile is stale.
- Integration tests need the installed commands on `PATH`. Run them through `uv run pytest tests/integration/`, or focus on a unit test with `uv run pytest tests/unit/test_<module>.py::test_<function>`.
- Match [CI coverage](.github/workflows/test.yml) with `uv run pytest --cov --cov-report=term-missing`. The 80% coverage gate includes branches in `src/` and `scripts/`.
- Run `uv run prek run --all-files --stage pre-commit` for local checks. Use `--stage pre-push` to include the unit and integration test hooks. Either stage can apply fixes, unlike CI's Ruff and ty commands.
- Run `uv run prek validate-config prek.toml` after hook edits. For workflow edits, run `uv run prek run actionlint --all-files --stage pre-commit`.
- For packaging changes, run `uv lock --check`, `uv build --no-sources`, then `uv run twine check --strict "dist/*"`. Follow the [Build workflow](.github/workflows/build.yml) to smoke-test the wheel from a fresh venv outside the checkout.
- Preview a rename with `uv run scripts/rename_project.py new-project-name`. Test `--write` in a disposable clean Git checkout because it rewrites tracked files and moves the package directory. See the [rename spec](docs/spec/rename-project.md).
