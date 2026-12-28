"""Notenbücher je Kurs: Kurse derselben Lerngruppe mischen sich nie, ohne Kurs wird nichts geschrieben."""

from __future__ import annotations

import dataclasses

import pytest
from stammbuch.school_term import SchoolTerm

from kartograph.application.handlers._shared import NO_COURSE_MESSAGE
from kartograph.application.handlers.edit_handlers import handle_undo
from kartograph.application.handlers.grade_handlers import handle_add_grade_column
from kartograph.application.handlers.participation_handlers import handle_set_participation_rating
from kartograph.application.handlers.plan_handlers import handle_open_plan
from kartograph.application.handlers.student_handlers import handle_create_student
from kartograph.application.plan_derived_data import PlanDerivedData
from kartograph.core.domain.models_v4 import CourseBook
from kartograph.core.domain.plan_course import UNASSIGNED_COURSE, PlanCourse
from kartograph.core.intents.edit_intents import UndoIntent
from kartograph.core.intents.grade_intents import AddGradeColumnIntent
from kartograph.core.intents.participation_intents import SetParticipationRatingIntent
from kartograph.core.intents.plan_intents import OpenPlanIntent
from kartograph.core.intents.student_intents import CreateStudentIntent
from kartograph.core.usecases.v4.grade_usecases import add_grade_column, record_grade
from kartograph.core.usecases.v4.participation_usecases import set_participation_rating
from kartograph.core.usecases.v4.student_usecases import delete_student, drop_unnamed_desk_data, has_person_data
from tests.conftest import make_plan, make_student
from tests.test_app_controller import PLANS_DIR, make_ctx, make_state_with_plan

DATE = "2026-09-01"
PATH = PLANS_DIR / "gr6.json"
MATHS = PlanCourse("Mat", SchoolTerm.parse("26-2"))
COMPUTING = PlanCourse("Inf", SchoolTerm.parse("26-2"))


@pytest.fixture
def plan_and_student():
    """Plan mit Notenbüchern für Mathe und Informatik und einer benannten Person."""
    student = make_student(first_name="Anna", last_name="A")
    plan = make_plan(students=[student])
    plan.course_books = [CourseBook(MATHS), CourseBook(COMPUTING)]
    return plan, student.student_id


def _with_data_in_both(plan, student_id):
    """Mitarbeit am selben Tag in beiden Kursen, dazu eine Note in Informatik."""
    plan = set_participation_rating(plan, MATHS, student_id, DATE, "+")
    plan = set_participation_rating(plan, COMPUTING, student_id, DATE, "-")
    plan, column_id = add_grade_column(plan, COMPUTING, "schriftlich", "Test")
    return record_grade(plan, COMPUTING, student_id, column_id, 2.0)


def test_course_key_needs_the_group_name_and_an_assigned_course():
    assert str(MATHS.key("gr6")) == "Mat gr6 26-2"
    assert MATHS.label() == "Mat 26-2"
    assert UNASSIGNED_COURSE.label() == ""
    with pytest.raises(ValueError):
        UNASSIGNED_COURSE.key("gr6")


def test_two_courses_on_the_same_day_stay_separate(plan_and_student):
    plan, student_id = plan_and_student
    plan = _with_data_in_both(plan, student_id)
    ratings = [
        plan.documentation_of(course).session_for_date(DATE).entry_for(student_id).participation
        for course in (MATHS, COMPUTING)
    ]
    assert ratings == ["+", "-"]
    assert plan.documentation_of(MATHS).grade_columns == []


def test_unknown_course_is_an_error_and_never_another_book(plan_and_student):
    plan, student_id = plan_and_student
    other_term = PlanCourse("Mat", SchoolTerm.parse("27-1"))
    with pytest.raises(KeyError):
        plan.documentation_or_empty(other_term)
    with pytest.raises(KeyError):
        set_participation_rating(plan, other_term, student_id, DATE, "+")


def test_deleting_a_person_clears_every_course(plan_and_student):
    plan, student_id = plan_and_student
    plan = delete_student(_with_data_in_both(plan, student_id), student_id)
    for book in plan.course_books:
        assert all(student_id not in session.entries for session in book.documentation.sessions)
        assert student_id not in book.documentation.grades


def test_person_data_is_found_and_dropped_in_every_course(plan_and_student):
    plan, student_id = plan_and_student
    plan = _with_data_in_both(plan, student_id)
    plan.course_books.reverse()  # the result must not depend on which course comes first
    student = plan.classroom.student_by_id(student_id)
    assert has_person_data(plan, student)
    student.first_name_official = student.last_name = ""
    drop_unnamed_desk_data(plan)
    assert not has_person_data(plan, student)


def test_without_course_nothing_is_written_and_the_reason_is_shown(plan_and_student):
    plan, student_id = plan_and_student
    ctx = make_ctx({PATH: plan})
    state = dataclasses.replace(make_state_with_plan(plan, PATH), active_course=None)
    for handler, intent in (
        (handle_set_participation_rating, SetParticipationRatingIntent(student_id=student_id, date=DATE, rating="+")),
        (handle_add_grade_column, AddGradeColumnIntent(category="schriftlich", title="Test")),
    ):
        after = handler(intent, state, ctx)
        assert after.current_plan is plan
        assert after.status_message == NO_COURSE_MESSAGE


def test_without_course_the_derived_grades_and_symbols_are_empty(plan_and_student):
    plan, student_id = plan_and_student
    plan = _with_data_in_both(plan, student_id)
    assert not any(PlanDerivedData(plan, None).grade_display.values())
    assert PlanDerivedData(plan, COMPUTING).grade_display[student_id]


@pytest.mark.parametrize(("courses", "expected"), [((UNASSIGNED_COURSE,), UNASSIGNED_COURSE), ((MATHS,), None)])
def test_opening_selects_only_the_book_of_an_old_plan(courses, expected):
    plan = make_plan()
    plan.course_books = [CourseBook(course) for course in courses]
    state = handle_open_plan(OpenPlanIntent(plan_path=PATH), make_state_with_plan(), make_ctx({PATH: plan}))
    assert state.active_course == expected


def test_a_course_missing_after_undo_is_no_longer_selected(plan_and_student):
    plan, _student_id = plan_and_student
    before = dataclasses.replace(plan, course_books=[CourseBook(COMPUTING)])
    ctx = make_ctx({PATH: before})
    ctx.history.reset(before, PATH)
    ctx.history.record(plan)
    state = dataclasses.replace(make_state_with_plan(plan, PATH), active_course=MATHS)
    assert handle_undo(UndoIntent(), state, ctx).active_course is None


def test_seating_changes_keep_the_selected_course(plan_and_student):
    plan, _student_id = plan_and_student
    state = dataclasses.replace(make_state_with_plan(plan, PATH), active_course=MATHS)
    assert handle_create_student(CreateStudentIntent(x=3, y=3), state, make_ctx({PATH: plan})).active_course == MATHS
