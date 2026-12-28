"""Übernahme alter Pläne: Personen zuordnen, Widersprüche finden, zusammenführen (erfundene Namen)."""

from __future__ import annotations

from types import MappingProxyType

import pytest
from stammbuch.school_term import SchoolTerm

from kartograph.core.domain.models_v4 import NoteColumn, PaletteEntry
from kartograph.core.domain.plan_course import UNASSIGNED_COURSE, PlanCourse
from kartograph.core.domain.plan_names import plan_names
from kartograph.core.domain.register import GroupKind, LearningGroup, PersonName, Register
from kartograph.core.domain.student_id import StudentId
from kartograph.core.usecases.takeover_conflicts import KEEP, TAKE, find_conflicts
from kartograph.core.usecases.takeover_matching import assignment_problem, match_persons
from kartograph.core.usecases.takeover_merge import as_group_plan, merge_plans, with_person_ids
from kartograph.core.usecases.v4.symbol_usecases import record_symbol
from tests.conftest import make_old_plan, make_student

MATHS, INFORMATICS = (PlanCourse(short, SchoolTerm.parse("26-2")) for short in ("Mat", "Inf"))
PALETTE = [("1", "gelb", "Gelb", "#ff0"), ("2", "rot", "Rot", "#f00"), ("3", "blau", "Blau", "#00f")]


def _id(letter: str) -> StudentId:
    return StudentId(letter * 32)


def _register(persons: dict, **groups) -> Register:
    entries = tuple(LearningGroup(name, name, GroupKind.CLASS, tuple(ids)) for name, ids in groups.items())
    return Register(MappingProxyType(persons), entries)


class TestMatchPersons:
    REGISTER = _register(
        {
            _id("a"): PersonName("Annabella", "Quastenflosser"), _id("b"): PersonName("Benno", "Müller"),
            _id("c"): PersonName("Benno", "Mueller"), _id("d"): PersonName("Cora"),
        },
        gr6=[_id("a"), _id("b")], gr7=[_id("c"), _id("d")],
    )

    def _match(self, *students, group="gr6"):
        plan = make_old_plan(students=list(students))
        return match_persons(plan, self.REGISTER, self.REGISTER.group_by_id(group))

    def test_unique_name_is_suggested(self):
        (match,) = self._match(make_student(first_name="annabella", last_name="Quastenflosser"))
        assert (match.suggestion, match.is_clear) == (_id("a"), True)

    def test_namesake_in_the_group_wins_over_other_groups_but_both_are_offered(self):
        (match,) = self._match(make_student(first_name="Benno", last_name="Müller"))
        assert match.suggestion == _id("b") and match.candidates == (_id("b"), _id("c"))

    def test_same_name_twice_without_group_needs_a_choice(self):
        (match,) = self._match(make_student(first_name="Benno", last_name="Müller"), group="none")
        assert (match.suggestion, match.is_clear) == (None, False)

    def test_two_persons_of_the_plan_with_one_name_need_a_choice(self):
        twins = [make_student(first_name="Annabella", last_name="Quastenflosser", x=x) for x in (0, 1)]
        assert [m.is_clear for m in self._match(*twins)] == [False, False]

    def test_partial_name_is_offered_but_never_assumed(self):
        (match,) = self._match(make_student(first_name="Cora", last_name="Zander"))
        assert match.candidates == (_id("d"),) and not match.is_clear

    def test_unknown_name_is_a_new_person(self):
        (match,) = self._match(make_student(first_name="Dörte", last_name="Neu"))
        assert match.candidates == () and match.suggestion is None and match.is_clear

    def test_duplicated_plan_is_recognised_by_id_unless_the_name_differs(self):
        same = make_student(first_name="Annabella", last_name="Quastenflosser", student_id=_id("a"))
        other = make_student(first_name="Emil", last_name="Neu", student_id=_id("b"), x=1)
        first, second = self._match(same, other)
        assert (first.suggestion, first.is_clear) == (_id("a"), True)
        assert (second.suggestion, second.is_clear) == (None, False)

    def test_one_register_person_cannot_be_used_twice(self):
        names = self.REGISTER.persons
        assert "Annabella" in assignment_problem({_id("x"): _id("a"), _id("y"): _id("a")}, names)
        assert assignment_problem({_id("x"): _id("a"), _id("y"): None, _id("z"): None}, names) == ""


def _old_plan(*students, **changes):
    plan = make_old_plan(students=list(students))
    for name, value in changes.items():
        setattr(plan, name, value)
    return plan


def test_ids_change_everywhere_and_names_come_from_the_register():
    old = _id("e")
    plan = _old_plan(make_student(first_name="Anna", last_name="Q", student_id=old))
    plan = record_symbol(plan, UNASSIGNED_COURSE, old, "2026-09-01", "Laptop", 2)
    plan.documentation_of(UNASSIGNED_COURSE).grades[old] = {"k1": 2.0}
    names = {_id("a"): PersonName("Annabella", "Quastenflosser")}
    result = as_group_plan(with_person_ids(plan, {old: _id("a")}, names), MATHS, 6)
    book = result.course_books[0]
    assert plan_names(result) == names
    assert book.course == MATHS and book.grade_level == 6
    assert book.documentation.grades == {_id("a"): {"k1": 2.0}}
    assert list(book.documentation.sessions[0].entries) == [_id("a")]
    assert plan.student_by_id(old) is not None  # the source stays untouched


def test_new_person_never_takes_over_a_foreign_id():
    taken = _id("a")
    plan = _old_plan(make_student(first_name="Emil", last_name="Neu", student_id=taken))
    result = with_person_ids(plan, {taken: None}, {taken: PersonName("Annabella", "Quastenflosser")})
    (student,) = result.classroom.students
    assert student.student_id != taken and student.first_name == "Emil"


@pytest.fixture
def pair():
    """Matheplan der Lerngruppe und Informatikplan: Anna in beiden, Benno nur Mathe, Cora nur Informatik."""
    anna, benno, cora = _id("a"), _id("b"), _id("c")
    maths = _old_plan(
        make_student(first_name="Anna", last_name="Q", student_id=anna, x=1, y=1),
        make_student(first_name="Benno", last_name="M", student_id=benno, x=2, y=1),
        make_student(first_name="", last_name="", x=3, y=1),
    )
    informatics = _old_plan(
        make_student(first_name="Anna", last_name="Q", student_id=anna, x=5, y=5),
        make_student(first_name="Cora", last_name="Z", student_id=cora, x=6, y=5),
    )
    return as_group_plan(maths, MATHS, 6), as_group_plan(informatics, INFORMATICS, 6)


def test_keeping_the_seating_adds_the_course_and_seats_everybody(pair):
    target, incoming = pair
    merged = merge_plans(target, incoming, {}, use_incoming_seats=False)
    assert [book.course for book in merged.course_books] == [MATHS, INFORMATICS]
    assert merged.student_at(1, 1).first_name == "Anna" and merged.student_at(2, 1).first_name == "Benno"
    assert merged.student_at(3, 1) is not None  # the empty desk stays
    cora = merged.student_by_id(_id("c"))
    assert cora.seat.y > 1
    (snapshot,) = merged.snapshots
    assert "Inf 26-2" in snapshot.name and (snapshot.seats[_id("a")].x, snapshot.seats[_id("a")].y) == (5, 5)
    places = [(s.seat.x, s.seat.y) for s in merged.classroom.students]
    assert len(places) == len(set(places))


def test_taking_the_other_seating_keeps_the_first_as_snapshot(pair):
    target, incoming = pair
    merged = merge_plans(target, incoming, {}, use_incoming_seats=True)
    assert merged.student_at(5, 5).first_name == "Anna" and merged.student_at(6, 5).first_name == "Cora"
    assert merged.student_by_id(_id("b")).seat.y > 5
    assert all(s.is_named() for s in merged.classroom.students)
    (snapshot,) = merged.snapshots
    assert snapshot.seats[_id("b")].x == 2


def test_same_course_twice_is_refused(pair):
    target, _incoming = pair
    with pytest.raises(ValueError, match="Mat 26-2"):
        merge_plans(target, target, {}, use_incoming_seats=False)


def test_compatible_data_merges_without_questions(pair):
    target, incoming = pair
    ours, theirs = (plan.student_by_id(_id("a")).diagnostic for plan in pair)
    ours.notes, theirs.notes = ["sitzt vorn"], ["sitzt vorn", "braucht Tablet"]
    ours.symbols, theirs.symbols = {"Laptop": 2}, {"Laptop": 2, "Brille": 1}
    ours.color_tags, theirs.color_tags = ["gelb"], ["rot"]
    target.color_palette, incoming.color_palette = {"gelb": PaletteEntry("Förderung")}, {"rot": PaletteEntry("Chor")}
    target.note_columns = [NoteColumn("11111111", "Eltern", "text")]
    incoming.note_columns = [NoteColumn("22222222", "eltern ", "text"), NoteColumn("33333333", "Eltern", "number")]
    theirs.note_values = {"22222222": "Mail", "33333333": "4"}
    assert find_conflicts(target, incoming, PALETTE) == []
    merged = merge_plans(target, incoming, {}, use_incoming_seats=False)
    result = merged.student_by_id(_id("a")).diagnostic
    assert result.notes == ["sitzt vorn", "braucht Tablet"]
    assert result.symbols == {"Laptop": 2, "Brille": 1} and result.color_tags == ["gelb", "rot"]
    assert merged.color_palette == {"gelb": PaletteEntry("Förderung"), "rot": PaletteEntry("Chor")}
    assert [c.title for c in merged.note_columns] == ["Eltern", "Eltern"]
    assert result.note_values == {"11111111": "Mail", "33333333": "4"}


@pytest.fixture
def clash(pair):
    """Widersprüche in Farbe, Symbolstärke, Notizwert und Abwesenheit derselben Person."""
    target, incoming = pair
    ours, theirs = (plan.student_by_id(_id("a")) for plan in pair)
    ours.diagnostic.symbols, theirs.diagnostic.symbols = {"Laptop": 1}, {"Laptop": 3}
    ours.diagnostic.color_tags, theirs.diagnostic.color_tags = ["gelb"], ["gelb"]
    target.color_palette, incoming.color_palette = {"gelb": PaletteEntry("Förderung")}, {"gelb": PaletteEntry("Chor")}
    target.note_columns = [NoteColumn("11111111", "Eltern", "text")]
    incoming.note_columns = [NoteColumn("22222222", "Eltern", "text")]
    ours.diagnostic.note_values, theirs.diagnostic.note_values = {"11111111": "Mail"}, {"22222222": "Telefon"}
    theirs.permanently_absent = True
    return target, incoming


def test_every_contradiction_is_asked_and_never_guessed(clash):
    target, incoming = clash
    conflicts = find_conflicts(target, incoming, PALETTE)
    assert [c.key[0] for c in conflicts] == ["color", "symbol", "note", "absent"]
    assert conflicts[0].options[0][0] == "recolor:rot"
    answers = {c.key: KEEP for c in conflicts}
    for missing in answers:
        with pytest.raises(KeyError):
            merge_plans(target, incoming, {k: v for k, v in answers.items() if k != missing}, use_incoming_seats=False)


@pytest.mark.parametrize(
    ("answer", "symbol", "note", "absent", "meaning"),
    [(KEEP, 1, "Mail", False, "Förderung"), (TAKE, 3, "Telefon", True, "Chor")],
)
def test_answers_decide_the_result(clash, answer, symbol, note, absent, meaning):
    target, incoming = clash
    answers = {c.key: answer for c in find_conflicts(target, incoming, PALETTE)}
    merged = merge_plans(target, incoming, answers, use_incoming_seats=False)
    anna = merged.student_by_id(_id("a"))
    assert (anna.diagnostic.symbols["Laptop"], anna.diagnostic.note_values["11111111"]) == (symbol, note)
    assert anna.permanently_absent is absent and merged.color_palette["gelb"].meaning == meaning


def test_recoloring_keeps_both_meanings(clash):
    target, incoming = clash
    answers = {c.key: c.options[0][0] for c in find_conflicts(target, incoming, PALETTE)}
    merged = merge_plans(target, incoming, answers, use_incoming_seats=False)
    assert merged.student_by_id(_id("a")).diagnostic.color_tags == ["gelb", "rot"]
    assert {key: entry.meaning for key, entry in merged.color_palette.items()} == {"gelb": "Förderung", "rot": "Chor"}


def test_colour_without_meaning_does_not_get_one_silently(pair):
    target, incoming = pair
    target.color_palette = {"gelb": PaletteEntry("Förderung")}
    incoming.student_by_id(_id("c")).diagnostic.color_tags = ["gelb"]
    (conflict,) = find_conflicts(target, incoming, PALETTE)
    assert "ohne Bedeutung" in conflict.question
