"""Start 3dprintmon from a packaged app (PyInstaller's entry point).

A packaged app has no command line to speak of, so it starts the tray; the
same program still accepts every ``3dprintmon`` command when run from a terminal.
"""

import os
import sys

# A windowed app has no console: printing would fail, so send it nowhere.
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w")  # noqa: SIM115
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w")  # noqa: SIM115

from printmon.cli import main  # noqa: E402

sys.exit(main())
