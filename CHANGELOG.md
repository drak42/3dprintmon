# Changelog

All notable changes to 3dprintmon are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning](https://semver.org/).

## [Unreleased]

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

[Unreleased]: https://github.com/drak42/3dprintmon/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/drak42/3dprintmon/releases/tag/v0.1.0
