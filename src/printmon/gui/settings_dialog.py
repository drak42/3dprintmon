"""The settings window: printers, notifications, quiet hours, sound and start at login.

Everything here is also in the settings file; this window reads it into
controls and builds new :class:`Settings` from them. Saving the file and
applying the settings is the tray's job. **Test** checks a printer's address
in the background, so the window never freezes. **Import from BatchSlicer**
adds the printers set up there; an API key kept in an environment variable
shows as ``$NAME`` in the API key column.
"""

import threading
from datetime import time

from PySide6.QtCore import QObject, QTime, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QTimeEdit,
    QVBoxLayout,
    QWidget,
)

from printmon.batchslicer import BatchSlicerError, find_batchslicer, read_printers
from printmon.config import MIN_POLL_SECONDS, PrinterConfig, Settings
from printmon.events import EventKind
from printmon.moonraker import MoonrakerClient, normalise_url
from printmon.policy import QuietHours, SoundMode

EVENT_LABELS = {
    EventKind.FINISHED: "Print finished",
    EventKind.FAILED: "Print failed",
    EventKind.CANCELLED: "Print cancelled",
    EventKind.PAUSED: "Print paused",
    EventKind.PRINTER_ERROR: "Printer error",
    EventKind.OFFLINE: "Printer stopped answering during a print",
    EventKind.FIRST_LAYER: "First layer done",
    EventKind.ALMOST_DONE: "Almost done",
}

SOUND_LABELS = {
    SoundMode.PROBLEMS: "For problems only",
    SoundMode.ALL: "For every notification",
    SoundMode.OFF: "Never",
}

COLUMNS = ("Name", "Moonraker address", "Web page", "Camera snapshot", "API key")
COLUMN_WIDTHS = (100, 190, 150, 200)
"""Starting widths of every column but the last, which takes the rest."""


class _Tester(QObject):
    """Checks a printer in the background and reports back."""

    done = Signal(str)

    def test(self, name: str, url: str, api_key: str | None) -> None:
        """Start checking the printer at ``url``."""

        def run() -> None:
            status = MoonrakerClient(name or "Printer", url, api_key=api_key, timeout=4).status()
            self.done.emit(status.summary() if status.online else f"No answer: {status.message}")

        threading.Thread(target=run, daemon=True).start()


class SettingsDialog(QDialog):
    """Edit every setting."""

    def __init__(self, settings: Settings, autostart_on: bool, parent: QWidget | None = None) -> None:
        """Create the window showing ``settings``."""
        super().__init__(parent)
        self.setWindowTitle("3dprintmon settings")
        self.setMinimumWidth(820)
        self._tester = _Tester()
        self._row_urls: dict[str, str] = {}
        """Addresses as set up, so a table address is not changed just by saving."""
        self._tester.done.connect(self._show_test_result)

        self._table = QTableWidget(0, len(COLUMNS))
        self._table.setHorizontalHeaderLabels(COLUMNS)
        header = self._table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        header.setStretchLastSection(True)
        for column, width in enumerate(COLUMN_WIDTHS):
            self._table.setColumnWidth(column, width)
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        for printer in settings.printers:
            self._add_row(printer)
        add = QPushButton("Add printer")
        add.clicked.connect(lambda: self._add_row(None))
        remove = QPushButton("Remove")
        remove.clicked.connect(self._remove_row)
        test = QPushButton("Test")
        test.clicked.connect(self._test_row)
        self._import = QPushButton("Import from BatchSlicer")
        self._import.clicked.connect(self._import_batchslicer)
        if find_batchslicer() is None:
            self._import.setEnabled(False)
            self._import.setToolTip("BatchSlicer is not installed.")
        self._test_result = QLabel()
        self._test_result.setWordWrap(True)
        row_buttons = QHBoxLayout()
        for button in (add, remove, test, self._import):
            row_buttons.addWidget(button)
        row_buttons.addWidget(self._test_result, 1)
        printers_box = QGroupBox("Printers")
        printers_layout = QVBoxLayout(printers_box)
        printers_layout.addWidget(self._table)
        printers_layout.addLayout(row_buttons)
        self._shared = QCheckBox(
            "Also watch the printers set up in BatchSlicer (read each time 3dprintmon starts)"
        )
        self._shared.setChecked(settings.batchslicer_printers)
        self._shared.setEnabled(find_batchslicer() is not None or settings.batchslicer_printers)
        printers_layout.addWidget(self._shared)

        self._events = {kind: QCheckBox(label) for kind, label in EVENT_LABELS.items()}
        notify_box = QGroupBox("Notify me when")
        notify_layout = QVBoxLayout(notify_box)
        for kind, box in self._events.items():
            box.setChecked(kind in settings.notify)
            notify_layout.addWidget(box)

        self._almost = QSpinBox()
        self._almost.setRange(0, 240)
        self._almost.setSuffix(" min before the end")
        self._almost.setSpecialValueText("Off")
        self._almost.setValue(round(settings.almost_done_minutes))
        self._poll = QDoubleSpinBox()
        self._poll.setRange(MIN_POLL_SECONDS, 600)
        self._poll.setSuffix(" s")
        self._poll.setValue(settings.poll_seconds)
        self._live = QCheckBox("Follow printers live (Moonraker websocket)")
        self._live.setChecked(settings.live_updates)
        self._quiet = QCheckBox("Quiet hours")
        self._quiet_start = QTimeEdit()
        self._quiet_end = QTimeEdit()
        for edit in (self._quiet_start, self._quiet_end):
            edit.setDisplayFormat("HH:mm")
        quiet = settings.quiet_hours or QuietHours(time(22, 0), time(7, 0))
        self._quiet.setChecked(settings.quiet_hours is not None)
        self._quiet_start.setTime(QTime(quiet.start.hour, quiet.start.minute))
        self._quiet_end.setTime(QTime(quiet.end.hour, quiet.end.minute))
        quiet_row = QHBoxLayout()
        quiet_row.addWidget(self._quiet)
        quiet_row.addWidget(self._quiet_start)
        quiet_row.addWidget(QLabel("to"))
        quiet_row.addWidget(self._quiet_end)
        quiet_row.addStretch(1)
        self._sound = QComboBox()
        for mode, label in SOUND_LABELS.items():
            self._sound.addItem(label, mode)
        self._sound.setCurrentIndex(list(SOUND_LABELS).index(settings.sound))
        self._alert = QCheckBox("Keep failures on screen until I dismiss them")
        self._alert.setChecked(settings.alert_problems)
        self._camera = QCheckBox("Show a camera picture while printing")
        self._camera.setChecked(settings.camera)
        self._autostart = QCheckBox("Start 3dprintmon when I log in")
        self._autostart.setChecked(autostart_on)

        general = QGroupBox("General")
        form = QFormLayout(general)
        form.addRow("Almost-done notice:", self._almost)
        form.addRow("Check printers every:", self._poll)
        form.addRow("", self._live)
        form.addRow("", _wrap(quiet_row))
        form.addRow(QLabel("Problems still show during quiet hours, without sound."))
        form.addRow("Sound:", self._sound)
        form.addRow("", self._alert)
        form.addRow("", self._camera)
        form.addRow("", self._autostart)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        lower = QHBoxLayout()
        lower.addWidget(notify_box)
        lower.addWidget(general, 1)
        layout = QVBoxLayout(self)
        layout.addWidget(printers_box)
        layout.addLayout(lower)
        layout.addWidget(buttons)
        self._result: Settings | None = None

    @property
    def autostart_on(self) -> bool:
        """Return whether starting at login was chosen."""
        return self._autostart.isChecked()

    def settings(self) -> Settings:
        """Return the settings as edited; raises ``ValueError`` for a wrong entry."""
        printers: list[PrinterConfig] = []
        names: set[str] = set()
        for row in range(self._table.rowCount()):
            name, url, web, camera, key = (self._cell(row, column) for column in range(len(COLUMNS)))
            if not name and not url:
                continue
            if not name or not url:
                raise ValueError(f"Printer {row + 1} needs a name and an address.")
            if name.casefold() in names:
                raise ValueError(f"Two printers are called {name!r}; give each its own name.")
            names.add(name.casefold())
            from_variable = key.startswith("$") and len(key) > 1
            printers.append(
                PrinterConfig(
                    name=name,
                    url=self._row_urls.get(url, normalise_url(url)),
                    web_url=web or None,
                    camera_url=camera or None,
                    api_key=None if from_variable or not key else key,
                    api_key_env=key[1:] if from_variable else None,
                )
            )
        start, end = self._quiet_start.time(), self._quiet_end.time()
        quiet = (
            QuietHours(time(start.hour(), start.minute()), time(end.hour(), end.minute()))
            if self._quiet.isChecked()
            else None
        )
        if quiet is not None and quiet.start == quiet.end:
            raise ValueError("Quiet hours need different start and end times.")
        return Settings(
            printers=tuple(printers),
            poll_seconds=self._poll.value(),
            notify=frozenset(kind for kind, box in self._events.items() if box.isChecked()),
            almost_done_minutes=float(self._almost.value()),
            quiet_hours=quiet,
            sound=self._sound.currentData(),
            alert_problems=self._alert.isChecked(),
            live_updates=self._live.isChecked(),
            camera=self._camera.isChecked(),
            batchslicer_printers=self._shared.isChecked(),
        )

    def _accept(self) -> None:
        """Check the entries and close, or say what is wrong."""
        try:
            self._result = self.settings()
        except ValueError as error:
            QMessageBox.warning(self, "3dprintmon settings", str(error))
            return
        self.accept()

    def _add_row(self, printer: PrinterConfig | None) -> None:
        """Add a row for ``printer`` (or an empty one) to the table."""
        row = self._table.rowCount()
        self._table.insertRow(row)
        if printer is not None:
            self._row_urls[printer.url] = printer.url  # kept exactly as it was set up
        key = ""
        if printer is not None:
            key = f"${printer.api_key_env}" if printer.api_key_env else printer.api_key or ""
        values = (
            (printer.name, printer.url, printer.web_url, printer.camera_url, key)
            if printer
            else ("", "", "", "", "")
        )
        for column, value in enumerate(values):
            self._table.setItem(row, column, QTableWidgetItem(value or ""))
        first = self._table.item(row, 0)
        if printer is None and first is not None:
            self._table.setCurrentCell(row, 0)
            self._table.editItem(first)

    def _import_batchslicer(self) -> None:
        """Add BatchSlicer's printers that are not in the table yet."""
        try:
            shared = read_printers()
        except BatchSlicerError as error:
            self._test_result.setText(str(error))
            return
        present = {self._cell(row, 0).casefold() for row in range(self._table.rowCount())}
        added = [p for p in shared.printers if p.name.casefold() not in present]
        for printer in added:
            self._add_row(printer)
        message = f"Imported {len(added)} printer{'s' if len(added) != 1 else ''} from BatchSlicer."
        if shared.skipped:
            message += " Skipped: " + "; ".join(shared.skipped)
        self._test_result.setText(message)

    def _remove_row(self) -> None:
        """Remove the selected printer."""
        row = self._table.currentRow()
        if row >= 0:
            self._table.removeRow(row)

    def _test_row(self) -> None:
        """Check the selected printer's address in the background."""
        row = self._table.currentRow()
        if row < 0:
            self._test_result.setText("Select a printer to test.")
            return
        try:
            url = normalise_url(self._cell(row, 1))
        except ValueError as error:
            self._test_result.setText(str(error))
            return
        self._test_result.setText("Checking…")
        self._tester.test(self._cell(row, 0), url, self._cell(row, 4) or None)

    def _show_test_result(self, text: str) -> None:
        """Show what a test found."""
        self._test_result.setText(text)

    def _cell(self, row: int, column: int) -> str:
        """Return a table cell's text, trimmed."""
        item = self._table.item(row, column)
        return item.text().strip() if item is not None else ""


def _wrap(layout: QHBoxLayout) -> QWidget:
    """Return a widget holding ``layout``, for a form row."""
    widget = QWidget()
    layout.setContentsMargins(0, 0, 0, 0)
    widget.setLayout(layout)
    return widget


