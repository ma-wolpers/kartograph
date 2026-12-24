"""Spalten-CSV im echten Hauptfenster (isolierter Workspace, synthetische Daten).

Prüft: Knopf exportiert die Spalte der ausgewählten Zelle mit dem Spaltentitel
als Kopf und demselben Zellwert wie beim Kopieren (Noten als Trendnote) (Dateidialog durch festen Pfad ersetzt).
"""

from __future__ import annotations

import csv
import io

import pytest
from bw_gui.files import configure_app

from kartograph.adapters.gui import _mixin_column_csv_export
from kartograph.adapters.gui.docs_table_model import NOTES_KEY, grade_column_key
from kartograph.adapters.gui.ui_intents import UiIntent
from kartograph.core.domain.data_view_areas import DataArea
from kartograph.core.intents.grade_intents import RecordGradeIntent
from kartograph.core.intents.note_intents import SetNotesIntent
from kartograph.core.intents.view_intents import SetEditorSurfaceIntent
from kartograph.infrastructure.exporters.export_service import EXPORT_KINDS
from kartograph.tools.isolated_window import open_isolated_window
from kartograph.tools.perf_bench_docs_table import build_synthetic_plan


@pytest.fixture
def window(tmp_path, recorded_opener):
    """Datenansicht (Doku + Noten) eines synthetischen Plans; Öffner nur aufgezeichnet."""
    app, close = open_isolated_window(tmp_path, build_synthetic_plan(3, 1, 1))
    configure_app("Kartograph", EXPORT_KINDS, external_opener=recorded_opener)  # wiring hat neu konfiguriert
    app._controller.dispatch(SetEditorSurfaceIntent(surface="documentation"))
    app.tk_root.update()
    yield app
    close()


def _export(app, monkeypatch, tmp_path, key: str) -> list[list[str]]:
    """Wählt *key*, löst den Spaltenknopf aus und liest die geschriebene Datei."""
    out = tmp_path / "spalte.csv"
    monkeypatch.setattr(_mixin_column_csv_export.filedialog, "asksaveasfilename", lambda **_k: str(out))
    app._set_doc_active_column(key)
    app._sync_docs_cursor()
    assert not app._docs_column_buttons["csv"].instate(["disabled"])
    app._handle_intent(UiIntent.DOCS_COLUMN_CSV)
    app.tk_root.update()
    return list(csv.reader(io.StringIO(out.read_bytes().decode("utf-8-sig"), newline=""), delimiter=";"))


def test_grade_column_is_exported_with_title_as_trend_grade(window, monkeypatch, tmp_path):
    app = window
    first, second = app.current_plan.classroom.students[:2]
    app._controller.dispatch(RecordGradeIntent(student_id=first.student_id, column_id="col0", grade=2.7))
    app._controller.dispatch(RecordGradeIntent(student_id=second.student_id, column_id="col0", grade=None))
    app.tk_root.update()
    rows = _export(app, monkeypatch, tmp_path, grade_column_key("col0"))
    assert rows[0] == ["Name", "Note 0"]
    assert ["Test0", "3+"] in rows and ["Test1", ""] in rows and len(rows) == 4
    assert "als CSV exportiert" in app.status_var.get()


def test_general_notes_keep_one_note_per_line(window, monkeypatch, tmp_path):
    app = window
    app._data_area_switches[DataArea.DOKU].invoke()  # höchstens zwei Bereiche neben den Namen
    app._data_area_switches[DataArea.NOTIZEN].invoke()
    app.tk_root.update()
    first = app.current_plan.classroom.students[0]
    app._controller.dispatch(SetNotesIntent(student_id=first.student_id, notes=["Brille", "Fensterplatz"]))
    app.tk_root.update()
    rows = _export(app, monkeypatch, tmp_path, NOTES_KEY)
    assert ["Test0", "Brille\nFensterplatz"] in rows
