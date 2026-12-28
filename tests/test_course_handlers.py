"""Kurse anlegen, wählen, entfernen; Undo zeigt den Kurs, den es betrifft."""

from __future__ import annotations

import dataclasses

import pytest
from stammbuch.school_term import SchoolTerm

from kartograph.application.handlers.course_handlers import (
    handle_add_course,
    handle_remove_course,
    handle_select_course,
)
from kartograph.application.handlers.edit_handlers import handle_redo, handle_undo
from kartograph.application.handlers.participation_handlers import handle_set_participation_rating
from kartograph.application.handlers.plan_handlers import handle_open_plan
from kartograph.core.domain.models_v4 import CourseBook
from kartograph.core.domain.plan_course import PlanCourse
from kartograph.core.intents.course_intents import AddCourseIntent, RemoveCourseIntent, SelectCourseIntent
from kartograph.core.intents.edit_intents import RedoIntent, UndoIntent
from kartograph.core.intents.participation_intents import SetParticipationRatingIntent
from kartograph.core.intents.plan_intents import OpenPlanIntent
from kartograph.core.usecases.course_usecases import add_course, sorted_courses
from kartograph.core.usecases.v4.grade_scale_usecases import set_grade_scale
from kartograph.core.usecases.v4.grade_usecases import add_grade_column, record_grade
from tests.conftest import make_old_plan, make_plan, make_student
from tests.test_app_controller import PLANS_DIR, make_ctx, make_state_with_plan

PATH = PLANS_DIR / "gr6.json"
DATE = "2026-09-01"


def _course(subject, term):
    return PlanCourse(subject, SchoolTerm.parse(term))


MATHS, COMPUTING, LATER = _course("Mat", "26-2"), _course("Inf", "26-2"), _course("Mat", "27-1")


@pytest.fixture
def opened():
    """Zustand mit Mathe- und Informatikkurs, Mathe gewählt."""
    plan = make_plan(students=[make_student()])
    plan.group_id, plan.course_books = "g1", [CourseBook(MATHS, grade_level=6), CourseBook(COMPUTING)]
    ctx = make_ctx({PATH: plan})
    ctx.history.reset(plan, PATH)
    return ctx, dataclasses.replace(make_state_with_plan(plan, PATH), active_course=MATHS), plan.classroom.students[0].student_id


def test_new_course_is_selected_and_undoable(opened):
    ctx, state, _ = opened
    state = handle_add_course(AddCourseIntent(course=LATER, grade_level=6), state, ctx)
    assert state.active_course == LATER
    assert state.current_plan.course_books[-1].grade_level == 6
    state = handle_undo(UndoIntent(), state, ctx)
    assert not state.current_plan.has_course(LATER) and state.active_course is None


def test_same_course_twice_and_plans_without_group_are_refused(opened):
    ctx, state, _ = opened
    after = handle_add_course(AddCourseIntent(course=MATHS, grade_level=6), state, ctx)
    assert after.current_plan is state.current_plan and "gibt es schon" in after.status_message
    old = make_state_with_plan(make_old_plan(), PATH)
    assert "Lerngruppe" in handle_add_course(AddCourseIntent(course=MATHS, grade_level=6), old, ctx).status_message


def test_template_copies_the_structure_but_never_grades_or_exam_references(opened):
    _ctx, state, student_id = opened
    plan, column = add_grade_column(state.current_plan, MATHS, "schriftlich", "Arbeit 1")
    plan = set_grade_scale(record_grade(plan, MATHS, student_id, column, 2.0), MATHS, "punktnoten_0_15")
    plan.documentation_of(MATHS).grade_columns[0].exam_id = "exam-1"
    copy = add_course(plan, LATER, 6, template=MATHS).documentation_of(LATER)
    assert [(c.title, c.exam_id) for c in copy.grade_columns] == [("Arbeit 1", "")]
    assert copy.grade_scale == "punktnoten_0_15"
    assert copy.grades == {} and copy.sessions == []


def test_selecting_a_course_resets_date_and_column(opened):
    ctx, state, _ = opened
    state = dataclasses.replace(state, doc_selected_date=DATE, doc_selected_column_id="c1")
    after = handle_select_course(SelectCourseIntent(COMPUTING), state, ctx)
    assert (after.active_course, after.doc_selected_date, after.doc_selected_column_id) == (COMPUTING, None, None)
    assert handle_select_course(SelectCourseIntent(None), after, ctx).active_course is None
    assert handle_select_course(SelectCourseIntent(LATER), after, ctx).active_course == COMPUTING


def test_undo_in_another_course_switches_there_and_says_so(opened):
    ctx, state, student_id = opened
    state = handle_set_participation_rating(
        SetParticipationRatingIntent(student_id=student_id, date=DATE, rating="+"), state, ctx
    )
    state = handle_select_course(SelectCourseIntent(COMPUTING), state, ctx)
    undone = handle_undo(UndoIntent(), state, ctx)
    assert undone.active_course == MATHS and "Mat 26-2" in undone.status_message
    redone = handle_redo(RedoIntent(), handle_select_course(SelectCourseIntent(None), undone, ctx), ctx)
    assert redone.active_course == MATHS


def test_removing_the_selected_course_deselects_it_and_undo_shows_it_again(opened):
    ctx, state, _ = opened
    state = handle_remove_course(RemoveCourseIntent(MATHS), state, ctx)
    assert state.active_course is None and not state.current_plan.has_course(MATHS)
    assert handle_undo(UndoIntent(), state, ctx).active_course == MATHS


def test_opening_with_a_course_selects_it(opened):
    ctx, state, _ = opened
    assert handle_open_plan(OpenPlanIntent(PATH, COMPUTING), state, ctx).active_course == COMPUTING
    assert handle_open_plan(OpenPlanIntent(PATH, LATER), state, ctx).active_course is None


def test_courses_are_listed_newest_term_first(opened):
    _ctx, state, _ = opened
    assert sorted_courses(add_course(state.current_plan, LATER, 6)) == [LATER, COMPUTING, MATHS]
    assert sorted_courses(make_old_plan()) == []
