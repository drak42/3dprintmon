# Roadmap

Items move from **Next** to **Done** as they ship; `CHANGELOG.md` records the
details of each release.

## Done

### 0.1.0 (2026-11-28): the first release

- Tray icon, notifications and status window for several Moonraker printers.
- `status`, `add`, `remove`, `list`, `config-path` commands.
- Checks (ruff, mypy, pytest) on Linux, macOS and Windows in GitHub Actions.
- Checked against a real Creality K2 Plus (status command, and the tray code
  offscreen); not yet tried in a real desktop tray on each system.

### 0.2.0 (2026-11-28): the first public release

- Live updates, first-layer and almost-done notices, hard-to-miss failures,
  quiet hours and snooze, thumbnails and camera pictures, a settings window
  and starting at login.
- Packaged apps for Windows, macOS and Linux; published on PyPI; the
  repository made public.

### 0.3.0 (2026-11-29): printers from BatchSlicer

- Import the printers set up in BatchSlicer, or keep watching them as they
  change; API keys from environment variables (`api_key_env`).

## Next

- Try the tray and notifications on real Linux, macOS and Windows desktops,
  and the packaged apps on each.

## Later

- **OctoPrint** printers.
- **Layer progress** (layer N of M) in the window where the printer reports it.
- **Print history:** a log of finished and failed prints with their times.
- **Signed apps** for macOS and Windows, so the first-start warnings go away.
- **Intel Mac** download (the packaged macOS app is for Apple silicon).
