"""Exporte auf eine Zieldatei, die ein anderes Programm geöffnet hält (wie ein PDF-Betrachter).

Die Sperre ist echt: ``CreateFileW`` mit Lesezugriff und nur ``FILE_SHARE_READ``,
so wie ein PDF-Betrachter eine Datei offen hält. Vor der Umstellung auf
``bw_gui.files`` scheiterte jeder Export dabei mit ``OSError`` und ließ das Ziel
unverändert (so charakterisiert). Jetzt (bw-gui-Entscheidungen 44/46): Der Export
wird vor dem Schreiben mit ``FileLockedError`` blockiert, das Ziel bleibt
unverändert, keine Hilfsdatei bleibt liegen; nur nach ausdrücklicher Wahl
„Als ‚Name (neu)‘ speichern“ entsteht eine Datei daneben. Nur synthetische
Dateien unter ``tmp_path``.
"""

from __future__ import annotations

import ctypes
import sys
from contextlib import contextmanager
from ctypes import wintypes

import pytest

from bw_gui.dialogs.export_feedback import export_error_text
from bw_gui.files import FileLockedError, apply_export_settings

from kartograph.core.domain.models_v4 import GroupSeat, TableGroup
from kartograph.infrastructure.exporters.export_service import export_through_service
from kartograph.infrastructure.exporters.namenfit_csv_exporter import export_namenfit_csv
from kartograph.infrastructure.exporters.student_png_zip_exporter import export_student_pngs_zip
from tests.conftest import make_plan, make_student

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Sperre wie ein PDF-Betrachter nur unter Windows")

_GENERIC_READ = 0x80000000
_FILE_SHARE_READ = 0x1
_OPEN_EXISTING = 3


@contextmanager
def held_like_pdf_viewer(path):
    """Hält *path* offen wie ein PDF-Betrachter (andere dürfen nur lesen)."""
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateFileW.restype = wintypes.HANDLE
    kernel32.CreateFileW.argtypes = [
        wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE
    ]
    handle = kernel32.CreateFileW(str(path), _GENERIC_READ, _FILE_SHARE_READ, None, _OPEN_EXISTING, 0x80, None)
    if handle in (None, wintypes.HANDLE(-1).value):
        raise OSError(ctypes.get_last_error(), "CreateFileW")
    try:
        yield
    finally:
        kernel32.CloseHandle(handle)


def _grouped_plan():
    s1 = make_student(x=0, y=0, first_name="Anna", last_name="Gold")
    s2 = make_student(x=1, y=0, first_name="Ben", last_name="Meier")
    plan = make_plan(students=[s1, s2])
    plan.tablegroups = [
        TableGroup(group_id=1, seats=[GroupSeat(x=0, y=0), GroupSeat(x=1, y=0)])
    ]
    return plan


def _only(tmp_path, name):
    assert sorted(p.name for p in tmp_path.iterdir()) == [name]


def test_csv_export_to_a_held_file_is_blocked_and_leaves_it(tmp_path, recorded_opener):
    target = tmp_path / "klasse.csv"
    target.write_bytes(b"alt")
    with held_like_pdf_viewer(target):
        result = export_namenfit_csv(_grouped_plan(), target, name_format="Vorname Nachname")
    assert not result.artifacts
    assert isinstance(result.failures[0].error, FileLockedError)
    assert target.read_bytes() == b"alt"
    _only(tmp_path, "klasse.csv")
    assert recorded_opener.calls == []


def test_zip_export_to_a_held_file_is_blocked_and_leaves_it(tmp_path):
    pytest.importorskip("PIL")
    target = tmp_path / "klasse.zip"
    target.write_bytes(b"alt")
    with held_like_pdf_viewer(target):
        outcome = export_student_pngs_zip(_grouped_plan(), target)
    assert isinstance(outcome.result.failures[0].error, FileLockedError)
    assert target.read_bytes() == b"alt"
    _only(tmp_path, "klasse.zip")


def test_pdf_blocked_message_points_to_the_setting(tmp_path):
    target = tmp_path / "plan.pdf"
    target.write_bytes(b"%PDF alt")
    with held_like_pdf_viewer(target):
        result = export_through_service("pdf", target, lambda path: path.write_bytes(b"%PDF neu"))
    text = export_error_text(result.failures[0].error)
    assert "plan.pdf" in text and "Gesperrte Zieldatei" in text and "Name (neu)" in text
    assert target.read_bytes() == b"%PDF alt"


def test_pdf_with_alternate_setting_writes_name_neu_and_opens_it(tmp_path, recorded_opener):
    apply_export_settings({"export_locked_target_policy": "alternate_name"})
    target = tmp_path / "plan.pdf"
    target.write_bytes(b"%PDF alt")
    with held_like_pdf_viewer(target):
        result = export_through_service("pdf", target, lambda path: path.write_bytes(b"%PDF neu"))
    (artifact,) = result.artifacts
    assert artifact.path == tmp_path / "plan (neu).pdf"
    assert artifact.path.read_bytes() == b"%PDF neu"
    assert target.read_bytes() == b"%PDF alt"
    assert recorded_opener.calls == [("open_document", artifact.path)]
