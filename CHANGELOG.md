# Changelog

All notable changes to 3dprintmon are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.3.0] - 2026-11-29

Set your printers up once: 3dprintmon can import the printers set up in
[BatchSlicer](https://github.com/drak42/batch_slicer), or keep watching them
as they change.

![The settings window with Import from BatchSlicer and the option to also watch BatchSlicer's printers](https://raw.githubusercontent.com/drak42/3dprintmon/main/docs/images/settings-window.png)

Try it: `pipx upgrade 3dprintmon batchslicer`, then
`3dprintmon import-batchslicer` (BatchSlicer 0.24 or newer).

### Added

- **Printers from BatchSlicer**, so each printer is set up once:
  `3dprintmon import-batchslicer` and **Import from BatchSlicer** in the
  settings window add them; `batchslicer_printers = true` (a tick in the
  settings window) keeps watching them as they change, without copying them.
  Needs BatchSlicer 0.24 or newer (`batchslicer printers --json`).
- `api_key_env`: read a printer's API key from an environment variable
  (shown as `$NAME` in the settings window).

## [0.2.0] - 2026-11-28

The first public release, now on PyPI and as ready-to-run apps: live
updates, first-layer and almost-done notices, failures that stay on screen,
quiet hours, thumbnails, a settings window and starting with the computer.

![A print on a K2 Plus counting down to finished, with its thumbnail and the 'print finished' notification](https://raw.githubusercontent.com/drak42/3dprintmon/main/docs/images/demo.gif)

Try it: `pipx install 3dprintmon`, then `3dprintmon` and add your printer
under **Settings…**, or download the app for Windows, macOS or Linux below.

### Added

- **Live updates** over Moonraker's websocket: the icon and notifications
  change within a second; a regular check every minute stays as a safety net,
  and runs at once if the connection drops.
- **First layer done** and **almost done** notifications (10 minutes before
  the end by default; `almost_done_minutes`, 0 turns it off).
- **Failures are hard to miss:** a window that stays until dismissed, a chime,
  and notifications that stay where the desktop allows.
- **Quiet hours** and **Snooze notifications** in the menu: routine
  notifications wait, failures still show, silently.
- **Thumbnail** of the job in the status window, and its layer count and time
  estimate, from Moonraker's metadata or the G-code file itself (for printers
  such as the K2 whose Moonraker doesn't index them).
- **Camera picture** in the window while printing, from Moonraker's webcam or a
  printer's `camera_url`.
- **Settings window** for printers (with **Test**) and every option, applied
  without a restart.
- **Start with the computer:** `3dprintmon autostart on|off|status` and a menu
  checkbox (XDG autostart on Linux, a LaunchAgent on macOS, the `Run` key on
  Windows).
- **Packaged apps** for Windows, macOS and Linux attached to each release, and
  publishing to PyPI.

### Changed

- The settings file gains `almost_done_minutes`, `quiet_hours`, `sound`,
  `alert_problems`, `live_updates`, `camera` and per-printer `camera_url`;
  existing files keep working.

### Documentation

- The README in the style of the other projects: banner, badges, downloads,
  pictures of the settings and alert windows, a "How it knows" section and
  Support. New `CONTRIBUTING.md`, `SECURITY.md`, `LICENSE` (MIT), issue
  templates, Dependabot and a Sponsor button.

## [0.1.0] - 2026-11-28

The first release: a tray icon that watches your Klipper printers and tells
you when a print finishes or fails.

![A print on a K2 Plus counting down to finished, with the 'print finished' notification](https://raw.githubusercontent.com/drak42/3dprintmon/main/docs/images/demo.gif)

Try it: `pipx install git+https://github.com/drak42/3dprintmon.git@v0.1.0`, then
`3dprintmon add "My printer" 192.168.1.20` and `3dprintmon`.

### Added

- A tray icon that watches one or more Klipper printers through Moonraker,
  showing the most urgent state with a progress ring while printing.
- Notifications when a print finishes, fails, is cancelled or paused, when
  Klipper stops with an error, and when a printer stops answering during a print.
- A status window with each printer's file, progress, time printing and left,
  temperatures and message.
- A tray menu with each printer's status, Check now, each printer's web page and Quit.
- `3dprintmon status`, `add`, `remove`, `list` and `config-path`, and
  `--printer` to watch printers without changing the settings.
- Settings in a TOML file in each system's usual place.

### Documentation

- README pictures: a demo GIF of a print finishing, the status window, the
  tray icons and menu, and the commands in a terminal, made by
  `docs/demo/make_media.py`.

[Unreleased]: https://github.com/drak42/3dprintmon/compare/v0.3.0...HEAD
[0.3.0]: https://github.com/drak42/3dprintmon/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/drak42/3dprintmon/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/drak42/3dprintmon/releases/tag/v0.1.0
