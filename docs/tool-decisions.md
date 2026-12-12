# Engineering decisions

## Purpose

This curated template provides a standard starting point for modern Python applications.
It is optimized for both human and AI-assisted development, using strict best practices.

### Principles

1. **Correctness first:** Catch defects with static analysis and tests before runtime.
2. **Convention over configuration:** Prefer widely adopted standards with minimal customization.
3. **Reproducibility:** Lock project dependencies and use consistent validation across local development and CI.
4. **Explicit exceptions:** Disable rules only when they conflict with project goals or produce unreasonable false positives.
5. **Minimal dependencies:** Add tooling only when it fulfills a distinct requirement.
6. **Maintainability:** Prefer configurations that remain understandable and practical as tools evolve.

### Exceptions policy

- Exceptions should live in `pyproject.toml` rather than in code comments.
- Correctness rules should not be disabled globally.
- Exceptions must target the narrowest reasonable scope.
- Explain non-obvious exceptions with comments.
- Formatter-compatible linting takes precedence over redundant formatting checks.
- Agent-generated changes must not weaken validation to achieve passing checks.
- If a rule seems too strict, the agent should ask for human approval before disabling it.

### Validation

The template must pass the following checks:
- Dependency synchronization using the committed lockfile.
- Ruff formatting and linting.
- ty static type checking.
- pytest tests with coverage.
- Building source and wheel distributions and validating them with Twine.
- Building and executing the packaged application.
- Git hooks and CI on supported platforms.

## Tooling decisions

| Choice | Rationale |
|---|---|
| Python 3.14 | Modern features without legacy compatibility requirements |
| pyproject.toml | Standard centralized tool configuration |
| uv | Unified Python, environment, dependency, lockfile, and build management |
| uv_build | Lightweight packaging for pure-Python projects |
| Ruff | Unified formatting and linting |
| ty | Fast, modern static type checking |
| Twine | Strict validation of distribution metadata and README rendering |
| `logging` | Built-in and supports configurable handlers. |
| `argparse` | Built-in with argument validation and help text generation. |
| pytest | Fixtures, parametrization, readable assertions, and a broad plugin ecosystem.  |
| pytest-cov | Branch and statement coverage reporting |
| prek | Fast, repeatable Git hooks |
| EditorConfig | Standardized editor configuration |
| .gitattributes | Standardized line endings and text file handling |
| .gitignore | Standardized ignore rules for common tools and environments |

> Review major tooling decisions annually and when a significant new release changes the tradeoffs.
> Evaluate alternatives against correctness, reproducibility, maintainability, speed, agent suitability, and portability.

**Alternative libraries to consider:**
- [`unittest`](https://docs.python.org/3/library/unittest.html) built-in library with test ergonomics and plugin support.
- [Loguru](https://loguru.readthedocs.io/) offers a simpler logging API, convenient sinks, and richer exception output.
- [Click](https://click.palletsprojects.com/) supports composable command groups.
- [Typer](https://typer.tiangolo.com/) builds a type-hint-driven CLI on Click.

### Environment

These commands were used to initialize the project:
```bash
uv init --package --build-backend uv --python 3.14 --no-workspace
uv python pin 3.14
uv add --dev ruff ty pytest pytest-cov prek twine
```

Where:
- `--package` creates a `src/` layout with an importable Python package.
- `--build-backend uv` uses the uv build backend for packaging
- `--no-workspace` avoids creating a workspace for multi-package projects

Commit `uv.lock` to ensure reproducible dependency resolution.
Locally, `uv sync` and `uv run` use the existing compatible lockfile and update it only when dependency changes require it.
Use `--locked` in CI so outdated lockfiles fail instead of being updated.

### format and lint

Ruff is used for unified formatting and linting, defined in `pyproject.toml`.

**Formatter**:
- [Formatter configuration](https://docs.astral.sh/ruff/formatter/#configuration)
- `docstring-code-format = true` enables formatting of code blocks in docstrings.
- `line-ending = "auto"` uses the existing line ending of the file, letting `git` handle line endings based on `.gitattributes`.

**Linter**:
- This project uses [Linter rule categories](https://docs.astral.sh/ruff/linter/#rule-categories).
- Security rules are enabled in this security-conscious template repo.
- Pedantic and restriction are enabled for even stricter consistency enforcement by default.
- Specific ignores are added to `pyproject.toml` as they are discovered too strict or against preferences.
- [Ruff rules list](https://docs.astral.sh/ruff/rules).

### Type check

Type checking is configured with `ty` to be strict and compatible with Ruff formatting and linting.

**Type checker**:
- [Recommended Configuration](https://docs.astral.sh/ty/coming-from-mypy-or-pyright/#recommended-configuration).
- The `pyproject.toml` configuration is based on the **even stricter** recommended configuration.
- Ruff also uses `extend-select` to include `ANN`, `PYI`, and `PGH003` rules.

### Git hooks

Prek is used for fast Git hooks, which are configured in `prek.toml`.
- [Configuration guide](https://prek.j178.dev/configuration)
- [Quickstart: New to pre-commit style workflows](https://prek.j178.dev/quickstart/#new-to-pre-commit-style-workflows)

This was initialized with:
```bash
uv run prek init
uv run prek validate-config prek.toml
uv run prek install
```

The configuration enables both built-in and custom hooks:
- Added several [Built-in Hooks](https://prek.j178.dev/reference/built-in-hooks).
- Ensures source files follow the naming convention of `src/<package_name>/<module_name>.py`.
- Ensures test files follow the naming convention of `tests/test_<module_name>.py`.
- The local `pre-commit` hook applies available Ruff formatting, lint, and type fixes.
- The local `pre-push` hook also runs tests before pushing to the remote repository.
- [Actionlint](https://github.com/rhysd/actionlint) hook is used to validate GitHub Actions workflow files (version maintained by `prek update`).

> Tests are not run on pre-commit to keep the commit process fast.

### Distribution validation

[Twine](https://twine.readthedocs.io/en/stable/) is used to validate the source distribution and wheel after building with `uv build`.
- Twine checks the distribution metadata and README rendering, but does not install or execute the packaged application.
- Should be used in GitHub Actions, not in prek hooks.

### Continuous integration

[GitHub Actions](https://docs.github.com/en/actions) enforces the same quality standards used locally.

**Quality checks:**
- Run Ruff, ty, prek, and actionlint checks once on Linux rather than duplicating them.
- [Using uv in GitHub Actions](https://docs.astral.sh/uv/guides/integration/github)
- [Prek CI integration](https://prek.j178.dev/ci)

**Tests:**
- Test Python 3.14 on Linux, Windows, and macOS.
- Test Python 3.15 on Linux for forward compatibility.
- Collect pytest coverage across the test matrix.

**Build:**
- Build both the source distribution and wheel with `uv build`, then validate them with Twine.
- Run `twine check --strict` on the resulting distributions.
- Install the wheel in an isolated environment for a CLI smoke test.

**Security:**
- [GitHub Dependency Review](https://github.com/actions/dependency-review-action)
- Audit locked dependencies on pull requests targeting `main`, weekly on Monday at 07:17 UTC, and on manual dispatch.
- Run dependency review only on pull requests to eligible non-fork repositories with the dependency graph enabled.
  For eligible private repositories, enable GitHub Code Security and set the Actions repository variable `ENABLE_DEPENDENCY_REVIEW` to `true`.
- Use read-only permissions unless elevated access is required.

**Workflow decisions:**
- Run Quality, Tests, and Build on pull requests targeting `main`, pushes to `main`, and manual dispatch.
- Run Quality without path filters because its hooks check files throughout the repository.
- Keep release and deployment workflows optional.
- Use the committed `uv.lock` for CI reproducibility, but allow plain `uv sync` in local development.
- Pin Actions to immutable commit SHAs.

### Editor config

The [`.editorconfig`](https://editorconfig.org/) defaults to UTF-8, LF, four-space indentation, a final newline, and no trailing whitespace.

> Line endings should always match the `.gitattributes` configuration.
> Git checks out text files with LF by default, with CRLF for Windows specific files.

### Git attributes

The `.gitattributes` file is based on curated [GitHub gitattributes templates](https://github.com/gitattributes/gitattributes).

Rules include:
- [Common](https://github.com/gitattributes/gitattributes/blob/master/Common.gitattributes)
- [Dev Container](https://github.com/gitattributes/gitattributes/blob/master/Global/DevContainer.gitattributes)
- [Visual Studio Code](https://github.com/gitattributes/gitattributes/blob/master/Global/VisualStudioCode.gitattributes)
- [Python](https://github.com/gitattributes/gitattributes/blob/master/Python.gitattributes)

> Change in Common: Text files use `eol=lf` by default, instead of OS-specific line endings.

### Git ignore

The `.gitignore` file is based on curated [GitHub gitignore templates](https://github.com/github/gitignore).
It is intended to cover the most common environments and tools used in Python development.
Most templates are copied verbatim, with minimal modifications where necessary.

Generic files and operating systems:
- [Archives](https://github.com/github/gitignore/blob/main/Global/Archives.gitignore)
- [Backup](https://github.com/github/gitignore/blob/main/Global/Backup.gitignore)
- [Linux](https://github.com/github/gitignore/blob/main/Global/Linux.gitignore)
- [macOS](https://github.com/github/gitignore/blob/main/Global/macOS.gitignore)
- [Windows](https://github.com/github/gitignore/blob/main/Global/Windows.gitignore)

IDEs and editors:
- [Cursor](https://github.com/github/gitignore/blob/main/Global/Cursor.gitignore)
- [Eclipse](https://github.com/github/gitignore/blob/main/Global/Eclipse.gitignore)
- [Emacs](https://github.com/github/gitignore/blob/main/Global/Emacs.gitignore)
- [JetBrains (PyCharm)](https://github.com/github/gitignore/blob/main/Global/JetBrains.gitignore)
- [Kate](https://github.com/github/gitignore/blob/main/Global/Kate.gitignore)
- [KDevelop4](https://github.com/github/gitignore/blob/main/Global/KDevelop4.gitignore)
- [Sublime Text](https://github.com/github/gitignore/blob/main/Global/SublimeText.gitignore)
- [Vim](https://github.com/github/gitignore/blob/main/Global/Vim.gitignore)
- [Visual Studio Code](https://github.com/github/gitignore/blob/main/Global/VisualStudioCode.gitignore)
- [Zed](https://github.com/github/gitignore/blob/main/Global/Zed.gitignore)

AI development:
- [Agents](https://github.com/github/gitignore/blob/main/Global/Agents.gitignore)
- [Oh My OpenAgent](https://github.com/github/gitignore/blob/main/Global/OhMyOpenAgent.gitignore)

Development and build tools:
- [Python](https://github.com/github/gitignore/blob/main/Python.gitignore)

> Custom rules can be appended to the end of `.gitignore` as needed.
