"""Assistent „In Lerngruppe übernehmen“ im echten Hauptfenster (isolierter Workspace, erfundene Namen)."""

from __future__ import annotations

import pytest

from kartograph.adapters.gui.ui_intents import UiIntent
from kartograph.core.domain.models_v4 import GradeColumn, GradeConflict
from kartograph.core.domain.plan_course import OLD_PLAN_MESSAGE, UNASSIGNED_COURSE
from kartograph.core.domain.plan_names import plan_names
from kartograph.tools.isolated_window import open_isolated_window, store_plan
from tests.conftest import make_old_plan, make_student
from tests.test_courses_tk import _back_to_list, _click, _dialog, _rows, _widgets, old_plan


@pytest.fixture
def window(tmp_path):
    """Hauptfenster mit offenem alten Plan „gr6 Mathe“ (Test0 bis Test2)."""
    app, close = open_isolated_window(tmp_path, old_plan())
    yield app
    close()


def _start(app):
    app._handle_intent(UiIntent.TAKE_OVER_PLAN)
    return _dialog(app)


def _value(widget) -> str:
    return widget.getvar(str(widget.cget("textvariable")))


def _error(dialog) -> str:
    return next(_value(label) for label in _widgets(dialog, "TLabel") if str(label.cget("style")) == "Error.TLabel")


def _texts(dialog) -> str:
    return " ".join(str(label.cget("text")) for label in _widgets(dialog, "TLabel"))


def _take_over_maths(app):
    """Erste Übernahme mit allen Vorschlägen."""
    dialog = _start(app)
    for button in ("Weiter", "Weiter", "Übernehmen"):
        _click(app, dialog, button)
    assert not dialog.winfo_exists()
    return app.current_plan


def _second_plan(app, tmp_path, *students, name="gr6 Info"):
    plan = make_old_plan(students=list(students), name=name)
    store_plan(tmp_path, plan, app.plans_dir / "info.json")
    app.open_plan(app.plans_dir / "info.json")
    app.tk_root.update()


def test_suggestions_come_from_name_and_documentation(window):
    app = window
    assert "alter Plan" in _rows(app)[0]
    dialog = _start(app)
    group, term = _widgets(dialog, "TCombobox")
    assert group.get() == "gr6" and term.get().startswith("26-2")
    assert _widgets(dialog, "TEntry")[0].get() == "6"
    plan = _take_over_maths_from(app, dialog)
    assert plan.meta.name == "gr6" and app.active_course.label() == "Mat 26-2"
    assert app.active_documentation.grade_columns and app.active_documentation.sessions
    assert app.current_plan_path.name == "gr6.json"
    assert plan.classroom.students[0].first_name == "Test0"
    _back_to_list(app)
    assert _rows(app) == ["gr6  |  3 Schülertische", "Mat 26-2"]


def _take_over_maths_from(app, dialog):
    for button in ("Weiter", "Weiter", "Übernehmen"):
        _click(app, dialog, button)
    return app.current_plan


def test_missing_subject_keeps_the_page_open(window, tmp_path):
    app = window
    _second_plan(app, tmp_path, make_student(first_name="Cora", last_name="Zander"), name="gr7")
    dialog = _start(app)
    _click(app, dialog, "Weiter")
    assert "Fach" in _error(dialog)
    _widgets(dialog, "TRadiobutton")[2].invoke()
    _click(app, dialog, "Weiter")
    assert _error(dialog) == "" and "1 Personen kommen neu dazu" in _texts(dialog)


def test_second_plan_asks_for_unclear_persons_and_contradictions(window, tmp_path):
    app = window
    before = _take_over_maths(app)
    same, similar = make_student(first_name="Test0", last_name="Schueler0", x=0), make_student(first_name="Test1", last_name="", x=1)
    same.permanently_absent = True
    _second_plan(app, tmp_path, same, similar)
    dialog = _start(app)
    _click(app, dialog, "Weiter")
    unclear, clear = _widgets(dialog, "TCombobox")
    assert unclear.get() == "Bitte wählen …" and clear.get() == "Schueler0, Test0 (gr6)"
    _click(app, dialog, "Weiter")
    assert "1 Person" in _error(dialog)
    unclear.set("Schueler1, Test1 (gr6)")
    _widgets(dialog, "TRadiobutton")[1].invoke()  # keep the seating of the old plan
    _click(app, dialog, "Weiter")
    _click(app, dialog, "Weiter")
    assert "1 Frage" in _error(dialog)
    _click(app, dialog, "Zurück")
    assert _widgets(dialog, "TCombobox")[0].get() == "Schueler1, Test1 (gr6)"
    _click(app, dialog, "Weiter")
    _click(app, dialog, "Alle offenen: alter Plan")
    _click(app, dialog, "Weiter")
    assert "2 Personen zugeordnet, 0 neu" in _texts(dialog)
    _click(app, dialog, "Übernehmen")

    plan = app.current_plan
    assert [book.course.label() for book in plan.course_books] == ["Mat 26-2", "Inf 26-2"]
    assert plan_names(plan).keys() == plan_names(before).keys()
    absent = [s.first_name for s in plan.classroom.students if s.permanently_absent]
    assert absent == ["Test0"] and len(plan.snapshots) == 1


def test_cancel_and_refusal_leave_everything_as_it_was(window, tmp_path):
    app = window
    _take_over_maths(app)
    _second_plan(app, tmp_path, make_student(first_name="Cora", last_name="Zander"), name="gr6 Mathe")
    before = {p: p.read_bytes() for p in app.plans_dir.rglob("*.json")}
    dialog = _start(app)
    _widgets(dialog, "TCombobox")[1].set("26-2 (1. Halbjahr 2026/27)")  # already taken by gr6
    _click(app, dialog, "Weiter")
    assert "gibt es in gr6 schon" in _error(dialog)
    _click(app, dialog, "Abbrechen")
    assert {p: p.read_bytes() for p in app.plans_dir.rglob("*.json")} == before
    assert app.current_plan.group_id == ""


def test_old_plan_shows_the_hint_instead_of_an_edit(window):
    app = window
    person = app.current_plan.classroom.students[0]
    app.selection.set_single(person.seat.x, person.seat.y)
    app.set_selected_permanent_absence(True)
    app.tk_root.update()
    assert not any(s.permanently_absent for s in app.current_plan.classroom.students)
    assert app.status_var.get() == OLD_PLAN_MESSAGE


def test_grade_conflicts_are_asked_after_the_takeover_not_before(window, tmp_path):
    app = window
    student = make_student(first_name="Cora", last_name="Zander")
    plan = make_old_plan(students=[student], name="gr7 Mathe")
    book = plan.documentation_of(UNASSIGNED_COURSE)
    book.grade_columns.append(GradeColumn("k1", "schriftlich", "Arbeit 1"))
    book.grades[student.student_id] = {"k1": 2.0}
    book.grade_conflicts.append(GradeConflict(student.student_id, "k1", (("2026-09-01", 3.0), ("2026-10-01", 2.0))))
    store_plan(tmp_path, plan, app.plans_dir / "gr7.json")
    app.open_plan(app.plans_dir / "gr7.json")
    dialog = _start(app)  # exactly one dialog: no question about grades yet
    _take_over_maths_from(app, dialog)
    assert _dialog(app).title() == "Mehrere Noten in einer Spalte"
