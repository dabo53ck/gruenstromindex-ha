# Contributing

Bug reports, ideas and pull requests are welcome.

## Reporting a problem

Use the [issue forms](https://github.com/dabo53ck/gruenstromindex-ha/issues/new/choose).
Diagnostics and a debug log help most (see
[Troubleshooting](README.md#troubleshooting)).

For questions about how to use it, use
[Discussions](https://github.com/dabo53ck/gruenstromindex-ha/discussions).

## Making a change

1. Fork the repository and branch from `main` (`fix/…`, `feat/…`, `docs/…`).
2. Write a test for the behaviour first (see [docs/testing.md](docs/testing.md)).
3. Keep the checks green:

   ```bash
   ruff check . && ruff format --check . && mypy && pytest --cov
   ```

4. Add a line to the `Unreleased` part of [CHANGELOG.md](CHANGELOG.md).
5. Open a pull request against `main`. Commit messages are one plain English
   sentence in the imperative, for example `Fix duplicate devices after a restart`.

Home Assistant does not run on native Windows; run the tests on Linux, macOS,
WSL or in a container.
