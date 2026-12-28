"""Übernahme alter Pläne mit echtem Repository: Dateien, Register, Archiv und Abbruch (erfundene Namen)."""

from __future__ import annotations

import json

import pytest

from kartograph.application.handlers.edit_handlers import handle_undo
from kartograph.application.handlers.note_handlers import handle_set_notes
from kartograph.application.handlers.plan_handlers import handle_open_plan
from kartograph.application.handlers.takeover_handlers import handle_take_over_plan
from kartograph.core.domain.models_v4 import GradeColumn
from kartograph.core.domain.plan_course import OLD_PLAN_MESSAGE, UNASSIGNED_COURSE
from kartograph.core.domain.plan_names import plan_names
from kartograph.core.domain.register import GroupKind
from kartograph.core.intents.edit_intents import UndoIntent
from kartograph.core.intents.note_intents import SetNotesIntent
from kartograph.core.intents.plan_intents import OpenPlanIntent
from kartograph.core.intents.takeover_intents import TakeOverPlanIntent
from kartograph.application.app_state import AppState
from tests.conftest import make_old_plan, make_student
from tests.test_group_lifecycle import _Program
from tests.test_takeover import INFORMATICS, MATHS


@pytest.fixture
def program(tmp_path):
    return _Program(tmp_path)


def _write_old(program, stem: str, *people: tuple[str, str]):
    """Alter Plan mit je einer Note; liefert Pfad und Personen."""
    students = [make_student(first_name=first, last_name=last, x=x) for x, (first, last) in enumerate(people)]
    plan = make_old_plan(students=students, name=stem)
    book = plan.documentation_of(UNASSIGNED_COURSE)
    book.grade_columns.append(GradeColumn("k1", "schriftlich", "Arbeit 1"))
    for student in students:
        book.grades[student.student_id] = {"k1": 2.0}
    path = program.plans / f"{stem}.json"
    program.repo.save_plan(plan, path)
    return path, [student.student_id for student in students]


def _take_over(program, path, course, persons, *, state=None, **changes):
    intent = TakeOverPlanIntent(
        source_path=path, group_name="gr6", kind=GroupKind.CLASS, course=course, grade_level=6, persons=persons, **changes
    )
    return handle_take_over_plan(intent, state or AppState(), program.ctx)


def _snapshot(program) -> dict:
    """Inhalt aller Dateien im Planordner samt Register und Archiv."""
    return {str(p.relative_to(program.plans)): p.read_bytes() for p in program.plans.rglob("*") if p.is_file()}


def test_first_plan_creates_the_group_and_the_second_adds_a_course(program):
    maths, (anna, ben) = _write_old(program, "gr6-mathe", ("Annabella", "Quastenflosser"), ("Benno", "Müller"))
    informatics, (other_anna, cora) = _write_old(program, "gr6-info", ("Annabella", "Quastenflosser"), ("Cora", "Zander"))
    originals = {path.stem: path.read_bytes() for path in (maths, informatics)}

    state = _take_over(program, maths, MATHS, {anna: None, ben: None})
    assert state.current_plan_path == program.plans / "gr6.json" and state.active_course == MATHS
    state = _take_over(program, informatics, INFORMATICS, {other_anna: anna, cora: None}, state=state)

    plan = state.current_plan
    assert (plan.meta.name, plan.format_version, state.active_course) == ("gr6", 5, INFORMATICS)
    assert plan.documentation_of(MATHS).grades.keys() == {anna, ben}
    assert plan.documentation_of(INFORMATICS).grades.keys() == {anna, cora}
    assert set(program.register().group_by_id(plan.group_id).member_ids) == {anna, ben, cora}
    assert [p.name for p in program.plans.glob("*.json")] == ["gr6.json"]
    for stem, content in originals.items():
        assert (program.plans / "ALT" / f"{stem}-vor-uebernahme.json").read_bytes() == content
    assert "Quastenflosser" not in (program.plans / "gr6.json").read_text(encoding="utf-8")


def test_same_file_name_is_replaced_but_a_foreign_old_plan_never(program):
    foreign, _ = _write_old(program, "gr6", ("Dörte", "Fremd"))
    maths, (anna,) = _write_old(program, "mathe", ("Annabella", "Quastenflosser"))
    state = _take_over(program, maths, MATHS, {anna: None})
    assert state.current_plan_path.name == "gr6-2.json"
    assert json.loads(foreign.read_text(encoding="utf-8"))["format_version"] == 4


def test_plan_named_like_the_group_keeps_its_file(program):
    path, (anna,) = _write_old(program, "gr6", ("Annabella", "Quastenflosser"))
    assert _take_over(program, path, MATHS, {anna: None}).current_plan_path == path
    assert json.loads(path.read_text(encoding="utf-8"))["format_version"] == 5


def test_names_reach_the_register_even_if_the_old_plan_was_open(program):
    path, (anna,) = _write_old(program, "gr6", ("Annabella", "Quastenflosser"))
    state = handle_open_plan(OpenPlanIntent(plan_path=path), AppState(), program.ctx)
    state = _take_over(program, path, MATHS, {anna: None}, state=state)
    assert program.register().persons[anna].last_name == "Quastenflosser"
    assert state.current_plan.student_by_id(anna).first_name == "Annabella"


def test_incomplete_result_keeps_the_old_file(program, monkeypatch):
    path, (anna,) = _write_old(program, "mathe", ("Annabella", "Quastenflosser"))
    monkeypatch.setattr(program.repo._names, "transfer", lambda plan, plans_dir: None)
    state = _take_over(program, path, MATHS, {anna: None})
    assert "unvollständig" in state.status_message and path.exists()


def test_empty_documentation_days_are_no_loss(program):
    path, (anna,) = _write_old(program, "gr6", ("Annabella", "Quastenflosser"))
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["documentation"]["sessions"] = [{"date": "2026-09-01", "entries": {}}]
    path.write_text(json.dumps(payload), encoding="utf-8")
    assert program.repo.load_plan(path).documentation_of(UNASSIGNED_COURSE).sessions
    state = _take_over(program, path, MATHS, {anna: None})
    assert state.current_plan.has_course(MATHS)


def test_undo_never_leads_back_to_the_old_format(program):
    path, (anna,) = _write_old(program, "gr6", ("Annabella", "Quastenflosser"))
    state = handle_open_plan(OpenPlanIntent(plan_path=path), AppState(), program.ctx)
    state = _take_over(program, path, MATHS, {anna: None}, state=state)
    state = handle_set_notes(SetNotesIntent(student_id=anna, notes=["neu"]), state, program.ctx)
    state = handle_undo(UndoIntent(), state, program.ctx)
    assert state.current_plan.has_course(MATHS) and not state.can_undo


def test_old_plans_can_be_opened_but_not_changed(program):
    path, (anna,) = _write_old(program, "gr6", ("Annabella", "Quastenflosser"))
    before = path.read_bytes()
    opened = handle_open_plan(OpenPlanIntent(plan_path=path), AppState(), program.ctx)
    after = handle_set_notes(SetNotesIntent(student_id=anna, notes=["neu"]), opened, program.ctx)
    assert after.current_plan is opened.current_plan and after.status_message == OLD_PLAN_MESSAGE
    assert path.read_bytes() == before


@pytest.mark.parametrize("problem", ["course", "persons", "twice", "conflict", "archived"])
def test_refused_takeover_changes_nothing(program, problem):
    maths, (anna, ben) = _write_old(program, "mathe", ("Annabella", "Quastenflosser"), ("Benno", "Müller"))
    informatics, (second, third) = _write_old(program, "info", ("Annabella", "Quastenflosser"), ("Benno", "Müller"))
    _take_over(program, maths, MATHS, {anna: None, ben: None})
    persons, course = {second: anna, third: ben}, INFORMATICS
    if problem == "course":
        course = MATHS
    elif problem == "persons":
        del persons[third]
    elif problem == "twice":
        persons[third] = anna
    elif problem == "conflict":
        old = program.repo.load_plan(informatics)
        old.student_by_id(second).permanently_absent = True
        program.repo.save_plan(old, informatics)
    elif problem == "archived":
        program.repo.archive_plan(program.plans / "gr6.json")
    before = _snapshot(program)
    state = _take_over(program, informatics, course, persons)
    assert state.current_plan is None and state.status_message
    assert _snapshot(program) == before


@pytest.mark.parametrize("step", ["keep_original", "copy", "save", "delete"])
def test_interrupted_takeover_never_loses_the_old_plan(program, monkeypatch, step):
    from kartograph.infrastructure.repositories import plan_takeover

    path, (anna,) = _write_old(program, "mathe", ("Annabella", "Quastenflosser"))
    content = path.read_bytes()

    def fail(*_args, **_kwargs):
        raise OSError("Datenträger voll")

    takeover = program.repo._takeover
    if step == "keep_original":
        monkeypatch.setattr(takeover._backup, "keep_original", fail)
    elif step == "save":
        monkeypatch.setattr(takeover, "_save_plan", fail)
    else:
        monkeypatch.setattr(plan_takeover, {"copy": "copy_file", "delete": "delete_file"}[step], fail)
    state = _take_over(program, path, MATHS, {anna: None})
    assert "Datenträger voll" in state.status_message
    assert path.read_bytes() == content

    monkeypatch.undo()
    if step != "delete":  # after a failed delete the course exists already
        again = _take_over(program, path, MATHS, {anna: None})
        assert plan_names(again.current_plan).keys() == {anna} and not path.exists()


def test_group_without_a_plan_gets_the_old_one(program):
    first, (anna,) = _write_old(program, "mathe", ("Annabella", "Quastenflosser"))
    state = _take_over(program, first, MATHS, {anna: None})
    state.current_plan_path.unlink()
    second, (again,) = _write_old(program, "info", ("Annabella", "Quastenflosser"))
    state = _take_over(program, second, INFORMATICS, {again: anna})
    assert plan_names(state.current_plan).keys() == {anna}
    assert len(program.register().groups) == 1
