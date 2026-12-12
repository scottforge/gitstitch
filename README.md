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

The `sync` command downloads the latest templates from GitHub and updates the local cache.

- The `.gitignore` file is based on curated [GitHub gitignore templates](https://github.com/github/gitignore).
- The `.gitattributes` file is based on curated [GitHub gitattributes templates](https://github.com/gitattributes/gitattributes).

To sync and preview templates, run the following commands:
```bash
uv sync --locked
uv run gitstitch sync gitstitch
uv run gitstitch check gitstitch
```

> Source checkouts default to `../gitignore` and `../gitattributes`, relative to the manifest.
> Only `sync` uses the network.
> Use `--manifest PATH` before the `sync` command to work from another directory.

### Generate

To write the templates to the target repository, run:
```bash
uv run gitstitch generate --write gitstitch
```

> Omit the project `<target>` name to select every project in the manifest.

## License

This project is licensed under the MIT License.
See the [LICENSE](LICENSE) file for details.
