# Contributing

Bug reports, ideas and pull requests are welcome. For a bug, the
[bug report form](https://github.com/drak42/3dprintmon/issues/new/choose) asks
for what's needed to reproduce it.

## Development

Python 3.12 or newer.

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

Before every commit, all of these must pass (GitHub Actions runs them on
Linux, macOS and Windows):

```bash
.venv/bin/ruff check src tests
.venv/bin/mypy
.venv/bin/pytest
```

- **Layout:** the logic is plain Python in `src/printmon/` (Moonraker client,
  status, events, policy, settings, autostart) with full tests; the Qt parts
  are in `src/printmon/gui/` and stay thin.
- **Style:** type hints everywhere (mypy strict), lines up to 100 characters,
  `pathlib` for paths, frozen dataclasses for values, a docstring on every
  module saying what it does and what it doesn't.
- **Tests** never contact a real printer or touch your home folder: they use
  the stand-in Moonraker in `tests/conftest.py`, a temporary settings file,
  and Qt's offscreen platform. New behaviour comes with tests; a bug fix with a
  test that would have caught it.
- **Docs** are part of the change: README, `CHANGELOG.md` and `docs/Roadmap.md`.
- **Commits** follow [Conventional Commits](https://www.conventionalcommits.org/)
  (`feat: ...`, `fix: ...`, `docs: ...`, `chore(release): X.Y.Z`).

## Pictures and packages

- `docs/demo/make_media.py` and `docs/demo/make_banner.py` make the README's
  pictures (`pip install -e ".[demo]"`, run with `QT_QPA_PLATFORM=offscreen`).
- `packaging/` holds the launcher and icon for the packaged apps; the release
  workflow builds them with PyInstaller (`pip install -e ".[bundle]"`).

# Releasing

1. Make sure `main` is green on GitHub Actions.
2. Set the new version in `src/printmon/version.py` (`__version__`).
3. In `CHANGELOG.md`, move the entries under `[Unreleased]` into a new
   `## [X.Y.Z] - YYYY-MM-DD` section, starting with a one-line summary (and a
   picture with an absolute `raw.githubusercontent.com` link when there is
   something to see), and update the comparison links at the bottom. In
   `docs/Roadmap.md`, move the release's items to **Done**.
4. Commit (`chore(release): X.Y.Z`) and push to `main`.
5. Tag and push: `git tag -a vX.Y.Z -m "3dprintmon X.Y.Z"` then
   `git push origin vX.Y.Z`.

Pushing the tag runs `.github/workflows/release.yml`: it checks the tag
matches the version, runs the checks, builds the package, publishes the GitHub
release with that version's changelog section as notes, builds the packaged
apps for Windows, macOS and Linux and attaches them, and uploads the package
to PyPI with trusted publishing. PyPI never accepts the same version twice.
