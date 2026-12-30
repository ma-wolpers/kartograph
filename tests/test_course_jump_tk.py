"""Springen zwischen Sitzplan und Kurs (Schulpilot) im echten Hauptfenster (isolierter Workspace, erfundene Namen).

Die Andockstelle zum Kursplaner ist ein Fake, der die Aufrufe mitschreibt; das Sprungziel
``kartograph.gui_module.open_course`` sucht nur in der geladenen Planliste.
"""

from __future__ import annotations

import pytest
from stammbuch.course_key import CourseKey
from stammbuch.school_term import SchoolTerm

from kartograph.adapters.gui import _mixin_course_jump
from kartograph.adapters.gui.ui_intents import UiIntent
from kartograph.core.domain.plan_course import PlanCourse
from kartograph.core.intents.course_intents import AddCourseIntent, SelectCourseIntent
from kartograph.core.intents.plan_intents import CreatePlanIntent
from kartograph.gui_module import open_course
from kartograph.tools.isolated_window import open_isolated_window
from tests.conftest import make_old_plan, make_student

TERM = SchoolTerm.parse("26-2")
MATHS = PlanCourse("Mat", TERM)


class _Planner:
    """Fake der Andockstelle ``CoursePlannerLink``: schreibt mit, wohin gesprungen werden soll."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, CourseKey | None]] = []

    def open_course(self, group_name: str, course: CourseKey | None) -> None:
        self.calls.append((group_name, course))


def _window(tmp_path, planner):
    """Hauptfenster mit der Lerngruppe „gr6“ (Kurs Mat 26-2) und daneben „gr7“ ohne Kurs."""
    plan = make_old_plan(students=[make_student(first_name="Test", last_name="Schueler", x=0)], name="alt")
    app, close = open_isolated_window(tmp_path, plan, course_planner=planner)
    app._controller.dispatch(CreatePlanIntent(name="gr7"))
    app._controller.dispatch(CreatePlanIntent(name="gr6"))
    app._controller.dispatch(AddCourseIntent(course=MATHS, grade_level=6))
    app.refresh_plan_list()
    app.tk_root.update()
    return app, close


@pytest.fixture
def planner():
    return _Planner()


@pytest.fixture
def window(tmp_path, planner):
    app, close = _window(tmp_path, planner)
    yield app
    close()


def _buttons(parent, text: str) -> list:
    """Alle ttk-Knöpfe mit diesem Text unter *parent*."""
    found = [child for child in parent.winfo_children() if child.winfo_class() == "TButton" and child.cget("text") == text]
    return found + [button for child in parent.winfo_children() for button in _buttons(child, text)]


def test_the_button_jumps_with_group_and_chosen_course(window, planner):
    assert _buttons(window.tk_root, "Kursplan")  # in the course bar (grid and data view)
    window._handle_intent(UiIntent.OPEN_IN_COURSE_PLANNER)
    assert planner.calls == [("gr6", CourseKey("Mat", "gr6", TERM))]


def test_only_the_seating_plan_lets_the_course_planner_choose(window, planner):
    window._controller.dispatch(SelectCourseIntent(course=None))
    window.tk_root.update()
    window._handle_intent(UiIntent.OPEN_IN_COURSE_PLANNER)
    assert planner.calls == [("gr6", None)]


def test_a_course_from_the_planner_opens_its_grade_book(window):
    open_course(window, CourseKey("Mat", "gr7", TERM))  # gr7 has no such course: its seating plan, with a hint
    window.tk_root.update()
    assert window.current_plan.meta.name == "gr7" and window.active_course is None
    assert window.status_var.get() == "Kein Notenbuch für Mat gr7 26-2 – der Sitzplan von gr7 ist offen"

    open_course(window, CourseKey.parse("Mat GR6 26-2"))  # the group by its key, never by its text
    window.tk_root.update()
    assert window.current_plan.meta.name == "gr6" and window.active_course == MATHS


def test_a_course_just_added_is_found_before_the_plan_list_knows_it(window):
    informatics = PlanCourse("Inf", TERM)
    window._controller.dispatch(SelectCourseIntent(course=None))
    window._controller.dispatch(AddCourseIntent(course=informatics, grade_level=6))  # saved later, list not refreshed
    window._controller.dispatch(SelectCourseIntent(course=None))
    open_course(window, CourseKey("Inf", "gr6", TERM))
    window.tk_root.update()
    assert window.current_plan.meta.name == "gr6" and window.active_course == informatics


def test_an_unknown_group_is_reported_never_a_similar_one(window, monkeypatch):
    shown: list[str] = []
    monkeypatch.setattr(_mixin_course_jump.messagebox, "showinfo", lambda title, text, **_: shown.append(text))
    open_course(window, CourseKey("Mat", "gr8", TERM))
    assert window.current_plan.meta.name == "gr6"
    assert shown and "keine Lerngruppe „gr8“" in shown[0]


def test_standalone_there_is_no_button_and_no_menu_entry(tmp_path):
    app, close = _window(tmp_path, None)
    try:
        assert not _buttons(app.tk_root, "Kursplan")
        assert app._course_jump_menu_items() == ()
        app._handle_intent(UiIntent.OPEN_IN_COURSE_PLANNER)  # does nothing, never raises
    finally:
        close()
