"""Tests for the tray, windows and alerts, run with Qt's offscreen platform."""

import io
import wave
from collections.abc import Iterator
from dataclasses import replace
from datetime import datetime, time
from pathlib import Path
from typing import Any

import pytest

from conftest import PNG
from printmon.config import PrinterConfig, Settings, load_settings
from printmon.events import Event, EventKind
from printmon.monitor import CheckResult, Overall
from printmon.policy import QuietHours, SoundMode
from printmon.status import JobState, PrinterStatus, Temperature

QtWidgets = pytest.importorskip("PySide6.QtWidgets")

from printmon.gui.alert import AlertWindow, chime_wav  # noqa: E402
from printmon.gui.icons import draw_pixmap  # noqa: E402
from printmon.gui.settings_dialog import SettingsDialog  # noqa: E402
from printmon.gui.tray import TrayApp, web_url  # noqa: E402
from printmon.gui.window import StatusWindow  # noqa: E402

PRINTERS = (PrinterConfig("K2", "http://192.168.1.20:7125"), PrinterConfig("Voron", "http://v:7125"))
PRINTING = PrinterStatus(
    printer="K2", online=True, job=JobState.PRINTING, filename="bracket.gcode", progress=0.4,
    print_seconds=600.0, remaining_seconds=900.0, extruder=Temperature(220, 220), bed=Temperature(60, 60),
)
FINISHED = Event(EventKind.FINISHED, "K2: print finished", "bracket in 1h 2m.")
FAILED = Event(EventKind.FAILED, "K2: print failed", "bracket: Filament runout")
NOON = datetime(2026, 11, 28, 12, 0)
MIDNIGHT = datetime(2026, 11, 28, 23, 30)


@pytest.fixture
def app(qt_app: Any) -> Any:
    """Return the (offscreen) Qt application, shared by the whole test session."""
    return qt_app


class FakeMonitor:
    """A monitor that is never asked to check during these tests."""

    clients: list[object] = []

    def statuses(self) -> tuple[PrinterStatus, ...]:
        return ()

    def client(self, name: str) -> None:
        return None


class FakeAutostart:
    """A stand-in for starting at login."""

    def __init__(self) -> None:
        self.on = False

    def is_enabled(self) -> bool:
        return self.on

    def enable(self) -> None:
        self.on = True

    def disable(self) -> None:
        self.on = False


TRAYS: list[TrayApp] = []
"""Trays made by the tests, shut down at the end so Qt releases them in a safe order."""


@pytest.fixture(autouse=True)
def shut_down_trays() -> Iterator[None]:
    """Shut down every tray a test made."""
    yield
    while TRAYS:
        TRAYS.pop().shutdown()


def _tray(app: Any, tmp_path: Path, settings: Settings | None = None, now: datetime = NOON) -> TrayApp:
    tray = TrayApp(
        app,
        settings or Settings(printers=PRINTERS, live_updates=False),
        monitor=FakeMonitor(),  # type: ignore[arg-type]
        settings_path=tmp_path / "config.toml",
        autostart=FakeAutostart(),  # type: ignore[arg-type]
        clock=lambda: now,
    )
    TRAYS.append(tray)
    return tray


def _capture(tray: TrayApp, monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, str]]:
    shown: list[tuple[str, str]] = []
    monkeypatch.setattr(tray.tray, "showMessage", lambda title, text, *rest: shown.append((title, text)))
    return shown


@pytest.mark.parametrize("state", list(Overall))
def test_every_state_has_an_icon(app: Any, state: Overall) -> None:
    """Icons draw for every state, with and without a progress ring."""
    assert not draw_pixmap(state).isNull()
    assert not draw_pixmap(state, 0.4).isNull()


def test_a_result_updates_the_tooltip_menu_and_window_and_notifies(
    app: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Each printer's summary is shown, and each event becomes a notification."""
    tray = _tray(app, tmp_path)
    shown = _capture(tray, monkeypatch)
    offline = PrinterStatus(printer="Voron", online=False, message="timed out")

    tray.show_result(CheckResult((PRINTING, offline), (FINISHED,)))

    assert tray.tray.toolTip() == "K2: printing bracket, 40 %, 15m left\nVoron: offline (timed out)"
    menu_texts = [action.text() for action in tray.tray.contextMenu().actions()]
    assert "K2: printing bracket, 40 %, 15m left" in menu_texts
    assert "Open Voron web page" in menu_texts
    assert "Settings…" in menu_texts and "Start when I log in" in menu_texts
    assert shown == [("K2: print finished", "bracket in 1h 2m.")]


def test_a_failure_raises_the_alert_window_until_dismissed(
    app: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Problems stay on screen in the alert window; Dismiss clears them."""
    tray = _tray(app, tmp_path, Settings(printers=PRINTERS, live_updates=False, sound=SoundMode.OFF))
    _capture(tray, monkeypatch)

    tray.notify(FAILED)

    assert tray.alerts.isVisible()
    assert [event for _, event in tray.alerts.problems] == [FAILED]
    tray.alerts.dismiss()
    assert not tray.alerts.isVisible() and tray.alerts.problems == []


def test_quiet_hours_hold_back_a_finished_print_but_not_a_failure(
    app: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """At night only the failure is shown."""
    settings = Settings(
        printers=PRINTERS, live_updates=False, sound=SoundMode.OFF,
        quiet_hours=QuietHours(time(22, 0), time(7, 0)),
    )
    tray = _tray(app, tmp_path, settings, now=MIDNIGHT)
    shown = _capture(tray, monkeypatch)

    tray.notify(FINISHED)
    tray.notify(FAILED)

    assert shown == [("K2: print failed", "bracket: Filament runout")]
    tray.alerts.dismiss()


def test_snooze_is_shown_and_can_be_ended(app: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Snoozing holds back notifications and says until when in the tooltip."""
    tray = _tray(app, tmp_path)
    shown = _capture(tray, monkeypatch)

    tray.snooze(60)
    tray.notify(FINISHED)
    assert shown == []
    assert "Notifications snoozed until 13:00" in tray.tray.toolTip()

    tray.resume()
    tray.notify(FINISHED)
    assert shown == [("K2: print finished", "bracket in 1h 2m.")]


def test_new_settings_rebuild_the_menu_and_window(app: Any, tmp_path: Path) -> None:
    """Applying settings with another printer list updates the menu."""
    tray = _tray(app, tmp_path)

    tray.apply_settings(Settings(printers=(PrinterConfig("Ender", "http://e:7125"),), live_updates=False))

    menu_texts = [action.text() for action in tray.tray.contextMenu().actions()]
    assert "Ender: checking…" in menu_texts
    assert not any(text.startswith("K2") for text in menu_texts)


def test_start_at_login_can_be_toggled_from_the_menu(app: Any, tmp_path: Path) -> None:
    """The menu's checkbox turns starting at login on and off."""
    tray = _tray(app, tmp_path)
    action = next(a for a in tray.tray.contextMenu().actions() if a.text() == "Start when I log in")

    action.setChecked(True)
    assert action.isChecked() and tray._autostart.is_enabled()
    action.setChecked(False)
    assert not tray._autostart.is_enabled()


def test_the_settings_window_builds_settings_from_its_controls(app: Any, tmp_path: Path) -> None:
    """The window shows the settings and gives back the same settings unchanged."""
    settings = Settings(
        printers=(PrinterConfig("K2", "http://k2:7125", web_url="http://k2", camera_url="http://k2/s.jpg"),),
        almost_done_minutes=15,
        quiet_hours=QuietHours(time(22, 0), time(7, 0)),
        sound=SoundMode.ALL,
        live_updates=False,
    )
    dialog = SettingsDialog(settings, autostart_on=True)

    assert dialog.settings() == settings
    assert dialog.autostart_on


def test_the_settings_window_refuses_two_printers_with_one_name(app: Any) -> None:
    """Duplicate names are refused with a clear reason."""
    printers = (PrinterConfig("K2", "http://a:7125"), PrinterConfig("k2", "http://b:7125"))
    dialog = SettingsDialog(Settings(printers=printers), autostart_on=False)

    with pytest.raises(ValueError, match="Two printers are called 'k2'"):
        dialog.settings()


def test_the_window_shows_the_thumbnail_and_camera(app: Any) -> None:
    """A job with a thumbnail shows it; a camera picture shows under the job."""
    window = StatusWindow(["K2"])
    window.show_statuses([replace(PRINTING, thumbnail=PNG)])
    window.show_camera("K2", PNG)
    card = window._cards["K2"]

    assert card._thumbnail.isVisibleTo(window) and card._camera.isVisibleTo(window)
    window.show_statuses([replace(PRINTING, job=JobState.STANDBY, thumbnail=None)])
    assert not card._thumbnail.isVisibleTo(window) and not card._camera.isVisibleTo(window)


def test_the_alert_window_lists_each_problem_with_its_time(app: Any) -> None:
    """Problems accumulate until dismissed."""
    alerts = AlertWindow()
    alerts.add(FAILED, NOON)
    alerts.add(replace(FAILED, title="Voron: connection lost"), NOON)

    assert len(alerts.problems) == 2
    alerts.dismiss()


def test_the_chime_is_a_valid_sound() -> None:
    """The alert sound is a short mono WAV."""
    with wave.open(io.BytesIO(chime_wav())) as sound:
        assert sound.getnchannels() == 1
        assert 0.3 < sound.getnframes() / sound.getframerate() < 1.0


def test_saving_from_the_settings_window_writes_the_file(
    app: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Saving the settings window writes the settings file and applies it."""
    tray = _tray(app, tmp_path)
    chosen = Settings(printers=(PrinterConfig("Ender", "http://e:7125"),), live_updates=False)

    class Accepting:
        def __init__(self, *args: object) -> None:
            self.autostart_on = True

        def exec(self) -> bool:
            return True

        def settings(self) -> Settings:
            return chosen

    monkeypatch.setattr("printmon.gui.settings_dialog.SettingsDialog", Accepting)
    tray.open_settings()

    assert load_settings(tmp_path / "config.toml") == chosen
    assert tray.settings == chosen and tray._autostart.is_enabled()


def test_the_web_page_defaults_to_the_printers_address() -> None:
    """Without a web_url, the menu opens the printer's address without Moonraker's port."""
    assert web_url(PRINTERS[0]) == "http://192.168.1.20"
    assert web_url(PrinterConfig("K2", "http://k2:7125", web_url="http://k2:4408")) == "http://k2:4408"


def test_a_key_from_a_variable_shows_as_dollar_name_and_survives_saving(app: Any) -> None:
    """$NAME in the API key column means api_key_env; addresses are kept as set up."""
    printer = PrinterConfig("lab", "http://lab", api_key_env="LAB_KEY")
    dialog = SettingsDialog(Settings(printers=(printer,), batchslicer_printers=True), autostart_on=False)

    assert dialog._cell(0, 4) == "$LAB_KEY"
    assert dialog.settings().printers == (printer,)  # no :7125 added to an imported address
    assert dialog.settings().batchslicer_printers


def test_the_tray_watches_batchslicers_printers_without_saving_them(
    app: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Shared printers are watched and shown in the menu, but the settings window edits only 3dprintmon's own."""
    own = Settings(printers=(PrinterConfig("Mine", "http://mine:7125"),), live_updates=False, batchslicer_printers=True)
    shared = (*own.printers, PrinterConfig("k2plus", "http://k2:7125"))
    monkeypatch.setattr(
        "printmon.gui.tray.with_shared_printers", lambda settings: settings.with_printers(shared)
    )

    tray = TrayApp(app, own, settings_path=tmp_path / "c.toml", autostart=FakeAutostart())  # type: ignore[arg-type]
    TRAYS.append(tray)

    assert [p.name for p in tray.settings.printers] == ["Mine", "k2plus"]
    assert tray.own_settings == own
    assert "k2plus: checking…" in [a.text() for a in tray.tray.contextMenu().actions()]


def test_the_tray_carries_on_when_batchslicer_cannot_be_read(
    app: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Without BatchSlicer the tray watches its own printers and says why in the tooltip."""
    from printmon.batchslicer import BatchSlicerError

    def fail(settings: Settings) -> Settings:
        raise BatchSlicerError("BatchSlicer is not installed")

    monkeypatch.setattr("printmon.gui.tray.with_shared_printers", fail)
    own = Settings(printers=PRINTERS, live_updates=False, batchslicer_printers=True)
    tray = TrayApp(app, own, monitor=FakeMonitor(), settings_path=tmp_path / "c.toml", autostart=FakeAutostart())  # type: ignore[arg-type]
    TRAYS.append(tray)

    tray.show_result(CheckResult((), ()))
    assert "BatchSlicer's printers: BatchSlicer is not installed" in tray.tray.toolTip()
