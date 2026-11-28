"""Tests for using BatchSlicer's printers, with a stand-in batchslicer program."""

import json
import sys
from pathlib import Path

import pytest

from printmon.batchslicer import (
    BatchSlicerError,
    merge_printers,
    parse_printers,
    read_printers,
    with_shared_printers,
)
from printmon.cli import main
from printmon.config import PrinterConfig, Settings, load_settings

LISTING = {
    "format": 1,
    "printers": [
        {"name": "k2plus", "type": "moonraker", "url": "http://192.168.1.50:7125"},
        {"name": "voron", "type": "moonraker", "url": "http://voron.local", "has_api_key": True, "api_key": "abc"},
        {"name": "lab", "type": "moonraker", "url": "http://lab:7125", "api_key_env": "LAB_KEY"},
        {"name": "octo", "type": "octoprint", "url": "http://octo.local", "api_key_env": "OCTO_KEY"},
    ],
}


def fake_batchslicer(tmp_path: Path, *, stdout: str = "", stderr: str = "", code: int = 0) -> list[str]:
    """Return a command that behaves like ``batchslicer`` with the given output."""
    script = tmp_path / "fake_batchslicer.py"
    script.write_text(
        "import sys\n"
        "assert sys.argv[1:] == ['printers', '--json', '--with-keys'], sys.argv\n"
        f"sys.stdout.write({stdout!r})\nsys.stderr.write({stderr!r})\nsys.exit({code})\n",
        encoding="utf-8",
    )
    return [sys.executable, str(script)]


def test_moonraker_printers_come_across_and_octoprint_is_skipped(tmp_path: Path) -> None:
    """Names, addresses (unchanged) and keys or key variables are read; OctoPrint is skipped."""
    shared = read_printers(fake_batchslicer(tmp_path, stdout=json.dumps(LISTING)))

    assert shared.printers == (
        PrinterConfig("k2plus", "http://192.168.1.50:7125"),
        PrinterConfig("voron", "http://voron.local", api_key="abc"),
        PrinterConfig("lab", "http://lab:7125", api_key_env="LAB_KEY"),
    )
    assert shared.skipped == ("octo: octoprint printers are not supported yet",)


def test_an_old_batchslicer_asks_for_an_upgrade(tmp_path: Path) -> None:
    """A BatchSlicer without the printers command says to upgrade it."""
    command = fake_batchslicer(
        tmp_path, stderr="batchslicer: error: unrecognized arguments: printers --json", code=2
    )

    with pytest.raises(BatchSlicerError, match="pipx upgrade batchslicer"):
        read_printers(command)


def test_batchslicer_not_installed(monkeypatch: pytest.MonkeyPatch) -> None:
    """Without BatchSlicer, the message says how to install it."""
    monkeypatch.setattr("printmon.batchslicer.find_batchslicer", lambda: None)

    with pytest.raises(BatchSlicerError, match="pipx install batchslicer"):
        read_printers()


def test_problems_in_batchslicers_configuration_are_passed_on() -> None:
    """BatchSlicer's own error is shown; an unknown format asks to upgrade 3dprintmon."""
    with pytest.raises(BatchSlicerError, match="configuration has a problem: printers.x"):
        parse_printers({"format": 1, "error": "printers.x: bad", "printers": []})
    with pytest.raises(BatchSlicerError, match="pipx upgrade 3dprintmon"):
        parse_printers({"format": 2, "printers": []})


def test_shared_printers_are_added_unless_already_watched() -> None:
    """A printer with the same name or address as one of 3dprintmon's own is not added twice."""
    own = (PrinterConfig("K2", "http://192.168.1.50:7125"),)
    shared = (
        PrinterConfig("k2plus", "http://192.168.1.50:7125"),  # same address
        PrinterConfig("k2", "http://other:7125"),  # same name
        PrinterConfig("voron", "http://voron.local"),
    )

    assert [p.name for p in merge_printers(own, shared)] == ["K2", "voron"]


def test_settings_include_batchslicers_printers_only_when_asked(tmp_path: Path) -> None:
    """batchslicer_printers turns the sharing on; off, BatchSlicer is not even run."""
    command = fake_batchslicer(tmp_path, stdout=json.dumps(LISTING))
    off = Settings(printers=(PrinterConfig("Mine", "http://mine:7125"),))

    assert with_shared_printers(off, ["no-such-program"]) == off
    on = with_shared_printers(Settings(printers=off.printers, batchslicer_printers=True), command)
    assert [p.name for p in on.printers] == ["Mine", "k2plus", "voron", "lab"]


def test_import_adds_and_updates_printers(
    tmp_path: Path, isolated_config: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """import-batchslicer saves the printers, keeping a camera address set only in 3dprintmon."""
    command = fake_batchslicer(tmp_path, stdout=json.dumps(LISTING))
    monkeypatch.setattr("printmon.batchslicer.find_batchslicer", lambda: command)
    main(["add", "k2plus", "http://old:7125"])
    settings = load_settings(isolated_config)
    from dataclasses import replace

    from printmon.config import save_settings

    k2 = replace(settings.printers[0], camera_url="http://k2/cam.jpg")
    save_settings(settings.with_printer(k2), isolated_config)

    assert main(["import-batchslicer"]) == 0

    printers = {p.name: p for p in load_settings(isolated_config).printers}
    assert printers["k2plus"].url == "http://192.168.1.50:7125"
    assert printers["k2plus"].camera_url == "http://k2/cam.jpg"
    assert printers["lab"].api_key_env == "LAB_KEY"
    assert "Skipped octo: octoprint printers are not supported yet." in capsys.readouterr().out


def test_status_says_why_batchslicers_printers_are_missing(
    isolated_config: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """With sharing on but no BatchSlicer, status warns and carries on with its own printers."""
    monkeypatch.setattr("printmon.batchslicer.find_batchslicer", lambda: None)
    isolated_config.parent.mkdir(parents=True)
    isolated_config.write_text("batchslicer_printers = true\n", encoding="utf-8")

    assert main(["status"]) == 1  # no printers at all
    assert "not watching BatchSlicer's printers" in capsys.readouterr().err


def test_list_says_batchslicers_printers_are_watched(
    isolated_config: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """With sharing on and no printers of its own, list says where the printers come from."""
    isolated_config.parent.mkdir(parents=True)
    isolated_config.write_text("batchslicer_printers = true\n", encoding="utf-8")

    assert main(["list"]) == 0
    assert "watching the printers set up in BatchSlicer" in capsys.readouterr().out
