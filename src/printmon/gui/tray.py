"""Run the tray icon: check the printers regularly, update the icon, notify on events.

A timer starts a check every few seconds in a background thread, so a slow
or switched-off printer never freezes the tray. When a check finishes, the
icon, tooltip, menu and status window are updated and a notification is
shown for each event. Without a system tray (some Linux desktops), the status
window is shown instead. Checking itself is :class:`printmon.monitor.Monitor`'s job.
"""

import logging
import threading
import webbrowser
from collections.abc import Callable
from urllib.parse import urlsplit

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from printmon.config import PrinterConfig, Settings
from printmon.gui.icons import draw_icon
from printmon.gui.window import StatusWindow
from printmon.monitor import CheckResult, Monitor, Overall, overall

NOTIFICATION_MILLISECONDS = 15_000

logger = logging.getLogger("printmon")


class TrayApp(QObject):
    """The tray icon, its menu and the status window."""

    checked = Signal(object)
    """Emitted (from the checking thread) with each :class:`CheckResult`."""

    def __init__(self, app: QApplication, settings: Settings, monitor: Monitor | None = None) -> None:
        """Set up the tray for the printers in ``settings``; call :meth:`start` to begin."""
        super().__init__()
        self._app = app
        self._settings = settings
        self._monitor = monitor or Monitor(settings)
        self._busy = False
        self.window = StatusWindow([printer.name for printer in settings.printers])
        self.tray = QSystemTrayIcon(draw_icon(Overall.OFFLINE))
        self.tray.setToolTip("3dprintmon: checking…")
        self._menu = QMenu()
        self._status_actions: dict[str, QAction] = {}
        self._build_menu()
        self.tray.setContextMenu(self._menu)
        self.tray.activated.connect(self._on_activated)
        self.checked.connect(self.show_result)
        self._timer = QTimer(self)
        self._timer.setInterval(round(settings.poll_seconds * 1000))
        self._timer.timeout.connect(self.check_now)

    def start(self) -> None:
        """Show the tray icon (or the window, without a tray) and start checking."""
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray.show()
        else:
            logger.warning("No system tray found; showing the status window instead.")
            self.window.show()
        if not self._settings.printers:
            self.window.show()
        self.check_now()
        self._timer.start()

    def check_now(self) -> None:
        """Start a check in the background, unless one is still running."""
        if self._busy:
            return
        self._busy = True
        threading.Thread(target=self._check, name="printmon-check", daemon=True).start()

    def _check(self) -> None:
        """Check every printer (in the background thread) and hand the result to the tray."""
        try:
            self.checked.emit(self._monitor.check())
        except Exception:  # a bug must not stop the checks for good
            logger.exception("Checking the printers failed.")
            self._busy = False

    def show_result(self, result: CheckResult) -> None:
        """Update the icon, tooltip, menu and window, and notify about events."""
        self._busy = False
        state, progress = overall(result.statuses)
        self.tray.setIcon(draw_icon(state, progress))
        lines = [status.summary() for status in result.statuses] or ["No printers set up"]
        self.tray.setToolTip("\n".join(lines))
        for status in result.statuses:
            action = self._status_actions.get(status.printer)
            if action is not None:
                action.setText(status.summary())
        self.window.show_statuses(result.statuses)
        for event in result.events:
            icon = (
                QSystemTrayIcon.MessageIcon.Warning
                if event.kind.is_problem
                else QSystemTrayIcon.MessageIcon.Information
            )
            logger.info("%s: %s", event.title, event.message)
            self.tray.showMessage(event.title, event.message, icon, NOTIFICATION_MILLISECONDS)

    def _build_menu(self) -> None:
        """Fill the tray menu: a status line per printer, then actions."""
        for printer in self._settings.printers:
            action = self._menu.addAction(f"{printer.name}: checking…")
            action.setEnabled(False)
            self._status_actions[printer.name] = action
        if not self._settings.printers:
            self._menu.addAction("No printers set up").setEnabled(False)
        self._menu.addSeparator()
        self._menu.addAction("Show status window", self._show_window)
        self._menu.addAction("Check now", self.check_now)
        for printer in self._settings.printers:
            self._menu.addAction(f"Open {printer.name} web page", _opener(web_url(printer)))
        self._menu.addSeparator()
        self._menu.addAction("Quit", self._app.quit)

    def _show_window(self) -> None:
        """Show the status window and bring it to the front."""
        self.window.show()
        self.window.raise_()
        self.window.activateWindow()

    def _on_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        """Show or hide the window when the icon is clicked."""
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            if self.window.isVisible():
                self.window.hide()
            else:
                self._show_window()


def _opener(url: str) -> Callable[[], None]:
    """Return a menu action that opens ``url`` in the web browser."""

    def open_page() -> None:
        webbrowser.open(url)

    return open_page


def web_url(printer: PrinterConfig) -> str:
    """Return the printer's web page: its ``web_url``, or its address without Moonraker's port."""
    if printer.web_url:
        return printer.web_url
    parts = urlsplit(printer.url)
    return f"{parts.scheme}://{parts.hostname}"


def run_tray(settings: Settings) -> int:
    """Run the tray app until Quit; return the exit status."""
    app = QApplication.instance() or QApplication([])
    assert isinstance(app, QApplication)
    app.setApplicationName("3dprintmon")
    app.setQuitOnLastWindowClosed(False)
    tray = TrayApp(app, settings)
    tray.start()
    return app.exec()
