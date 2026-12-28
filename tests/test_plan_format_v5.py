"""Plandatei Format v5: keine Namen in der Datei, Namen aus dem Register, ein Notenbuch je Kurs.

Alle Namen sind erfunden.
"""

from __future__ import annotations

import json
from copy import deepcopy

import pytest
from bw_gui.files import FileParseError
from stammbuch.school_term import SchoolTerm

from kartograph.adapters.gui._mixin_save_errors import names_not_transferred_text
from kartograph.application.handlers._shared import _apply_plan_invariants
from kartograph.application.handlers.plan_handlers import handle_open_plan
from kartograph.application.app_state import AppState
from kartograph.core.domain.models_v4 import CourseBook
from kartograph.core.domain.plan_course import UNASSIGNED_COURSE, PlanCourse
from kartograph.core.domain.plan_names import MISSING_PERSON_NAME, plan_names
from kartograph.core.domain.register import GroupKind, PersonName, RegisterError
from kartograph.core.intents.plan_intents import OpenPlanIntent
from kartograph.core.usecases.register_usecases import add_person, create_group, delete_group, merge_group_edit
from kartograph.core.usecases.v4.grade_usecases import add_grade_column, record_grade
from kartograph.core.usecases.v4.participation_usecases import set_participation_rating
from kartograph.core.usecases.v4.student_usecases import delete_student, rename_student, set_nickname
from kartograph.infrastructure.repositories.plan_repository_factory import build_plan_repository
from kartograph.infrastructure.repositories.register_repository import register_path
from tests.conftest import make_old_plan, make_plan, make_student
from tests.test_app_controller import make_ctx

MATHS = PlanCourse("Mat", SchoolTerm.parse("26-2"))
COMPUTING = PlanCourse("Inf", SchoolTerm.parse("26-2"))
ANNA, BEN = PersonName("Annabella", "Quastenflosser", "Quasti"), PersonName("Benedikt", "Zwirbelbart")
DATE = "2026-09-01"


class _Folder:
    """Planordner mit einer Lerngruppe, zwei Personen, einem leeren Tisch und zwei Kursen."""

    def __init__(self, tmp_path) -> None:
        self.conflicts = []
        self.backups = tmp_path / "data" / "backups"
        self.plans = tmp_path / "plans"
        self.repo = self.program()
        self.registers = self.repo._names._registers
        group = self.registers.update(self.plans, lambda r: create_group(r, "gr6", GroupKind.CLASS))[1]
        self.group_id = group.group_id
        self.anna = self.registers.update(self.plans, lambda r: add_person(r, group.group_id, ANNA))[1]
        self.ben = self.registers.update(self.plans, lambda r: add_person(r, group.group_id, BEN))[1]
        plan = make_plan(students=[
            make_student(student_id=self.anna, first_name="Annabella", last_name="Quastenflosser", nickname="Quasti", x=1, y=0),
            make_student(student_id=self.ben, first_name="Benedikt", last_name="Zwirbelbart", x=2, y=0),
            make_student(first_name="", last_name="", x=3, y=0),
        ])
        plan.group_id = self.group_id
        plan.course_books = [CourseBook(MATHS, grade_level=6), CourseBook(COMPUTING)]
        plan = set_participation_rating(plan, MATHS, self.anna, DATE, "+")
        plan = set_participation_rating(plan, COMPUTING, self.anna, DATE, "-")
        plan, column = add_grade_column(plan, MATHS, "schriftlich", "Test 1")
        plan = record_grade(plan, MATHS, self.ben, column, 2.0)
        plan.documentation_of(MATHS).grade_columns[0].exam_id = "exam-1"
        self.path = self.plans / "gr6.json"
        self.repo.save_plan(plan, self.path)

    def program(self):
        """Ein eigenes Repository, wie es ein zweites Programm oder ein Neustart hätte."""
        def fail(error):
            raise error
        return build_plan_repository(self.backups, on_backup_error=fail, on_names_not_transferred=self.conflicts.append)

    def names(self):
        return dict(self.registers.load(self.plans).persons)


@pytest.fixture
def folder(tmp_path):
    return _Folder(tmp_path)


def _comparable(plan):
    """Planinhalt ohne den Speicherzeitpunkt."""
    clone = deepcopy(plan)
    clone.meta.last_modified = ""
    clone.format_version = 0
    return clone


def test_plan_file_and_backups_contain_no_names(folder):
    files = [folder.path, *folder.backups.rglob("*.json")]
    assert len(files) >= 2
    for file in files:
        text = file.read_text(encoding="utf-8")
        for part in ("Annabella", "Quastenflosser", "Quasti", "Benedikt", "Zwirbelbart", "first_name", '"name": "gr6"'):
            assert part not in text


def test_round_trip_restores_names_courses_and_exam_reference(folder):
    first = folder.repo.load_plan(folder.path)
    assert plan_names(first) == {folder.anna: ANNA, folder.ben: BEN}
    assert first.meta.name == "gr6"
    assert [(b.course, b.grade_level) for b in first.course_books] == [(MATHS, 6), (COMPUTING, None)]
    assert first.documentation_of(COMPUTING).session_for_date(DATE).entry_for(folder.anna).participation == "-"
    assert first.documentation_of(MATHS).grade_columns[0].exam_id == "exam-1"
    assert not first.classroom.student_at(3, 0).is_named()
    folder.repo.save_plan(first, folder.path)
    assert _comparable(folder.repo.load_plan(folder.path)) == _comparable(first)


def test_saving_without_name_changes_does_not_touch_the_register(folder):
    before = register_path(folder.plans).stat().st_mtime_ns
    plan = folder.program().open_plan(folder.path)
    folder.repo.open_plan(folder.path)
    folder.repo.save_plan(plan, folder.path)
    assert register_path(folder.plans).stat().st_mtime_ns == before


def test_edits_reach_the_register_and_keep_changes_made_elsewhere(folder):
    plan = folder.repo.open_plan(folder.path)
    renamed_elsewhere = PersonName("Bernhard", "Zwirbelbart")
    folder.registers.update(
        folder.plans, lambda r: merge_group_edit(r, folder.group_id, {folder.ben: BEN}, {folder.ben: renamed_elsewhere})
    )
    folder.repo.load_plan(folder.path)  # a refresh of the plan list must not move the reference point
    folder.repo.list_plans(folder.plans)
    folder.repo.save_plan(rename_student(plan, folder.anna, "Antonia", "Quastenflosser"), folder.path)
    names = folder.names()
    assert names[folder.anna].first_name == "Antonia"
    assert names[folder.ben] == renamed_elsewhere
    assert folder.conflicts == []


def test_undoing_a_saved_rename_restores_the_register(folder):
    original = folder.repo.open_plan(folder.path)
    folder.repo.save_plan(set_nickname(original, folder.anna, "Flosse"), folder.path)
    folder.repo.save_plan(original, folder.path)
    assert folder.names()[folder.anna] == ANNA


def test_two_different_renames_are_reported_once_and_the_register_wins(folder):
    plan = folder.repo.open_plan(folder.path)
    kept = PersonName("Bernhard", "Zwirbelbart")
    folder.registers.update(
        folder.plans, lambda r: merge_group_edit(r, folder.group_id, {folder.ben: BEN}, {folder.ben: kept})
    )
    edited = rename_student(plan, folder.ben, "Bela", "Zwirbelbart")
    folder.repo.save_plan(edited, folder.path)
    folder.repo.save_plan(edited, folder.path)
    assert folder.names()[folder.ben] == kept
    assert len(folder.conflicts) == 1
    assert "Bela" not in str(folder.conflicts[0])  # this text goes to the log
    text = names_not_transferred_text(folder.conflicts[0])
    assert "Bela Zwirbelbart" in text and "Bernhard Zwirbelbart" in text


def test_deleting_a_desk_removes_the_person_from_the_register(folder):
    plan = folder.repo.open_plan(folder.path)
    folder.repo.save_plan(delete_student(plan, folder.ben), folder.path)
    assert set(folder.names()) == {folder.anna}


def test_person_missing_in_the_register_keeps_desk_and_data(folder):
    folder.registers.update(folder.plans, lambda r: (delete_group(r, folder.group_id), None))
    plan = folder.repo.open_plan(folder.path)
    _apply_plan_invariants(plan)
    anna = plan.student_by_id(folder.anna)
    assert anna.last_name == MISSING_PERSON_NAME.last_name
    assert plan.documentation_of(MATHS).session_for_date(DATE).entry_for(folder.anna).participation == "+"
    assert plan.meta.name == "gr6"  # file name instead of the unknown group
    folder.repo.save_plan(plan, folder.path)
    assert folder.names() == {}
    assert folder.repo.load_plan(folder.path).student_by_id(folder.anna).last_name == MISSING_PERSON_NAME.last_name
    before = folder.path.read_bytes()
    with pytest.raises(RegisterError):
        folder.repo.save_plan(rename_student(plan, folder.anna, "Annabella", "Quastenflosser"), folder.path)
    assert folder.path.read_bytes() == before


def test_archived_plan_uses_the_register_of_its_plans_folder(folder):
    archived = folder.repo.archive_plan(folder.path)
    assert plan_names(folder.repo.load_plan(archived))[folder.anna] == ANNA
    assert [plan.meta.name for _p, plan in folder.repo.list_archived_plans(folder.plans)] == ["gr6"]


def test_damaged_register_is_an_error_and_not_a_plan_without_names(folder):
    register_path(folder.plans).write_text("{", encoding="utf-8")
    with pytest.raises(FileParseError):
        folder.repo.load_plan(folder.path)


@pytest.mark.parametrize("change", [
    lambda p: p.pop("group_id"),
    lambda p: p["course_books"][0].pop("subject"),
    lambda p: p["course_books"][0].update(term="irgendwann"),
    lambda p: p["course_books"][1].update(subject="Mat"),
    lambda p: p["course_books"][0].update(grade_level="sechs"),
])
def test_unclear_group_or_course_is_never_guessed(folder, change):
    payload = json.loads(folder.path.read_text(encoding="utf-8"))
    change(payload)
    folder.path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ValueError):
        folder.repo.load_plan(folder.path)


def test_a_book_without_course_cannot_be_saved_as_v5(folder):
    plan = folder.repo.open_plan(folder.path)
    plan.course_books.append(CourseBook(UNASSIGNED_COURSE))
    before = folder.path.read_bytes()
    with pytest.raises(ValueError):
        folder.repo.save_plan(rename_student(plan, folder.anna, "Antonia", "Q"), folder.path)
    assert folder.path.read_bytes() == before
    assert folder.names()[folder.anna] == ANNA


def test_plans_without_group_stay_in_v4(folder):
    path = folder.plans / "alt.json"
    folder.repo.save_plan(make_old_plan(students=[make_student(first_name="Clara", last_name="C")]), path)
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["format_version"] == 4
    assert "documentation" in payload and "group_id" not in payload


def test_reopening_after_a_rename_elsewhere_drops_the_undo_history(folder):
    ctx = make_ctx()
    ctx.plan_repository = folder.repo
    state = handle_open_plan(OpenPlanIntent(plan_path=folder.path), AppState(), ctx)
    ctx.history.record(delete_student(state.current_plan, folder.ben))
    ctx.history.record(state.current_plan)
    assert handle_open_plan(OpenPlanIntent(plan_path=folder.path), state, ctx).can_undo
    other = PersonName("Bernhard", "Zwirbelbart")
    folder.registers.update(
        folder.plans, lambda r: merge_group_edit(r, folder.group_id, {folder.ben: BEN}, {folder.ben: other})
    )
    assert not handle_open_plan(OpenPlanIntent(plan_path=folder.path), state, ctx).can_undo
