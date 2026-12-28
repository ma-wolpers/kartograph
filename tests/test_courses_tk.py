"""Lerngruppen, Kurse und Personen ohne Platz im echten Hauptfenster (isolierter Workspace, erfundene Namen).

Die Dialoge werden über ihre Widgets bedient, damit auch die Verdrahtung geprüft ist.
"""

from __future__ import annotations

import pytest
from stammbuch.school_term import SchoolTerm

from bw_gui.runtime import ui
from kartograph.adapters.gui import _mixin_courses, _mixin_plan_crud
from kartograph.adapters.gui.ui_intents import UiIntent
from kartograph.core.domain.data_view_areas import DataArea
from kartograph.core.domain.models_v4 import GradeColumn
from kartograph.core.domain.plan_course import NO_COURSE_MESSAGE, UNASSIGNED_COURSE, PlanCourse
from kartograph.core.domain.register import GroupKind
from kartograph.core.intents.course_intents import AddCourseIntent, SelectCourseIntent
from kartograph.core.intents.edit_intents import UndoIntent
from kartograph.core.intents.grade_intents import AddGradeColumnIntent
from kartograph.core.intents.plan_intents import CreatePlanIntent
from kartograph.core.intents.view_intents import SetEditorSurfaceIntent
from kartograph.core.usecases.v4.student_usecases import create_student, rename_student
from kartograph.core.usecases.v4.symbol_usecases import record_symbol
from kartograph.tools.isolated_window import open_isolated_window
from tests.conftest import make_old_plan, make_student

TERM = SchoolTerm.parse("26-2")
MATHS, INFORMATICS = PlanCourse("Mat", TERM), PlanCourse("Inf", TERM)


def old_plan():
    """Alter Plan mit drei Personen, einer Notenspalte und einem Dokutag im Herbst 2026."""
    plan = make_old_plan(students=[make_student(first_name=f"Test{i}", last_name=f"Schueler{i}", x=i) for i in range(3)], name="gr6 Mathe")
    plan.documentation_of(UNASSIGNED_COURSE).grade_columns.append(GradeColumn("k1", "schriftlich", "Arbeit 1"))
    return record_symbol(plan, UNASSIGNED_COURSE, plan.classroom.students[0].student_id, "2026-10-05", "Material", 1)


@pytest.fixture
def window(tmp_path):
    """Hauptfenster mit offener Lerngruppe „gr6“ ohne Kurs und Personen; daneben ein alter Plan."""
    app, close = open_isolated_window(tmp_path, old_plan())
    app._controller.dispatch(CreatePlanIntent(name="gr6"))
    app.tk_root.update()
    yield app
    close()


def _add_courses(app, *courses: PlanCourse) -> None:
    for course in courses:
        app._controller.dispatch(AddCourseIntent(course=course, grade_level=6))
    app.tk_root.update()


def _widgets(parent, kind: str) -> list:
    """Alle Nachfahren der Tk-Klasse *kind* in Aufbaureihenfolge."""
    found = [child for child in parent.winfo_children() if child.winfo_class() == kind]
    return found + [w for child in parent.winfo_children() for w in _widgets(child, kind)]


def _dialog(app):
    """Der eine offene Dialog."""
    app.tk_root.update()
    (dialog,) = [w for w in app.tk_root.winfo_children() if isinstance(w, ui.Toplevel) and w.grab_status()]
    return dialog


def _click(app, dialog, text: str) -> None:
    next(b for b in _widgets(dialog, "TButton") if b.cget("text") == text).invoke()
    app.tk_root.update()


def _rows(app) -> list[str]:
    return [row.strip() for row in app.plan_listbox.get(0, "end")]


def _back_to_list(app) -> None:
    app._return_to_plan_list()
    app.tk_root.update()


def test_new_group_dialog_asks_for_name_and_kind(window):
    app = window
    app.create_new_plan_dialog()
    dialog = _dialog(app)
    _click(app, dialog, "OK")
    assert dialog.winfo_exists()  # a missing name keeps the dialog open
    _widgets(dialog, "TEntry")[0].insert(0, "ma 1")
    _widgets(dialog, "TRadiobutton")[1].invoke()
    _click(app, dialog, "OK")
    assert app.current_plan.meta.name == "ma-1"
    group = app.plan_repository.learning_group(app.current_plan_path)
    assert group.kind is GroupKind.COURSE_GROUP


def test_new_course_dialog_suggests_grade_and_selects_the_course(window):
    app = window
    app.new_course_dialog()
    dialog = _dialog(app)
    assert _widgets(dialog, "TEntry")[0].get() == "6"
    _click(app, dialog, "OK")
    assert app.current_plan.course_books == []  # no subject chosen yet
    next(r for r in _widgets(dialog, "TRadiobutton") if r.cget("text") == "Mathematik").invoke()
    _click(app, dialog, "OK")
    (book,) = app.current_plan.course_books
    assert (book.course.subject_short, book.grade_level) == ("Mat", 6)
    assert app.active_course == book.course


def test_course_bar_switches_between_grade_books_in_both_views(window):
    app = window
    _add_courses(app, MATHS, INFORMATICS)
    app._controller.dispatch(AddGradeColumnIntent(category="schriftlich", title="Arbeit", weight=1.0))
    app._controller.dispatch(SetEditorSurfaceIntent(surface="documentation"))
    app.tk_root.update()
    assert app._course_choice_var.get() == "Inf 26-2"
    assert [c.title for c in app.active_documentation.grade_columns] == ["Arbeit"]
    app._on_course_picked(app._course_choices.index(MATHS))
    app.tk_root.update()
    assert app._course_choice_var.get() == "Mat 26-2"
    assert app.active_documentation.grade_columns == []
    assert all(str(box.cget("state")) == "readonly" for box in app._course_boxes)
    app._on_course_picked(0)
    assert app.active_course is None and app._course_choice_var.get() == "Nur Sitzplan"


def test_without_course_grades_and_doku_are_blocked_but_notes_work(window):
    app = window
    app._controller.dispatch(SetEditorSurfaceIntent(surface="documentation"))
    app.tk_root.update()
    app._handle_intent(UiIntent.DOCS_WEIGHTING)
    assert app.status_var.get() == NO_COURSE_MESSAGE
    assert not app._course_missing_for(DataArea.NOTIZEN)
    grade_button = next(b for area, b in app._docs_area_buttons if area is DataArea.NOTEN)
    assert grade_button.instate(["disabled"])
    _add_courses(app, MATHS)
    assert not grade_button.instate(["disabled"])


def test_plan_without_group_keeps_its_grade_book_and_offers_no_courses(window):
    app = window
    app.open_plan(app.plans_dir / "synthetisch.json")
    app.tk_root.update()
    assert app.active_documentation.grade_columns
    assert all(str(box.cget("state")) == "disabled" for box in app._course_boxes)
    app.new_course_dialog()  # an old plan needs the takeover first
    assert _dialog(app).title() == "In Lerngruppe übernehmen"


def test_list_shows_courses_below_their_group_and_returns_to_the_row(window):
    app = window
    _add_courses(app, MATHS, INFORMATICS)
    _back_to_list(app)
    start = next(i for i, row in enumerate(_rows(app)) if row.startswith("gr6"))
    assert _rows(app)[start + 1:start + 3] == ["Inf 26-2", "Mat 26-2"]
    assert app._marked_plan_list_entry().course == INFORMATICS  # the row just left
    app.plan_listbox.selection_clear(0, "end")
    app.plan_listbox.selection_set(start + 2)
    app.open_selected_plan_from_list()
    assert app.active_course == MATHS
    app._controller.dispatch(SelectCourseIntent(course=None))
    _back_to_list(app)
    assert app._marked_plan_list_entry().course is None and app._marked_plan_list_entry().name == "gr6"


def test_deleting_a_course_row_removes_only_the_course_and_can_be_undone(window, monkeypatch):
    app = window
    _add_courses(app, MATHS, INFORMATICS)
    _back_to_list(app)
    asked = []
    for module in (_mixin_courses, _mixin_plan_crud):
        monkeypatch.setattr(module.messagebox, "askyesno", lambda title, text, **_k: asked.append(title) or True)
    app.delete_selected_plan_dialog()
    app.tk_root.update()
    assert asked == ["Kurs entfernen"]
    assert [book.course for book in app.current_plan.course_books] == [MATHS]
    app._controller.dispatch(UndoIntent(steps=1))
    assert app.current_plan.has_course(INFORMATICS)


def test_members_of_a_class_join_a_course_group_and_get_the_marked_seats(window):
    app = window
    plan = app.current_plan
    for x, first_name in ((1, "Annabella"), (2, "Benno")):
        plan = create_student(plan, x, 0)
        plan = rename_student(plan, plan.student_at(x, 0).student_id, first_name, "Quastenflosser")
    app.plan_repository.save_plan(plan, app.current_plan_path)
    app._controller.dispatch(CreatePlanIntent(name="ma1", kind=GroupKind.COURSE_GROUP))
    app.add_members_dialog()
    dialog = _dialog(app)
    for box in _widgets(dialog, "TCheckbutton"):
        box.invoke()
    _click(app, dialog, "OK")
    assert app.plan_name_var.get() == "ma1 · 2 ohne Platz"
    app.selection.set_single(3, 3)
    app.selection.set_focus(4, 3)
    app.unseated_members_dialog()
    _click(app, _dialog(app), "An Tische setzen")
    assert [app.current_plan.student_at(x, 3).first_name for x in (3, 4)] == ["Annabella", "Benno"]
    assert app.plan_name_var.get() == "ma1"


def test_empty_folder_shows_a_hint_and_creates_nothing(window, monkeypatch):
    app = window
    _back_to_list(app)
    for path in app.plans_dir.glob("*.json"):
        path.unlink()
    app.refresh_plan_list()
    app.tk_root.update()
    assert _rows(app) == [] and list(app.plans_dir.glob("*.json")) == []
    assert "Neue Lerngruppe" in app.list_hint_var.get() and app.list_hint_label.winfo_ismapped()


def test_unreadable_register_is_reported_above_the_list(window):
    app = window
    _back_to_list(app)
    (app.plans_dir / "Register" / "lerngruppen.json").write_text("{", encoding="utf-8")
    app.refresh_plan_list()
    app.tk_root.update()
    assert len(_rows(app)) == 1  # the old plan is still listed
    assert "lerngruppen.json" in app.list_hint_var.get() and app.list_hint_label.winfo_ismapped()


def test_course_choice_stays_visible_in_the_smallest_window(window):
    app = window
    root = app.tk_root
    root.geometry("{}x{}".format(*root.minsize()))
    for surface, box in zip(("grid", "documentation"), app._course_boxes):
        app._controller.dispatch(SetEditorSurfaceIntent(surface=surface))
        root.update()
        assert box.winfo_ismapped() and box.winfo_width() == box.winfo_reqwidth()
        assert box.winfo_rootx() + box.winfo_width() <= root.winfo_rootx() + root.winfo_width()


def test_person_picker_lists_last_names_first(window):
    """Die Liste ist nach Nachname sortiert, ohne ihn steht der Vorname allein."""
    from kartograph.adapters.gui._mixin_members import person_options
    from kartograph.core.domain.register import PersonName

    options = person_options({"a" * 32: PersonName("Zoe"), "b" * 32: PersonName("Ada", "Älter", "Addi")})
    assert [label for _value, label in options] == ["Zoe", "Älter, Ada"]
