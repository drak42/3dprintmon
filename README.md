# 3dprintmon

A small tray icon that watches your 3D printers' current jobs and tells you
when a print **finishes**, **fails**, is **cancelled** or **paused**, or when a
printer stops answering. For Klipper printers with Moonraker (such as the
Creality K2 Plus), on Linux, macOS and Windows.

![A print on a K2 Plus counting down to finished: the tray icon's ring fills, the tooltip and window update, and a 'print finished' notification appears](docs/images/demo.gif)

*The notification is drawn as an example; your desktop shows it in its own style.*

![The status window with a K2 Plus printing at 62 % and an Ender-3 V3 SE finished](docs/images/status-window.png)

The icon shows the state at a glance, with a progress ring while printing:

![Tray icons for printing, paused, finished, problem, idle and offline](docs/images/tray-icons.png)

## Features

- **Several printers at once.** All are checked every few seconds, at the same
  time; the icon shows the most urgent one, and the menu and window list them all.
- **Notifications** for finished, failed, cancelled and paused prints, Klipper
  errors (shutdowns), and a printer that stops answering during a print — each
  can be turned off.
- **Hover for details:** the tooltip says what each printer is doing
  (`K2 Plus: printing bracket, 62 %, 1h 1m left`).
- **Status window:** file, progress, time printing and left (from the slicer's
  estimate when the file has one), nozzle and bed temperatures, and the
  printer's message.
- **Menu:** each printer's status, Check now, open each printer's web page
  (Fluidd, Mainsail or the printer's own), Quit.
- **Never changes anything on the printer:** it only reads its status.
- **`3dprintmon status`** prints the same summary in a terminal, without the tray.

## Install

Python 3.12 or newer.

```bash
pipx install git+https://github.com/drak42/3dprintmon.git
```

or, from a copy of this repository:

```bash
python3 -m venv .venv
.venv/bin/pip install -e .
```

## Use

Add your printers (name and Moonraker address; port 7125 is assumed):

```bash
3dprintmon add "K2 Plus" 192.168.1.20
3dprintmon add "Voron" http://voron.local:7125 --web-url http://voron.local
3dprintmon list
```

![3dprintmon add, list and status in a terminal](docs/images/terminal.png)

Start the tray:

```bash
3dprintmon
```

![The tray menu: each printer's status, Show status window, Check now, open each printer's web page, Quit](docs/images/tray-menu.png)

Click the icon to show or hide the status window; right-click (or click, on
macOS) for the menu. Closing the window leaves the icon running; **Quit** in the
menu stops it.

Other commands:

| Command | What it does |
|---|---|
| `3dprintmon status` | Check every printer once and print a line each (exit status 1 if one is offline) |
| `3dprintmon --printer 192.168.1.20` | Watch that printer only, without changing the settings (repeat for several) |
| `3dprintmon remove NAME` | Stop watching a printer |
| `3dprintmon config-path` | Print where the settings file is |
| `3dprintmon --debug` | Log every check to the terminal |

## Settings

`3dprintmon add` writes the settings file; you can also edit it. It is at
`~/.config/3dprintmon/config.toml` on Linux, `~/Library/Application
Support/3dprintmon/config.toml` on macOS and `%APPDATA%\3dprintmon\config.toml`
on Windows (`3dprintmon config-path` prints it).

```toml
poll_seconds = 5
notify = ["finished", "failed", "cancelled", "paused", "printer_error", "offline"]

[[printers]]
name = "K2 Plus"
url = "http://192.168.1.20:7125"

[[printers]]
name = "Voron"
url = "http://voron.local:7125"
web_url = "http://voron.local"
api_key = "only if Moonraker asks for one"
```

Remove an event from `notify` to stop its notifications. Restart 3dprintmon
after changing the file.

## Platform notes

- **Linux:** needs a desktop with a system tray. On GNOME, install the
  *AppIndicator and KStatusNotifierItem Support* extension; KDE, Cinnamon, XFCE
  and others have one built in. Without a tray, the status window opens
  instead. Notifications use the desktop's notification service.
- **macOS:** the icon sits in the menu bar. The first notification may ask
  for permission; allow it in System Settings → Notifications.
- **Windows:** the icon sits in the notification area (it may be under the ^
  arrow at first; drag it out to keep it visible). Notifications appear as
  Windows notifications.

## Troubleshooting

| Problem | What to do |
|---|---|
| "offline (Cannot reach …)" | Check the printer is on and the address and port are right: `3dprintmon status`. Moonraker's port is usually 7125 |
| "Moonraker answered 401" | Moonraker wants an API key: `3dprintmon add NAME URL --api-key KEY` |
| No icon on Linux | Install a tray extension (see Platform notes); the window opens meanwhile |
| No notifications | Check the system's notification settings allow them; on Linux a notification service must be running |
| Time left looks wrong | It uses the slicer's estimate when the G-code has one, otherwise progress so far |

## Development

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/ruff check src tests
.venv/bin/mypy
.venv/bin/pytest
```

Tests use a stand-in Moonraker on a local port and a temporary settings file;
they never contact a real printer or touch your home folder. The GUI tests run
with Qt's offscreen platform.

The README's pictures are made by `docs/demo/make_media.py` (`pip install -e ".[demo]"`,
then `QT_QPA_PLATFORM=offscreen python docs/demo/make_media.py --printer URL`).

See [CHANGELOG.md](CHANGELOG.md) and the [Roadmap](docs/Roadmap.md).
