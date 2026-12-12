# Contributing

Thank you for considering contributing to this project!
Contributions of all kinds are welcome, including bug reports, feature requests, documentation improvements, and code contributions.

The project is hand crafted for personal use and strict enforcement of code quality, especially for AI agents.
See [tool decisions](docs/tool-decisions.md) for rationale behind the modern tooling and best practices.

## Index

- [Setup](#setup)
- [Development](#development)
- [Editor](#editor)
- [Git workflow](#git-workflow)

## Setup

Fork the repository, then clone your fork with `git clone <repo-url>` or `gh repo clone <repo-url>`.

Install [uv](https://docs.astral.sh/uv/getting-started/installation/), then run these commands from the repository root:
```bash
uv python install 3.14
uv sync --locked
uv run prek install
```

Use `uv add <package>` to add a runtime dependency, or `uv add --dev <package>` to add a development dependency.

## Development

By default, follow [PEP 8](https://peps.python.org/pep-0008/) unless otherwise specified by the [Python style guide](docs/spec/style-guide.md).
Update tests for behavioural changes and update relevant documentation when modifying functionality.

### Testing

Tests are grouped by scope:
- `tests/unit/` is for testing individual functions and classes in isolation.
- `tests/integration/` is for verifying interactions between components, including end-to-end CLI behaviour.

Run the test suite with coverage reporting:
```bash
uv run pytest --cov --cov-report=term-missing
```

> Minimum combined coverage across `src/` and `scripts/` is set to **80%** in `pyproject.toml`.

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

### Git hooks

Several hooks are configured in `prek.toml`:
- The `pre-commit` hook applies available Ruff formatting, lint, and type fixes.
- The `pre-push` hook also runs tests before pushing to the remote repository.

Validate the hook configuration and reinstall hooks with:
```bash
uv run prek validate-config prek.toml
uv run prek install
```

Run both local hook stages with:
```bash
# Run pre-commit checks on all tracked files
uv run prek run --all-files --stage pre-commit
# Run all pre-push hooks, including tests
uv run prek run --all-files --stage pre-push
```

Update hook dependencies with:
```bash
uv run prek update
```

### Packaging

Remove `dist/` before building if it contains stale distributions.
Build and check the source distribution and wheel locally with:
```bash
uv build --no-sources
uv run --locked twine check --strict "dist/*"
```

### Continuous integration

Quality, Tests, and Build workflows run on pull requests targeting `main`, pushes to `main`, and manual runs.

- [Quality](.github/workflows/quality.yml): Formatting, linting, type checking, Git hook checks, and workflow validation (not tests).
- [Tests](.github/workflows/test.yml): pytest coverage on Linux with Python 3.14 and 3.15, and on Windows and macOS with Python 3.14.
- [Build](.github/workflows/build.yml): Build the source distribution and wheel, check them with Twine, install the wheel in an isolated environment, and smoke-test the CLI.
- [Security](.github/workflows/security.yml): Audits locked dependencies on pull requests targeting `main`, weekly on Monday, and on manual dispatch. Runs dependency review on eligible pull requests.

## Editor

[Visual Studio Code](https://code.visualstudio.com/) is the recommended IDE, although any editor can be used.
The project includes a `.vscode/` directory with recommended extensions and settings.

### VS Code tasks

The project includes several VS Code tasks for common development workflows:
- **Sync** - Installs dependencies from the lockfile without changing it.
- **Run gitstitch** - Runs the CLI with various arguments.
- **Test** - Runs the test suite with coverage reporting.
- **Build distributions** - Builds the source distribution and wheel.
- **Check distributions** - Builds the distributions, then checks them with Twine.
- **Prek: Install hooks** - Installs the `pre-commit` and `pre-push` hooks.
- **Prek: Run pre-commit (lint)** - Runs the `pre-commit` hook on all files: Ruff formatting, lint, and type fixes.
- **Prek: Run pre-push (lint + tests)** - Runs the `pre-push` hook on all files, which includes the test suite.
- **Prek: Uninstall hooks** - Uninstalls the `pre-commit` and `pre-push` hooks.

## Git workflow

### Issue tracking

Before opening an issue, search existing issues to avoid duplicates.
Include relevant environment details, steps to reproduce, expected behaviour, and actual behaviour when reporting bugs.

### Check out a branch

If necessary, ensure the upstream repository is configured as a remote:
```bash
git remote -v
git remote add upstream <upstream-repo-url>
```

Before working on a change, pull the latest upstream changes and check out a new branch:
```bash
git switch main
git pull --ff-only upstream main
git switch -c <branch-name>
```

> Direct collaborators can use `origin` instead of `upstream`.

### Commits

Format your commit message according to
[Conventional Commits](https://www.conventionalcommits.org/en/v1.0.0/)
and the
[Commits Cheatsheet](https://gist.github.com/qoomon/5dfcdf8eec66a051ecd85625518cfd13)

- Keep commits focused on a single logical change.
- Include related implementation, tests, and documentation in the same commit where appropriate.
- Avoid combining unrelated fixes, features, and refactoring.

```bash
git add <files>
git commit -m "fix: a descriptive commit message"
```

### Pull requests

Ensure all applicable local checks pass before submitting a pull request:
```bash
uv run --locked prek run --all-files --stage pre-push
```

Target `main`, explain what changed, why, and how you validated it.
Link any related issue with `#` followed by the issue number.

> All required CI checks must pass before merging.
