# Security

## Reporting a problem

Please report security problems privately through GitHub:
[Report a vulnerability](https://github.com/drak42/3dprintmon/security/advisories/new)
(the **Security** tab of the repository). Don't open a public issue for them.

Include what you found, how to reproduce it, and which version of 3dprintmon
(`3dprintmon --version`) it affects. You'll get a reply as soon as possible,
and a fix is released as a new version on PyPI and GitHub.

## Supported versions

Only the latest release receives fixes. Upgrade with `pipx upgrade 3dprintmon`,
or download the latest packaged app.

## What 3dprintmon touches

Useful context when judging a problem:

- It only **reads** from printers: Moonraker's status, file information, the
  start and end of the G-code file being printed, and camera pictures, over
  HTTP GET requests and a websocket subscription. It never sends commands.
- A printer's API key (`api_key`) is sent only to that printer's Moonraker
  address, never to camera addresses on other hosts.
- It writes only its own settings file, a short sound file in the temporary
  folder, and, when you turn on starting at login, one autostart entry (an
  XDG desktop entry, a macOS LaunchAgent or a value under the current user's
  Windows `Run` key).
- To share printers with BatchSlicer (only when you import them or turn on
  `batchslicer_printers`), it runs the `batchslicer` program found on the PATH
  with `printers --json --with-keys` and reads its output.
- It listens on no network port.
