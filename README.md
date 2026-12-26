# Gitstitch

Merge `.gitignore` and `.gitattributes` templates from upstream sources into your own projects.

- The `.gitattributes` file is based on curated [GitHub gitattributes templates](https://github.com/gitattributes/gitattributes).
- The `.gitignore` file is based on curated [GitHub gitignore templates](https://github.com/github/gitignore).
- Most templates are copied verbatim, with minimal modifications where necessary.

## Contributing

Contributions are welcome!
Please see [CONTRIBUTING.md](CONTRIBUTING.md) to get started.

## Usage

Configuration is stored in `gitstitch.toml` in the root of the repository.

Install the required Python version and dependencies:
```bash
uv python install 3.14
uv sync
```

### Sync

The `sync` command fetches upstream templates and reports commit IDs with pin status.
By default, working trees are untouched, unless `--pull` is passed.

- The `.gitattributes` file is based on curated [GitHub gitattributes templates](https://github.com/gitattributes/gitattributes).
- The `.gitignore` file is based on curated [GitHub gitignore templates](https://github.com/github/gitignore).

To sync and preview templates for the `gitstitch` project, run:
```bash
uv sync --locked
uv run gitstitch sync gitstitch
uv run gitstitch check gitstitch
```

> Source checkouts default to `../gitignore` and `../gitattributes`, relative to the manifest.
> Only `sync` uses the network.
> Use `--manifest PATH` before any subcommand to work from another directory.

### Generate

The `generate` command shows the same diff as `check` for the same project selection. Neither writes files unless `--write` is passed.
- `generate` exits with status `0` after a successful preview, even if files need updating.
- `check` exits with status `1` if files need updating, so use it in CI.

To apply the generated files to a project, run:
```bash
uv run gitstitch generate --write gitstitch
```

## License

This project is licensed under the MIT License.
See the [LICENSE](LICENSE) file for details.
