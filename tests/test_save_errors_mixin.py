"""``SaveErrorsMixin``: Speicher- und Sicherungsfehler sichtbar, Dialog einmal pro Problem (ohne Fenster)."""

from __future__ import annotations

from pathlib import Path

from bw_gui.files import FileAccessError

from kartograph.adapters.gui import _mixin_save_errors as module
from kartograph.adapters.gui._mixin_save_errors import SETTINGS_NOT_SAVED_STATUS, SaveErrorsMixin, backup_failed_status


class _Var:
    def __init__(self) -> None:
        self.value = ""

    def set(self, value: str) -> None:
        self.value = value


class _Host(SaveErrorsMixin):
    def __init__(self) -> None:
        self.status_var = _Var()


def test_settings_error_shows_dialog_once_per_problem_but_status_every_time(monkeypatch):
    shown = []
    monkeypatch.setattr(module.messagebox, "showerror", lambda title, text, parent=None: shown.append((title, text)))
    host = _Host()
    error = FileAccessError("Die Datei „kartograph_settings.json“ ist schreibgeschützt.", path=Path("x.json"))
    host.report_settings_save_error(error)
    host.status_var.set("anderes")
    host.report_settings_save_error(error)
    assert len(shown) == 1
    assert "schreibgeschützt" in shown[0][1] and "nicht gespeichert" in shown[0][1]
    assert host.status_var.value == SETTINGS_NOT_SAVED_STATUS
    assert host._settings_save_failures == 2


def test_backup_error_goes_to_status_line_only(monkeypatch):
    monkeypatch.setattr(module.messagebox, "showerror", lambda *a, **k: (_ for _ in ()).throw(AssertionError("kein Dialog")))
    host = _Host()
    error = FileAccessError("Ordner voll.", path=Path("b"))
    host.report_backup_error(error)
    assert host.status_var.value == backup_failed_status(error)
    assert "Der Plan selbst ist gespeichert." in host.status_var.value
