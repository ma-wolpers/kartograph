"""Löschfristen im echten Hauptfenster: Hinweis, Dialog, Einstellungen (isolierter Workspace, erfundene Namen)."""

from __future__ import annotations

from datetime import date

import pytest

import kartograph.adapters.gui._mixin_retention as module
from bw_gui.dialogs import RETENTION_KEYS, RetentionDecision
from kartograph.adapters.gui.ui_intents import UiIntent
from kartograph.tools.isolated_window import open_isolated_window
from tests.conftest import make_plan, make_student
from tests.test_courses_tk import _back_to_list


class _Clock(date):
    """„Heute“ für das Fenster; die Pläne tragen Kurs 26-2, fällig am 11.09.2027."""

    now = date(2027, 9, 12)

    @classmethod
    def today(cls):
        return cls.now


@pytest.fixture
def window(tmp_path, monkeypatch):
    """Hauptfenster in der Planliste, einen Tag nach Ablauf der Frist."""
    monkeypatch.setattr(_Clock, "now", date(2027, 9, 12))
    monkeypatch.setattr(module, "date", _Clock)
    app, close = open_isolated_window(tmp_path, make_plan(students=[make_student(first_name="Annabella", last_name="Quastenflosser")]))
    _back_to_list(app)
    yield app
    close()


def _answer(monkeypatch, decide):
    """Ersetzt den Dialog; *decide* bekommt die Einträge und liefert die Entscheidung."""
    shown = []

    def ask(_self, _title, items, *, check_deferral, notice, parent):
        shown.append((items, notice))
        return decide(items, check_deferral)

    monkeypatch.setattr(module.RetentionDialogService, "ask", ask)
    return shown


def test_hint_dialog_and_deletion(window, monkeypatch, tmp_path):
    app = window
    app._check_retention()
    assert "1 fällig" in app.list_hint_var.get() and app.list_hint_label.winfo_manager()
    app.open_plan(app._plan_index[0].path)
    shown = _answer(monkeypatch, lambda items, _check: RetentionDecision(delete=(items[0].key,)))
    app._handle_intent(UiIntent.RETENTION)
    app.tk_root.update()
    ((item,), notice), = shown
    assert item.can_delete and item.state == "fällig seit 11.09.2027" and "Namenfit" in notice
    assert app.current_plan is None and "endgültig gelöscht" in app.status_var.get()
    assert "fällig" not in app.list_hint_var.get()
    left = [p for p in tmp_path.rglob("*") if p.is_file() and b"Quastenflosser" in p.read_bytes()]
    assert left == []


def test_postponing_keeps_everything(window, monkeypatch):
    app = window
    until = date(2027, 12, 1)

    def decide(items, check):
        with pytest.raises(ValueError):
            check(items[0].key, date(2027, 9, 12), "zu früh")
        check(items[0].key, until, "Nachprüfung")
        return RetentionDecision(defer={items[0].key: (until, "Nachprüfung")})

    _answer(monkeypatch, decide)
    app.retention_dialog()
    assert app.list_hint_var.get() == "" and "1 zurückgestellt" in app.status_var.get()
    assert len(app._plan_index) == 2


def test_nothing_due_names_the_next_day(window, monkeypatch):
    app, messages = window, []
    monkeypatch.setattr(_Clock, "now", date(2027, 1, 10))
    monkeypatch.setattr(module.messagebox, "showinfo", lambda _title, text, **_k: messages.append(text))
    app._check_retention()
    app.retention_dialog()
    assert app.list_hint_var.get() == "" and messages == ["Löschfristen: Zurzeit ist nichts zu löschen. Nächster Termin: 11.09.2027."]


def test_settings_section_saves_and_checks(window, monkeypatch):
    app, errors = window, []
    monkeypatch.setattr("kartograph.adapters.gui._mixin_settings.messagebox.showerror", lambda _t, text, **_k: errors.append(text))
    assert "retention" in [section.key for section in app._build_settings_dialog_spec().sections]
    values = app._settings_dialog_values()
    assert app._apply_settings_dialog_payload({**values, "retention_grace_weeks": 20})
    assert app._controller.state.settings.retention["retention_grace_weeks"] == 20 and app.list_hint_var.get() == ""
    assert not app._apply_settings_dialog_payload({**values, "retention_year_end": "31.02."})
    assert errors and app._controller.state.settings.retention["retention_grace_weeks"] == 20
    without = {key: value for key, value in values.items() if key not in RETENTION_KEYS}
    assert app._apply_settings_dialog_payload(without)
    assert app._controller.state.settings.retention["retention_grace_weeks"] == 20


def test_template_dialog_fills_the_empty_plan(window, monkeypatch):
    app = window
    _answer(monkeypatch, lambda items, _check: RetentionDecision(delete=(items[0].key,)))
    app.retention_dialog()
    path, _plan = app.plan_repository.create_new_plan(app.plans_dir, "ma1")
    app.open_plan(path)
    app.seating_template_dialog()
    app.tk_root.update()
    dialog = next(w for w in app.tk_root.winfo_children() if w.winfo_class() == "Toplevel" and w.title().startswith("Tischanordnung"))
    from tests.test_courses_tk import _click, _widgets

    labels = [str(button.cget("text")) for button in _widgets(dialog, "TButton")]
    _click(app, dialog, labels[0] if "bbrechen" not in labels[0] else labels[1])
    assert [s.is_named() for s in app.current_plan.classroom.students] == [False]
