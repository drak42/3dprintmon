"""Tests for the tray and window, run with Qt's offscreen platform."""

from collections.abc import Iterator
from typing import Any

import pytest

from printmon.config import PrinterConfig, Settings
from printmon.events import Event, EventKind
from printmon.monitor import CheckResult, Overall
from printmon.status import JobState, PrinterStatus, Temperature

QtWidgets = pytest.importorskip("PySide6.QtWidgets")

from printmon.gui.icons import draw_pixmap  # noqa: E402
from printmon.gui.tray import TrayApp, web_url  # noqa: E402

PRINTERS = (PrinterConfig("K2", "http://192.168.1.20:7125"), PrinterConfig("Voron", "http://v:7125"))
PRINTING = PrinterStatus(
    printer="K2", online=True, job=JobState.PRINTING, filename="bracket.gcode", progress=0.4,
    print_seconds=600.0, remaining_seconds=900.0, extruder=Temperature(220, 220), bed=Temperature(60, 60),
)


@pytest.fixture(scope="module")
def app() -> Iterator[Any]:
    """Return the (offscreen) Qt application."""
    application = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    yield application


class FakeMonitor:
    """A monitor that is never asked to check during these tests."""

    def check(self) -> CheckResult:
        return CheckResult((), ())


@pytest.mark.parametrize("state", list(Overall))
def test_every_state_has_an_icon(app: Any, state: Overall) -> None:
    """Icons draw for every state, with and without a progress ring."""
    assert not draw_pixmap(state).isNull()
    assert not draw_pixmap(state, 0.4).isNull()


def test_a_result_updates_the_tooltip_menu_and_window_and_notifies(
    app: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Each printer's summary is shown, and each event becomes a notification."""
    tray = TrayApp(app, Settings(printers=PRINTERS), monitor=FakeMonitor())  # type: ignore[arg-type]
    shown: list[tuple[str, str]] = []
    monkeypatch.setattr(tray.tray, "showMessage", lambda title, text, *rest: shown.append((title, text)))
    offline = PrinterStatus(printer="Voron", online=False, message="timed out")
    event = Event(EventKind.FINISHED, "K2: print finished", "bracket in 1h 2m.")

    tray.show_result(CheckResult((PRINTING, offline), (event,)))

    assert tray.tray.toolTip() == (
        "K2: printing bracket, 40 %, 15m left\nVoron: offline (timed out)"
    )
    menu_texts = [action.text() for action in tray.tray.contextMenu().actions()]
    assert "K2: printing bracket, 40 %, 15m left" in menu_texts
    assert "Open Voron web page" in menu_texts
    assert shown == [("K2: print finished", "bracket in 1h 2m.")]


def test_the_web_page_defaults_to_the_printers_address() -> None:
    """Without a web_url, the menu opens the printer's address without Moonraker's port."""
    assert web_url(PRINTERS[0]) == "http://192.168.1.20"
    assert web_url(PrinterConfig("K2", "http://k2:7125", web_url="http://k2:4408")) == "http://k2:4408"
