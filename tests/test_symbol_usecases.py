"""Tests für v4 symbol_usecases."""

from stammbuch.school_term import SchoolTerm

from kartograph.core.domain.student_id import StudentId
from kartograph.core.domain.plan_course import PlanCourse
from kartograph.core.usecases.course_usecases import add_course, remove_course
from kartograph.core.usecases.v4.symbol_usecases import (
    desk_symbols_by_student,
    record_symbol,
    summarize_latest_symbols_by_student,
    toggle_diagnostic_symbol,
)
from tests.conftest import COURSE, make_plan, make_student


DATE = "2025-09-01"
DATE2 = "2025-09-05"
SYM = "Beteiligung"


class TestToggleDiagnosticSymbol:
    def test_first_toggle_sets_1(self, anna_id, plan_with_anna):
        result = toggle_diagnostic_symbol(plan_with_anna, COURSE, anna_id, DATE, "Laptop")
        s = result.student_by_id(anna_id)
        assert s.diagnostic.symbols.get("Laptop") == 1

    def test_cycles_1_2_3_then_removes(self, anna_id, plan_with_anna):
        plan = plan_with_anna
        for expected in [1, 2, 3]:
            plan = toggle_diagnostic_symbol(plan, COURSE, anna_id, DATE, "Laptop")
            assert plan.student_by_id(anna_id).diagnostic.symbols.get("Laptop") == expected
        plan = toggle_diagnostic_symbol(plan, COURSE, anna_id, DATE, "Laptop")
        assert "Laptop" not in plan.student_by_id(anna_id).diagnostic.symbols

    def test_no_effect_for_unknown_student(self, plan):
        result = toggle_diagnostic_symbol(plan, COURSE, StudentId.new(), DATE, "Laptop")
        assert result.classroom.students == []


class TestRecordSymbol:
    def test_sets_symbol_in_session(self, anna_id, plan_with_anna):
        result = record_symbol(plan_with_anna, COURSE, anna_id, DATE, SYM, 2)
        session = result.documentation_of(COURSE).session_for_date(DATE)
        assert session is not None
        assert session.entries[anna_id].symbols[SYM] == 2

    def test_creates_session_if_missing(self, anna_id, plan_with_anna):
        result = record_symbol(plan_with_anna, COURSE, anna_id, DATE, SYM, 1)
        assert result.documentation_of(COURSE).session_for_date(DATE) is not None

    def test_strength_0_removes_entry(self, anna_id, plan_with_anna):
        r1 = record_symbol(plan_with_anna, COURSE, anna_id, DATE, SYM, 2)
        r2 = record_symbol(r1, COURSE, anna_id, DATE, SYM, 0)
        session = r2.documentation_of(COURSE).session_for_date(DATE)
        assert anna_id not in session.entries

    def test_clamps_strength_above_3(self, anna_id, plan_with_anna):
        result = record_symbol(plan_with_anna, COURSE, anna_id, DATE, SYM, 99)
        assert result.documentation_of(COURSE).sessions[0].entries[anna_id].symbols[SYM] == 3

    def test_no_effect_for_unnamed_student(self):
        sid = StudentId.new()
        plan = make_plan(students=[make_student(first_name="", last_name="", student_id=sid)])
        result = record_symbol(plan, COURSE, sid, DATE, SYM, 2)
        session = result.documentation_of(COURSE).session_for_date(DATE)
        assert sid not in (session.entries if session else {})


class TestSummarizeLatestSymbolsByStudent:
    def test_newest_day_wins_per_symbol_and_student(self):
        sid_a, sid_b = StudentId.new(), StudentId.new()
        plan = make_plan(students=[make_student(student_id=sid_a, x=0), make_student(student_id=sid_b, x=1)])
        plan = record_symbol(plan, COURSE, sid_a, DATE2, SYM, 3)
        plan = record_symbol(plan, COURSE, sid_a, DATE, SYM, 1)
        plan = record_symbol(plan, COURSE, sid_b, DATE, "Anderes", 2)
        assert summarize_latest_symbols_by_student(plan, COURSE) == {sid_a: {SYM: 3}, sid_b: {"Anderes": 2}}

    def test_student_without_symbols_missing_from_result(self, anna_id, plan_with_anna):
        assert anna_id not in summarize_latest_symbols_by_student(plan_with_anna, COURSE)


class TestDeskSymbols:
    """Was am Tisch steht, gilt für die ganze Lerngruppe, nicht für einen Kurs."""

    MATHS, INFORMATICS = (PlanCourse(short, SchoolTerm.parse("26-2")) for short in ("Mat", "Inf"))

    def _two_courses(self, plan):
        return add_course(add_course(plan, self.MATHS, 6), self.INFORMATICS, 6)

    def test_newest_entry_of_any_course_counts(self, anna_id, plan_with_anna):
        plan = record_symbol(self._two_courses(plan_with_anna), self.MATHS, anna_id, DATE, SYM, 1)
        plan = record_symbol(plan, self.INFORMATICS, anna_id, DATE2, SYM, 3)
        assert desk_symbols_by_student(plan) == {anna_id: {SYM: 3}}

    def test_same_day_in_two_courses_follows_the_profile(self, anna_id, plan_with_anna):
        plan = toggle_diagnostic_symbol(self._two_courses(plan_with_anna), self.MATHS, anna_id, DATE, SYM)
        plan = toggle_diagnostic_symbol(plan, self.INFORMATICS, anna_id, DATE, SYM)
        expected = plan.student_by_id(anna_id).diagnostic.symbols[SYM]
        assert expected != 1
        assert desk_symbols_by_student(plan) == {anna_id: {SYM: expected}}

    def test_symbol_survives_the_course_it_was_entered_in(self, anna_id, plan_with_anna):
        plan = toggle_diagnostic_symbol(self._two_courses(plan_with_anna), self.MATHS, anna_id, DATE, SYM)
        plan = record_symbol(remove_course(plan, self.MATHS), self.INFORMATICS, anna_id, DATE2, "Anderes", 2)
        assert desk_symbols_by_student(plan) == {anna_id: {SYM: 1, "Anderes": 2}}
