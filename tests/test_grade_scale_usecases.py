"""Tests für v4 grade_scale_usecases (Skalenwechsel inkl. Umrechnung)."""

from kartograph.core.domain.grade_scale import SCALE_POINTS_0_15, SCALE_SCHOOL_1_6
from kartograph.core.domain.student_id import StudentId
from kartograph.core.usecases.v4.grade_scale_usecases import count_grades, set_grade_scale
from kartograph.core.usecases.v4.grade_usecases import add_grade_column, record_grade
from tests.conftest import COURSE, make_plan, make_student


def _with_columns(plan, count):
    columns = []
    for index in range(count):
        plan, column = add_grade_column(plan, COURSE, "schriftlich", f"Arbeit {index}")
        columns.append(column)
    return (plan, *columns)


def _plan_with_grades():
    sid = StudentId.new()
    plan = make_plan(students=[make_student(student_id=sid)])
    plan, *cols = _with_columns(plan, 3)
    plan = record_grade(plan, COURSE, sid, cols[0], 3.2)
    plan = record_grade(plan, COURSE, sid, cols[1], 3.15)
    plan = record_grade(plan, COURSE, sid, cols[2], 2.5)
    return plan, sid, cols


def _values(plan, sid, cols):
    return [plan.documentation_of(COURSE).grade_of(sid, col) for col in cols]


def test_count_grades_over_all_sessions():
    plan, _, _ = _plan_with_grades()
    assert count_grades(plan, COURSE) == 3
    assert count_grades(make_plan(), COURSE) == 0


def test_switch_to_points_converts_every_session():
    plan, sid, col = _plan_with_grades()
    result = set_grade_scale(plan, COURSE, SCALE_POINTS_0_15)
    assert result.documentation_of(COURSE).grade_scale == SCALE_POINTS_0_15
    assert _values(result, sid, col) == [7.0, 7.5, 9.5]
    assert _values(plan, sid, col) == [3.2, 3.15, 2.5]  # Original unverändert


def test_switch_back_to_school_grades():
    plan, sid, col = _plan_with_grades()
    back = set_grade_scale(set_grade_scale(plan, COURSE, SCALE_POINTS_0_15), COURSE, SCALE_SCHOOL_1_6)
    assert back.documentation_of(COURSE).grade_scale == SCALE_SCHOOL_1_6
    assert _values(back, sid, col) == [3.3, 3.15, 2.5]


def test_same_scale_is_noop():
    plan, sid, col = _plan_with_grades()
    result = set_grade_scale(plan, COURSE, SCALE_SCHOOL_1_6)
    assert _values(result, sid, col) == [3.2, 3.15, 2.5]
