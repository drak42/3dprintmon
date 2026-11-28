"""Run the tray icon: follow the printers, update the icon, notify on events.

Each printer is followed live over Moonraker's websocket when it can be, and
checked regularly in a background thread as well (every ``poll_seconds``, or
once a minute as a heartbeat while live updates work), so a slow or
switched-off printer never freezes the tray. Every new status goes through
:class:`printmon.monitor.Monitor` on the tray's own thread, which says what to
notify; :func:`printmon.policy.deliver` decides how loudly (quiet hours,
snooze, sound, the alert window). The menu snoozes notifications, opens the
settings and each printer's web page, and turns starting at login on and off.
With ``batchslicer_printers`` on, BatchSlicer's printers are watched too; they
are read when the tray starts or the settings change, and never saved into
3dprintmon's own list. Without a system tray (some Linux desktops), the status
window is shown instead.
"""

import logging
import threading
import webbrowser
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QApplication, QMenu, QMessageBox, QSystemTrayIcon

from printmon.autostart import Autostart, AutostartError
from printmon.batchslicer import BatchSlicerError, with_shared_printers
from printmon.config import ConfigError, PrinterConfig, Settings, config_path, save_settings
from printmon.events import Event
from printmon.gui.alert import AlertWindow, Chime
from printmon.gui.icons import draw_icon
from printmon.gui.live import LiveConnection
from printmon.gui.window import StatusWindow
from printmon.monitor import CheckResult, Monitor, Overall, overall
from printmon.moonraker import MoonrakerClient
from printmon.policy import deliver
from printmon.status import PrinterStatus

NOTIFICATION_MILLISECONDS = 15_000
PROBLEM_NOTIFICATION_MILLISECONDS = 0
"""0 asks the desktop to keep problem notifications until they are clicked, where it can."""

HEARTBEAT_SECONDS = 60.0
"""How often printers are checked while live updates work."""

CAMERA_SECONDS = 10
SNOOZE_CHOICES = (("30 minutes", 30), ("1 hour", 60), ("2 hours", 120), ("4 hours", 240))

logger = logging.getLogger("printmon")


class TrayApp(QObject):
    """The tray icon, its menu, the status window and the alerts."""

    statuses_ready = Signal(object)
    """Emitted (from a background thread) with ``(monitor, statuses, from_full_check)``."""

    camera_ready = Signal(str, object)
    """Emitted (from a camera thread) with a printer's name and picture (or None)."""

    def __init__(
        self,
        app: QApplication,
        settings: Settings,
        monitor: Monitor | None = None,
        *,
        settings_path: Path | None = None,
        autostart: Autostart | None = None,
        clock: Callable[[], datetime] = datetime.now,
    ) -> None:
        """Set up the tray for ``settings``; call :meth:`start` to begin."""
        super().__init__()
        self._app = app
        self._settings_path = settings_path or config_path()
        self._autostart = autostart or Autostart()
        self._clock = clock
        self._busy = False
        self._cameras_busy: set[str] = set()
        self.snoozed_until: datetime | None = None
        self._latest: dict[str, PrinterStatus] = {}
        self._live: dict[str, LiveConnection] = {}
        self.alerts = AlertWindow()
        self._chime: Chime | None = None
        self.tray = QSystemTrayIcon(draw_icon(Overall.OFFLINE))
        self.tray.activated.connect(self._on_activated)
        self.statuses_ready.connect(self._on_statuses)
        self.camera_ready.connect(self._on_camera)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self.check_now)
        self._camera_timer = QTimer(self)
        self._camera_timer.setInterval(CAMERA_SECONDS * 1000)
        self._camera_timer.timeout.connect(self._refresh_cameras)
        self._apply(settings, monitor)

    # ----- starting and settings -----

    def start(self) -> None:
        """Show the tray icon (or the window, without a tray) and start following printers."""
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray.show()
        else:
            logger.warning("No system tray found; showing the status window instead.")
            self.window.show()
        if not self.settings.printers:
            self.window.show()
        self._start_following()

    def apply_settings(self, settings: Settings) -> None:
        """Use new settings straight away: printers, timings, notifications and all."""
        self._stop_following()
        visible = self.window.isVisible()
        self.window.deleteLater()
        self._apply(settings, None)
        if visible or not settings.printers:
            self.window.show()
        self._start_following()

    def _apply(self, settings: Settings, monitor: Monitor | None) -> None:
        """Build the monitor, window and menu for ``settings`` (plus BatchSlicer's printers)."""
        self.own_settings = settings
        self.shared_problem: str | None = None
        try:
            settings = with_shared_printers(settings)
        except BatchSlicerError as error:
            logger.warning("Not watching BatchSlicer's printers: %s", error)
            self.shared_problem = str(error)
        self.settings = settings
        self._monitor = monitor or Monitor(settings)
        self._latest = {}
        self._busy = False
        self.window = StatusWindow([printer.name for printer in settings.printers])
        self._build_menu()
        self.tray.setToolTip("3dprintmon: checking…")

    def _start_following(self) -> None:
        """Open live connections (if wanted), check now and start the timers."""
        if self.settings.live_updates:
            for client in self._monitor.clients:
                connection = LiveConnection(client.name, client.websocket_url, client.api_key)
                connection.updated.connect(self._on_live_update)
                connection.lost.connect(self._on_live_lost)
                self._live[client.name] = connection
                connection.start()
        interval = self.settings.poll_seconds
        if self.settings.live_updates:
            interval = max(interval, HEARTBEAT_SECONDS)
        self._timer.setInterval(round(interval * 1000))
        self._timer.start()
        if self.settings.camera:
            self._camera_timer.start()
        self.check_now()

    def _stop_following(self) -> None:
        """Close the live connections and stop the timers."""
        self._timer.stop()
        self._camera_timer.stop()
        for connection in self._live.values():
            connection.stop()
            connection.deleteLater()
        self._live = {}

    # ----- getting statuses -----

    def check_now(self) -> None:
        """Start a check of every printer in the background, unless one is running."""
        if self._busy:
            return
        self._busy = True
        monitor = self._monitor

        def run() -> None:
            try:
                statuses = monitor.statuses()
            except Exception:  # a bug must not stop the checks for good
                logger.exception("Checking the printers failed.")
                statuses = ()
            self.statuses_ready.emit((monitor, statuses, True))

        threading.Thread(target=run, name="printmon-check", daemon=True).start()

    def _on_live_update(self, name: str, objects: dict[str, object]) -> None:
        """Turn live printer objects into a status (in the background: it may fetch file info)."""
        monitor = self._monitor
        client = monitor.client(name)
        if client is None:
            return

        def run() -> None:
            try:
                self.statuses_ready.emit((monitor, (client.status_from(dict(objects)),), False))
            except Exception:
                logger.exception("Reading %s's live status failed.", name)

        threading.Thread(target=run, name="printmon-live", daemon=True).start()

    def _on_live_lost(self, name: str) -> None:
        """Check at once when a live connection drops, to notice a printer switched off."""
        self.check_now()

    def _on_statuses(self, payload: tuple[Monitor, tuple[PrinterStatus, ...], bool]) -> None:
        """Take in new statuses (from a check or live) for the current monitor."""
        monitor, statuses, from_full_check = payload
        if monitor is not self._monitor:  # from before the settings changed
            return
        if from_full_check:
            self._busy = False
        events: list[Event] = []
        for status in statuses:
            events += self._monitor.feed(status)
            self._latest[status.printer] = status
        self.show_result(CheckResult(self._ordered(), tuple(events)))

    def _ordered(self) -> tuple[PrinterStatus, ...]:
        """Return the latest status of each printer, in the settings' order."""
        names = [printer.name for printer in self.settings.printers]
        return tuple(self._latest[name] for name in names if name in self._latest)

    # ----- showing -----

    def show_result(self, result: CheckResult) -> None:
        """Update the icon, tooltip, menu and window, and deliver the events."""
        state, progress = overall(result.statuses)
        self.tray.setIcon(draw_icon(state, progress))
        lines = [status.summary() for status in result.statuses] or ["No printers set up"]
        if self.shared_problem:
            lines.append(f"BatchSlicer's printers: {self.shared_problem}")
        if self.snoozed_until is not None and self._clock() < self.snoozed_until:
            lines.append(f"Notifications snoozed until {self.snoozed_until:%H:%M}")
        self.tray.setToolTip("\n".join(lines))
        for status in result.statuses:
            action = self._status_actions.get(status.printer)
            if action is not None:
                action.setText(status.summary())
        self.window.show_statuses(result.statuses)
        for event in result.events:
            self.notify(event)

    def notify(self, event: Event) -> None:
        """Deliver one event: notification, sound and alert window, as the settings say."""
        now = self._clock()
        how = deliver(
            event,
            now,
            quiet_hours=self.settings.quiet_hours,
            snoozed_until=self.snoozed_until,
            sound=self.settings.sound,
            alert_problems=self.settings.alert_problems,
        )
        logger.info("%s: %s (%s)", event.title, event.message, how)
        if not how.show:
            return
        problem = event.kind.is_problem
        self.tray.showMessage(
            event.title,
            event.message,
            QSystemTrayIcon.MessageIcon.Critical
            if problem
            else QSystemTrayIcon.MessageIcon.Information,
            PROBLEM_NOTIFICATION_MILLISECONDS if problem else NOTIFICATION_MILLISECONDS,
        )
        if how.sound:
            if self._chime is None:
                self._chime = Chime()
            self._chime.play()
        if how.alert:
            self.alerts.add(event, now)

    def _refresh_cameras(self) -> None:
        """Fetch camera pictures for printing printers while the window is open."""
        if not self.settings.camera or not self.window.isVisible():
            return
        for printer in self.settings.printers:
            status = self._latest.get(printer.name)
            client = self._monitor.client(printer.name)
            if status is None or not status.is_active or client is None:
                continue
            if printer.name in self._cameras_busy:
                continue
            self._cameras_busy.add(printer.name)

            def run(
                name: str = printer.name,
                url: str | None = printer.camera_url,
                camera: MoonrakerClient = client,
            ) -> None:
                self.camera_ready.emit(name, camera.snapshot(url))

            threading.Thread(target=run, name="printmon-camera", daemon=True).start()

    def _on_camera(self, name: str, picture: bytes | None) -> None:
        """Show a camera picture."""
        self._cameras_busy.discard(name)
        self.window.show_camera(name, picture)

    # ----- menu -----

    def _build_menu(self) -> None:
        """Fill the tray menu: a status line per printer, then actions.

        The new menu is attached before the old one is let go: macOS and
        Windows keep a reference to the tray's menu, so freeing it first crashes.
        """
        old = getattr(self, "_menu", None)
        self._menu = QMenu()
        self._status_actions: dict[str, QAction] = {}
        for printer in self.settings.printers:
            action = self._menu.addAction(f"{printer.name}: checking…")
            action.setEnabled(False)
            self._status_actions[printer.name] = action
        if not self.settings.printers:
            self._menu.addAction("No printers set up").setEnabled(False)
        self._menu.addSeparator()
        self._menu.addAction("Show status window", self._show_window)
        self._menu.addAction("Check now", self.check_now)
        for printer in self.settings.printers:
            self._menu.addAction(f"Open {printer.name} web page", _opener(web_url(printer)))
        self._menu.addSeparator()
        snooze = self._menu.addMenu("Snooze notifications")
        for label, minutes in SNOOZE_CHOICES:
            snooze.addAction(f"For {label}", _snoozer(self, minutes))
        snooze.addSeparator()
        snooze.addAction("Resume notifications", self.resume)
        self._menu.addAction("Settings…", self.open_settings)
        self._autostart_action = self._menu.addAction("Start when I log in")
        self._autostart_action.setCheckable(True)
        self._autostart_action.setChecked(self._autostart_enabled())
        self._autostart_action.toggled.connect(self._set_autostart)
        self._menu.addSeparator()
        self._menu.addAction("Quit", self._app.quit)
        self.tray.setContextMenu(self._menu)
        if old is not None:
            old.deleteLater()

    def shutdown(self) -> None:
        """Stop following printers, hide everything and detach the menu from the tray.

        Detaching matters on macOS and Windows, which keep a reference to the
        tray's menu: without it, Python may free the menu first and Qt crashes.
        """
        self._stop_following()
        self.tray.hide()
        self.tray.setContextMenu(None)  # type: ignore[arg-type]
        self.window.hide()
        self.alerts.hide()

    def snooze(self, minutes: int) -> None:
        """Hold back notifications (except problems) for ``minutes``."""
        self.snoozed_until = self._clock() + timedelta(minutes=minutes)
        self.show_result(CheckResult(self._ordered(), ()))

    def resume(self) -> None:
        """End a snooze."""
        self.snoozed_until = None
        self.show_result(CheckResult(self._ordered(), ()))

    def open_settings(self) -> None:
        """Show the settings window; save and apply what is chosen."""
        from printmon.gui.settings_dialog import SettingsDialog

        dialog = SettingsDialog(self.own_settings, self._autostart_enabled())
        if not dialog.exec():
            return
        settings = dialog.settings()
        try:
            save_settings(settings, self._settings_path)
        except (OSError, ConfigError) as error:
            QMessageBox.warning(None, "3dprintmon", f"Could not save the settings: {error}")
            return
        self._set_autostart(dialog.autostart_on)
        self.apply_settings(settings)

    def _autostart_enabled(self) -> bool:
        """Return whether starting at login is on (False if it cannot be read)."""
        try:
            return self._autostart.is_enabled()
        except OSError:
            return False

    def _set_autostart(self, on: bool) -> None:
        """Turn starting at login on or off, saying so if it fails."""
        try:
            if on:
                self._autostart.enable()
            else:
                self._autostart.disable()
        except AutostartError as error:
            QMessageBox.warning(None, "3dprintmon", str(error))
        action = getattr(self, "_autostart_action", None)
        if action is not None:
            action.blockSignals(True)
            action.setChecked(self._autostart_enabled())
            action.blockSignals(False)

    def _show_window(self) -> None:
        """Show the status window and bring it to the front."""
        self.window.show()
        self.window.raise_()
        self.window.activateWindow()
        self._refresh_cameras()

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


def _snoozer(tray: TrayApp, minutes: int) -> Callable[[], None]:
    """Return a menu action that snoozes notifications for ``minutes``."""

    def snooze() -> None:
        tray.snooze(minutes)

    return snooze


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
    status = app.exec()
    tray.shutdown()
    return status
