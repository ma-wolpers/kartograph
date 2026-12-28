"""Lerngruppe und Plandatei bleiben zusammen: anlegen, umbenennen, duplizieren, löschen, Undo.

Alle Namen sind erfunden.
"""

from __future__ import annotations

import pytest
from stammbuch.school_term import SchoolTerm

from kartograph.application.app_state import AppState
from kartograph.application.handlers.edit_handlers import handle_redo, handle_undo
from kartograph.application.handlers.plan_handlers import (
    handle_create_plan,
    handle_delete_plan,
    handle_duplicate_plan,
    handle_rename_plan,
)
from kartograph.core.domain.plan_course import PlanCourse
from kartograph.core.domain.plan_names import plan_names
from kartograph.core.domain.register import GroupKind, PersonName, RegisterError
from kartograph.core.intents.edit_intents import RedoIntent, UndoIntent
from kartograph.core.intents.plan_intents import (
    CreatePlanIntent,
    DeletePlanIntent,
    DuplicatePlanIntent,
    RenamePlanIntent,
)
from kartograph.core.usecases.course_usecases import add_course
from kartograph.core.usecases.member_usecases import add_members, remove_unseated_members, seat_members
from kartograph.core.usecases.register_usecases import add_person, create_group
from kartograph.core.usecases.v4.student_usecases import create_student, rename_student
from tests.conftest import make_plan, make_plan_repository
from tests.test_app_controller import make_ctx

MATHS = PlanCourse("Mat", SchoolTerm.parse("26-2"))


class _Program:
    """Repository, Planordner und Handler-Kontext wie im laufenden Programm."""

    def __init__(self, tmp_path) -> None:
        self.plans = tmp_path / "plans"
        self.repo = make_plan_repository(tmp_path / "backups")
        self.ctx = make_ctx()
        self.ctx.plan_repository, self.ctx.default_plans_dir = self.repo, self.plans

    def register(self):
        return self.repo._names.load_register(self.plans)

    def group_with_person(self, name="gr6", first_name="Annabella", kind=GroupKind.CLASS):
        """Lerngruppe mit einer sitzenden Person und einem Mathekurs."""
        path, plan = self.repo.create_new_plan(self.plans, name, kind=kind)
        plan = create_student(plan, 1, 0)
        plan = rename_student(plan, plan.student_at(1, 0).student_id, first_name, "Quastenflosser")
        self.repo.save_plan(add_course(plan, MATHS, 6), path)
        return path


@pytest.fixture
def program(tmp_path):
    return _Program(tmp_path)


def _names(program):
    return [group.name for group in program.register().groups]


def test_new_plan_creates_the_group_with_its_kind(program):
    state = handle_create_plan(CreatePlanIntent(name="ma 1", kind=GroupKind.COURSE_GROUP), AppState(), program.ctx)
    (group,) = program.register().groups
    assert (group.name, group.kind) == ("ma-1", GroupKind.COURSE_GROUP)
    assert state.current_plan.group_id == group.group_id
    assert state.current_plan.meta.name == "ma-1"
    assert state.active_course is None


def test_unusable_name_is_explained_and_writes_nothing(program):
    state = handle_create_plan(CreatePlanIntent(name="a/b"), AppState(), program.ctx)
    assert "/" in state.status_message
    assert state.current_plan is None
    assert list(program.plans.glob("*.json")) == []


def test_group_without_plan_gets_one_and_its_members_wait_for_a_seat(program):
    registers = program.repo._names
    group = registers.update_register(program.plans, lambda r: create_group(r, "gr6", GroupKind.CLASS))
    person = registers.update_register(program.plans, lambda r: add_person(r, group.group_id, PersonName("Clara", "C")))
    _path, plan = program.repo.create_new_plan(program.plans, "GR6")
    assert plan.group_id == group.group_id
    assert plan.members_without_seat == {person: PersonName("Clara", "C")}


def test_archived_group_keeps_its_name_and_the_message_says_what_to_do(program):
    program.repo.archive_plan(program.group_with_person())
    state = handle_create_plan(CreatePlanIntent(name="gr6"), AppState(), program.ctx)
    assert "Archiv" in state.status_message
    assert _names(program) == ["gr6"]


def test_overwriting_replaces_group_and_persons(program):
    program.group_with_person()
    program.repo.create_new_plan(program.plans, "gr6", overwrite=True)
    assert _names(program) == ["gr6"]
    assert dict(program.register().persons) == {}


def test_rename_changes_register_and_file_name_and_can_be_undone(program):
    path = program.group_with_person()
    state = handle_rename_plan(RenamePlanIntent(plan_path=path, new_name="gr7"), AppState(), program.ctx)
    assert _names(program) == ["gr7"]
    assert not path.exists() and (program.plans / "gr7.json").exists()
    handle_undo(UndoIntent(), state, program.ctx)
    assert _names(program) == ["gr6"]
    assert path.exists()


def test_rename_to_a_used_name_is_refused_without_overwrite(program):
    path = program.group_with_person()
    program.group_with_person("gr7", "Clara")
    with pytest.raises(FileExistsError):
        program.repo.rename_plan(path, "gr7")
    program.repo.rename_plan(path, "gr7", overwrite=True)
    assert _names(program) == ["gr7"]
    assert [name.first_name for name in program.register().persons.values()] == ["Annabella"]


def test_duplicate_shares_the_persons_but_not_the_group(program):
    path = program.group_with_person()
    state = handle_duplicate_plan(DuplicatePlanIntent(plan_path=path, new_name="gr6 Kopie"), AppState(), program.ctx)
    first, second = program.register().groups
    assert (second.name, second.member_ids) == ("gr6-Kopie", first.member_ids)
    assert len(program.register().persons) == 1
    state = handle_undo(UndoIntent(), state, program.ctx)
    assert _names(program) == ["gr6"]
    handle_redo(RedoIntent(), state, program.ctx)
    assert _names(program) == ["gr6", "gr6-Kopie"]


def test_delete_removes_persons_and_undo_brings_everything_back(program):
    path = program.group_with_person()
    before, plan = program.register(), program.repo.load_plan(path)
    state = handle_delete_plan(DeletePlanIntent(plan_path=path), AppState(), program.ctx)
    assert program.register().groups == () and dict(program.register().persons) == {}
    handle_undo(UndoIntent(), state, program.ctx)
    assert program.register() == before
    restored = program.repo.load_plan(path)
    assert plan_names(restored) == plan_names(plan)
    assert restored.has_course(MATHS)


def test_delete_keeps_persons_of_another_group_and_groups_with_another_file(program):
    path = program.group_with_person()
    copy, _ = program.repo.duplicate_plan(path, "ma1")
    program.repo.delete_plan(path)
    assert len(program.register().persons) == 1
    by_hand = copy.with_name("von-hand-kopiert.json")
    by_hand.write_bytes(copy.read_bytes())
    program.repo.delete_plan(copy)
    assert _names(program) == ["ma1"]


def test_undo_of_delete_is_refused_when_the_name_is_taken(program):
    path = program.group_with_person()
    plan, group = program.repo.load_plan(path), program.repo.learning_group(path)
    program.repo.delete_plan(path)
    program.repo.create_new_plan(program.plans, "gr6")
    with pytest.raises(RegisterError):
        program.repo.recreate_plan(plan, path.with_name("x.json"), group)


def test_old_plans_have_no_group(program):
    path = program.plans / "alt.json"
    program.repo.save_plan(make_plan(), path)
    assert program.repo.learning_group(path) is None
    program.repo.delete_plan(path)
    assert not path.exists()


def test_seating_members_and_undoing_it_keeps_them_in_the_group(program):
    path = program.group_with_person()
    path_course, _ = program.repo.create_new_plan(program.plans, "ma1", kind=GroupKind.COURSE_GROUP)
    persons = dict(program.register().persons)
    (anna,) = persons
    unseated = add_members(program.repo.open_plan(path_course), persons)
    program.repo.save_plan(unseated, path_course)
    seated = seat_members(unseated, (anna,), [(4, 4)])
    program.repo.save_plan(seated, path_course)
    assert program.repo.load_plan(path_course).student_at(4, 4).student_id == anna
    program.repo.save_plan(unseated, path_course)  # what undo does
    assert len(program.register().groups_of(anna)) == 2
    assert program.repo.load_plan(path_course).members_without_seat == persons
    program.repo.save_plan(remove_unseated_members(unseated, (anna,)), path_course)
    assert [g.name for g in program.register().groups_of(anna)] == ["gr6"]
    assert program.repo.load_plan(path).student_at(1, 0).first_name == "Annabella"


def test_seating_rules():
    plan = make_plan()
    people = {person: PersonName(name) for person, name in zip(("a" * 32, "b" * 32), ("Ada", "Bo"))}
    plan = add_members(plan, people)
    first, second = people
    for x, y in ((2, 1), (1, 1)):
        plan = create_student(plan, x, y)
    both = seat_members(plan, (first, second), [(0, 0)])  # the teacher desk is taken: use the empty desks
    assert [both.student_at(x, 1).first_name for x in (1, 2)] == ["Ada", "Bo"]
    assert both.members_without_seat == {}
    with pytest.raises(ValueError):
        seat_members(both, (first,), [(5, 5)])  # already has a seat
    area = seat_members(plan, (first, second), [(6, 6), (5, 6), (5, 5)])
    assert (area.student_at(5, 5).first_name, area.student_at(5, 6).first_name) == ("Ada", "Bo")
    assert area.student_at(6, 6) is None and not area.student_at(1, 1).is_named()
    mixed = seat_members(plan, (first, second), [(9, 9)])
    assert (mixed.student_at(9, 9).first_name, mixed.student_at(1, 1).first_name) == ("Ada", "Bo")
    more = add_members(mixed, {"c" * 32: PersonName("Cy"), "d" * 32: PersonName("Di")})
    with pytest.raises(ValueError, match="nur 1 freie"):
        seat_members(more, ("c" * 32, "d" * 32), [(9, 9)])  # that place is taken, one empty desk left
