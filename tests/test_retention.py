"""Löschfristen mit echtem Repository: was fällig wird, was verschwindet, was bleibt (erfundene Namen)."""

from __future__ import annotations

import json
from copy import deepcopy
from datetime import date

import pytest
from stammbuch.retention import Deferral, Remainder, RetentionPolicy, RetentionState
from stammbuch.school_term import SchoolTerm

from bw_gui.dialogs import RETENTION_KEYS, RETENTION_REMAINDERS
from bw_gui.files import FileParseError, FileServiceError
from kartograph.application.app_state import AppState
from kartograph.application.handlers.edit_handlers import handle_undo
from kartograph.application.handlers.plan_handlers import handle_delete_plan, handle_open_plan
from kartograph.application.handlers.retention_handlers import handle_apply_seating_template, handle_run_retention
from kartograph.core.domain.models_v4 import (
    CustomSymbolDefinition,
    GradeColumn,
    Session,
    SessionEntry,
)
from kartograph.core.domain.plan_course import UNASSIGNED_COURSE, PlanCourse
from kartograph.core.domain.retention_items import RetentionError, RetentionKind
from kartograph.core.domain.student_id import StudentId
from kartograph.core.intents.edit_intents import UndoIntent
from kartograph.core.intents.plan_intents import DeletePlanIntent, OpenPlanIntent
from kartograph.core.intents.retention_intents import ApplySeatingTemplateIntent, RunRetentionIntent
from kartograph.core.usecases.course_usecases import add_course
from kartograph.core.usecases.member_usecases import add_members
from kartograph.infrastructure.repositories import plan_retention, retention_store
from kartograph.infrastructure.repositories.leftover_repository import LEFTOVER_DIRNAME
from kartograph.infrastructure.repositories.plan_repository_factory import build_plan_retention
from tests.conftest import make_old_plan, make_student
from tests.test_group_lifecycle import _Program

POLICY = RetentionPolicy()
MATHS, INFORMATICS = (PlanCourse(short, SchoolTerm.parse("26-2")) for short in ("Mat", "Inf"))
NEXT_YEAR = PlanCourse("Mat", SchoolTerm.parse("27-2"))
RUNNING, ANNOUNCED, DUE = date(2027, 8, 27), date(2027, 8, 28), date(2027, 9, 11)
PEOPLE = (("Annabella", "Quastenflosser"), ("Benno", "Zitterrochen"))


class _Retention(_Program):
    """Programm mit Löschfristen; die Lerngruppe „gr6“ hat Noten, Doku, Notizen und Namen in Überschriften."""

    def __init__(self, tmp_path) -> None:
        super().__init__(tmp_path)
        self.root = tmp_path
        self.retention = self.ctx.retention = build_plan_retention(tmp_path / "backups", self.repo)
        self.ids: list[StudentId] = []

    def group(self, name="gr6", *courses: PlanCourse, people=PEOPLE):
        """Lerngruppe mit gefüllten Notenbüchern; liefert die Plandatei."""
        path, plan = self.repo.create_new_plan(self.plans, name)
        plan = deepcopy(plan)
        plan.classroom.students = [make_student(x=x + 1, first_name=f, last_name=l) for x, (f, l) in enumerate(people)]
        plan.classroom.students[0].diagnostic.notes = ["wohnt bei Tante Hildegunde"]
        plan.custom_symbols["c1"] = CustomSymbolDefinition("c1", "§", "Hilft Benno", "Q")
        for course in courses:
            plan = add_course(plan, course, 6)
            _fill(plan, course)
        self.repo.save_plan(plan, path)
        self.ids += [student.student_id for student in plan.classroom.students]
        return path

    def items(self, today, policy=POLICY):
        return {item.key.split(":")[0] + ":" + item.label: item for item in self.overview(today, policy).items}

    def overview(self, today, policy=POLICY):
        return self.retention.overview(self.plans, policy, today)

    def due(self, today, policy=POLICY):
        return [i for i in self.overview(today, policy).items if i.status.state is RetentionState.DUE]

    def run(self, today, policy=POLICY):
        return self.retention.run(self.plans, [item.key for item in self.due(today, policy)], policy, today)

    def files(self):
        return [path for path in self.root.rglob("*") if path.is_file()]

    def traces(self, *extra: str) -> list[str]:
        """Dateien, in deren Namen oder Inhalt noch ein Name oder eine alte ID steht."""
        needles = [part for person in PEOPLE for part in person] + [str(i) for i in self.ids] + ["Hildegunde", *extra]
        return [
            f"{path.relative_to(self.root)}: {needle}"
            for path in self.files() for needle in needles
            if needle.casefold() in (str(path.relative_to(self.root)) + path.read_text(encoding="utf-8")).casefold()
        ]

    def leftovers(self, prefix: str) -> list[dict]:
        folder = self.plans / LEFTOVER_DIRNAME
        return [json.loads(path.read_text(encoding="utf-8")) for path in sorted(folder.glob(f"{prefix}-*.json"))]


def _fill(plan, course) -> None:
    """Je Person eine Note und zwei Tage; Überschrift und Tagesnotiz nennen Personen."""
    documentation = plan.documentation_of(course)
    documentation.grade_columns.append(GradeColumn("spalte1", "schriftlich", "Referat Annabella", weight=2.0))
    documentation.sessions = [Session("2026-09-14"), Session("2026-09-07")]
    for number, student in enumerate(plan.classroom.students, start=1):
        documentation.set_grade(student.student_id, "spalte1", float(number))
        documentation.sessions[0].entries[student.student_id] = SessionEntry({"c1": number}, "Streit mit Benno", "+")
        documentation.sessions[1].entries[student.student_id] = SessionEntry(note="nur eine Notiz")


@pytest.fixture
def program(tmp_path):
    return _Retention(tmp_path)


# --- Wann -------------------------------------------------------------------


def test_group_and_all_courses_are_one_item_once_nothing_runs(program):
    program.group("gr6", MATHS, INFORMATICS)
    assert {i.status.state for i in program.items(RUNNING).values()} == {RetentionState.RUNNING}
    assert [(i.kind, i.status.state) for i in program.overview(ANNOUNCED).items] == [
        (RetentionKind.GROUP, RetentionState.ANNOUNCED)
    ]
    (item,) = program.due(DUE)
    assert item.label == "Lerngruppe gr6" and set(item.courses) == {MATHS, INFORMATICS}


def test_running_course_keeps_the_group_and_only_the_old_course_is_due(program):
    program.group("gr6", MATHS, NEXT_YEAR)
    assert [item.label for item in program.due(DUE)] == ["Kurs Mat gr6 26-2"]


def test_postponed_course_keeps_the_group(program):
    program.group("gr6", MATHS, INFORMATICS)
    key = f"kurs:{program.register().groups[0].group_id}:Mat 26-2"
    program.retention.defer(program.plans, {key: Deferral(date(2027, 12, 1), "Nachprüfung")})
    states = {i.label: i.status.state for i in program.overview(DUE).items}
    assert states == {"Kurs Mat gr6 26-2": RetentionState.DEFERRED, "Kurs Inf gr6 26-2": RetentionState.DUE}
    assert [i.kind for i in program.due(date(2027, 12, 1))] == [RetentionKind.GROUP]


def test_without_course_the_last_change_counts(program):
    path = program.group("gr6")
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["meta"]["last_modified"] = "2027-02-01T08:00:00"
    path.write_text(json.dumps(payload), encoding="utf-8")
    assert [i.kind for i in program.due(DUE)] == [RetentionKind.GROUP]


def test_sync_conflict_copy_gets_its_own_key(program):
    path = program.group("gr6", MATHS)
    (program.plans / "gr6 (Konflikt).json").write_bytes(path.read_bytes())
    assert len({i.key for i in program.due(DUE)}) == 2


# --- Was --------------------------------------------------------------------


def test_group_disappears_everywhere_and_leaves_only_anonymous_data(program):
    path = program.group("gr6", MATHS)
    program.repo.rename_plan(path, "gr6-umbenannt")  # older backups now lie under the former name
    program.repo.archive_plan(program.plans / "gr6-umbenannt.json")
    assert len(program.traces("gr6")) > 5

    assert program.run(DUE) == 1
    assert program.traces("gr6", "spalte1", "2026-09-14", "nur eine Notiz") == []
    assert not program.register().persons and not program.register().groups
    (course,), (template,) = program.leftovers("noten"), program.leftovers("sitzplan")
    assert (course["subject"], course["term"], course["school_year"], course["grade_level"]) == ("Mat", "26-2", "2026/27", 6)
    assert course["grade_columns"] == [{"title": "Referat [Name]", "category": "schriftlich", "weight": 2.0}]
    assert course["symbols"] == {"eigenes-1": "Hilft [Name]"}
    assert sorted((row["grades"], row["days"]) for row in course["rows"]) == [
        ([float(n)], [{"day": 2, "symbols": {"eigenes-1": n}, "participation": "+"}]) for n in (1, 2)
    ]
    assert template["seats"] == [{"x": 1, "y": 0}, {"x": 2, "y": 0}]


def test_rows_are_shuffled(program):
    program.group("gr6", MATHS)
    program.retention._shuffle = lambda rows: rows.sort(key=lambda row: -row.grades[0])
    program.run(DUE)
    assert [row["grades"] for row in program.leftovers("noten")[0]["rows"]] == [[2.0], [1.0]]


def test_remainder_nothing_leaves_nothing(program):
    program.group("gr6", MATHS)
    policy = RetentionPolicy(remainder=Remainder.NOTHING)
    program.run(DUE, policy)
    assert program.traces("gr6") == [] and not (program.plans / LEFTOVER_DIRNAME).exists()


def test_course_disappears_from_plan_and_backups_but_the_rest_stays(program):
    path = program.group("gr6", MATHS, NEXT_YEAR)
    program.run(DUE)
    plan = program.repo.load_plan(path)
    assert [book.course for book in plan.course_books] == [NEXT_YEAR]
    assert plan.classroom.students[0].first_name == "Annabella" and plan.classroom.students[0].diagnostic.notes
    assert plan.documentation_of(NEXT_YEAR).grades
    backups = list((program.root / "backups").rglob("*.json"))
    assert backups and not any('"26-2"' in backup.read_text(encoding="utf-8") for backup in backups)
    assert len(program.leftovers("noten")) == 1 and program.leftovers("sitzplan") == []


def test_person_in_a_running_group_keeps_the_name(program):
    program.group("gr6", MATHS)
    anna = program.ids[0]
    path, plan = program.repo.create_new_plan(program.plans, "ma1")
    program.repo.save_plan(add_course(add_members(plan, {anna: program.register().persons[anna]}), NEXT_YEAR, 7), path)
    program.run(DUE)
    assert list(program.register().persons) == [anna]
    assert "Zitterrochen" not in "".join(p.read_text(encoding="utf-8") for p in program.files())


def test_old_plan_is_due_by_its_last_change(program):
    plan = make_old_plan(students=[make_student(first_name="Annabella", last_name="Quastenflosser")], name="alt")
    plan.documentation_of(UNASSIGNED_COURSE).grade_columns.append(GradeColumn("k", "sonstig", "Test"))
    plan.documentation_of(UNASSIGNED_COURSE).set_grade(plan.classroom.students[0].student_id, "k", 1.0)
    program.repo.save_plan(plan, program.plans / "alt.json")
    today = date.today().replace(year=date.today().year + 2)
    assert [i.kind for i in program.due(today)] == [RetentionKind.OLD_PLAN]
    program.run(today)
    assert program.traces() == []
    assert (program.leftovers("noten")[0]["subject"], program.leftovers("noten")[0]["term"]) == ("", "")


def test_leftover_backups_are_due_by_year_but_never_next_to_an_unreadable_plan(program):
    path = program.group("gr6", MATHS)
    program.repo.delete_plan(path)
    later = date.today().replace(year=date.today().year + 2)
    broken = program.plans / "kaputt.json"
    broken.write_text("{", encoding="utf-8")
    assert program.due(later) == [] and program.overview(later).unreadable == ("kaputt.json",)
    broken.unlink()
    assert {i.kind for i in program.due(later)} == {RetentionKind.BACKUPS}
    program.run(later)
    assert program.traces("gr6") == [] and program.due(later) == []


# --- Abbruch ----------------------------------------------------------------


@pytest.mark.parametrize("fail_at", range(1, 14))
def test_interrupted_run_is_finished_or_repeated(program, monkeypatch, fail_at):
    """Bricht die Dateischicht beim n-ten Schritt ab, bleibt nach dem nächsten Start und Lauf nichts übrig."""
    program.group("gr6", MATHS)
    calls = {"n": 0}

    def interrupted(original):
        def call(*args, **kwargs):
            calls["n"] += 1
            if calls["n"] == fail_at:
                raise FileServiceError("Strom weg")
            return original(*args, **kwargs)

        return call

    with monkeypatch.context() as patched:
        patched.setattr(plan_retention, "save_record", interrupted(plan_retention.save_record))
        patched.setattr(plan_retention, "write_leftover", interrupted(plan_retention.write_leftover))
        patched.setattr(program.repo, "delete_plan", interrupted(program.repo.delete_plan))
        patched.setattr(program.repo._groups, "forget", interrupted(program.repo._groups.forget))
        from kartograph.infrastructure.repositories import backup_files

        patched.setattr(backup_files, "delete_file", interrupted(backup_files.delete_file))
        try:
            program.run(DUE)
        except FileServiceError:
            pass
        else:
            assert calls["n"] < fail_at

    program.retention.resume(program.plans, DUE)
    if program.due(DUE):
        program.run(DUE)
    assert program.traces("gr6") == []
    assert len(program.leftovers("noten")) == len(program.leftovers("sitzplan")) == 1
    assert retention_store.load_record(program.plans).pending == ()


def test_changed_state_deletes_nothing(program):
    program.group("gr6", MATHS)
    before = {path: path.read_bytes() for path in program.files()}
    with pytest.raises(RetentionError):
        program.retention.run(program.plans, ["lerngruppe:gibt-es-nicht"], POLICY, DUE)
    with pytest.raises(RetentionError):
        program.retention.run(program.plans, [program.overview(ANNOUNCED).items[0].key], POLICY, ANNOUNCED)
    assert {path: path.read_bytes() for path in program.files()} == before


def test_damaged_list_of_postponements_is_no_empty_list(program):
    program.group("gr6", MATHS)
    (program.plans / "Register" / "loeschfristen.json").write_text('{"deferrals": {"a": {}}}', encoding="utf-8")
    with pytest.raises(FileParseError):
        program.overview(DUE)


def test_record_names_neither_group_nor_reason(program):
    program.group("gr6", MATHS)
    key = program.due(DUE)[0].key
    program.retention.defer(program.plans, {key: Deferral(date(2027, 10, 1), "Annabella holt nach")})
    program.run(date(2027, 10, 1))
    record = json.loads((program.plans / "Register" / "loeschfristen.json").read_text(encoding="utf-8"))
    assert record == {"deferrals": {}, "runs": [{"day": "2027-10-01", "program": "Kartograph", "count": 1}], "pending": []}


# --- Handler ----------------------------------------------------------------


def test_run_closes_the_plan_and_empties_every_memory(program):
    path = program.group("gr6", MATHS)
    state = handle_open_plan(OpenPlanIntent(plan_path=path, course=MATHS), AppState(), program.ctx)
    program.ctx.clipboard.copy_from_plan(state.current_plan, [(1, 0)])
    key = program.due(DUE)[0].key
    state = handle_run_retention(RunRetentionIntent(POLICY, DUE, delete=(key,)), state, program.ctx)
    assert state.current_plan is None and state.plan_list == [] and "1 endgültig gelöscht" in state.status_message
    handle_undo(UndoIntent(), state, program.ctx)
    assert program.traces("gr6") == [] and not program.ctx.clipboard.has_content()


def test_deleting_by_hand_can_take_the_backups_along(program):
    kept, gone = program.group("ma1", MATHS, people=(("Cora", "Seegurke"),)), program.group("gr6", MATHS)
    state = handle_delete_plan(DeletePlanIntent(gone, with_backups=True), AppState(), program.ctx)
    assert program.retention.backups_of(kept) and not (program.root / "backups" / "gr6").exists()
    handle_undo(UndoIntent(), state, program.ctx)
    assert gone.exists()


def test_template_fills_an_empty_plan_only(program):
    program.group("gr6", MATHS)
    program.run(DUE)
    (template,) = program.retention.seating_templates(program.plans)
    assert template.label() == "2 Plätze, 2 breit, 1 tief"
    path, _plan = program.repo.create_new_plan(program.plans, "ma1")
    state = handle_open_plan(OpenPlanIntent(plan_path=path), AppState(), program.ctx)
    state = handle_apply_seating_template(ApplySeatingTemplateIntent(template), state, program.ctx)
    assert [(s.seat.x, s.seat.y, s.is_named()) for s in state.current_plan.classroom.students] == [(1, 0, False), (2, 0, False)]
    taken = program.group("gr7", MATHS)
    state = handle_open_plan(OpenPlanIntent(plan_path=taken), AppState(), program.ctx)
    refused = handle_apply_seating_template(ApplySeatingTemplateIntent(template), state, program.ctx)
    assert refused.current_plan is state.current_plan and "noch niemand" in refused.status_message


def test_settings_keys_match_bw_gui():
    """Zwei Pakete, die sich nicht kennen: gleiche Schlüssel und gleiche Auswahl."""
    assert RETENTION_KEYS == POLICY.to_settings().keys()
    assert set(RETENTION_REMAINDERS) == {choice.value for choice in Remainder}
