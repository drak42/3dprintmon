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

## Next

- Try the tray and notifications on real Linux, macOS and Windows desktops.

## Later

- **Start with the computer** (`3dprintmon autostart on`): a desktop entry on
  Linux, a login item on macOS, a Startup shortcut on Windows.
- **OctoPrint** printers.
- **Thumbnail** of the current print in the window, from Moonraker's file metadata.
- **Settings window** for adding printers and choosing notifications without
  editing the file.
- **Layer progress** where the printer reports it.
- **Faster updates** through Moonraker's websocket instead of checking every few seconds.
- **Sound** with notifications, optionally.
- **Packaged downloads** (a Windows installer, a macOS app) for people without Python.
