"""Gemeinsame Fixtures für v4-Tests."""

from __future__ import annotations

import pytest
from stammbuch.school_term import SchoolTerm

# Tk-Testfenster geben den OS-Vordergrund sofort an das Fenster des Entwicklers
# zurück (keine "geklauten" Tastendrücke während eines Testlaufs); mit
# TK_FOCUS_TESTS=1 deaktiviert. Siehe bw-gui docs/KEYBINDING_CONTRACT.md.
from bw_gui.testing.background_windows import pytest_configure, pytest_unconfigure  # noqa: F401
# Kein Test öffnet je einen echten PDF-Betrachter oder Explorer (bw-gui-Sicherheitsnetz).
from bw_gui.testing.external_open import RecordingOpener, block_real_external_open  # noqa: F401
from bw_gui.files import configure_app
from bw_gui.files.context import reset_app_context

from kartograph.infrastructure.exporters.export_service import EXPORT_KINDS

from kartograph.core.domain.models_v4 import (
    Classroom,
    CourseBook,
    DiagnosticProfile,
    DocumentationBlock,
    PlanMeta,
    SeatingPlan,
    SeatingSnapshot,
    Seat,
    Student,
    TeacherSeat,
)
from kartograph.core.domain.plan_course import UNASSIGNED_COURSE, PlanCourse
from kartograph.core.domain.student_id import StudentId

COURSE = PlanCourse("Mat", SchoolTerm.parse("26-2"))
"""Kurs des einzigen Notenbuchs aller Testpläne aus ``make_plan``."""

GROUP_ID = "beefdead" * 4
"""Lerngruppe aller Testpläne aus ``make_plan``; im Register steht sie nur, wenn der Test sie anlegt."""


def make_plan(
    *,
    students: list[Student] | None = None,
    name: str = "Testplan",
) -> SeatingPlan:
    """Erzeugt einen minimalen Plan einer Lerngruppe mit einem Kurs (``COURSE``)."""
    return SeatingPlan(
        format_version=5,
        plan_id="deadbeef" * 4,
        meta=PlanMeta(name=name, school_year="2025/2026"),
        classroom=Classroom(
            teacher_seat=TeacherSeat(x=0, y=0),
            students=students or [],
        ),
        course_books=[CourseBook(COURSE, DocumentationBlock())],
        group_id=GROUP_ID,
    )


def make_old_plan(*, students: list[Student] | None = None, name: str = "Testplan") -> SeatingPlan:
    """Wie ``make_plan``, aber im alten Format v4: ohne Lerngruppe, Notenbuch ohne Kurs."""
    plan = make_plan(students=students, name=name)
    plan.format_version, plan.group_id = 4, ""
    plan.course_books = [CourseBook(UNASSIGNED_COURSE, DocumentationBlock())]
    return plan


def make_student(
    *,
    x: int = 1,
    y: int = 0,
    first_name: str = "Anna",
    last_name: str = "Müller",
    nickname: str = "",
    student_id: StudentId | None = None,
) -> Student:
    return Student(
        student_id=student_id or StudentId.new(),
        first_name_official=first_name,
        last_name=last_name,
        seat=Seat(x=x, y=y),
        nickname=nickname,
        diagnostic=DiagnosticProfile(),
    )


def make_snapshot(
    *,
    snapshot_id: str = "snap0000000000000000000000000001",
    name: str = "Testsnapshot",
    created_at: str = "2026-01-01T09:00:00",
    last_used_at: str | None = None,
    teacher_seat: Seat | None = None,
    seats: dict[StudentId, Seat] | None = None,
) -> SeatingSnapshot:
    """Erzeugt einen minimalen ``SeatingSnapshot`` für Tests."""
    return SeatingSnapshot(
        snapshot_id=snapshot_id,
        name=name,
        created_at=created_at,
        last_used_at=last_used_at if last_used_at is not None else created_at,
        teacher_seat=teacher_seat or Seat(x=0, y=0),
        seats=seats or {},
    )


@pytest.fixture
def plan() -> SeatingPlan:
    return make_plan()


@pytest.fixture
def anna_id() -> StudentId:
    return StudentId.new()


@pytest.fixture
def plan_with_anna(anna_id: StudentId) -> SeatingPlan:
    return make_plan(students=[make_student(student_id=anna_id)])


def make_plan_repository(backup_root, on_backup_error=None, on_names_not_transferred=None):
    """Plan-Repository mit Sicherungen unter *backup_root* (nie im echten Datenordner).

    Args:
        backup_root: Sicherungsordner (in Tests unter ``tmp_path``).
        on_backup_error: Fehlerweg; Standard: Fehler laut weiterreichen, damit ein
            Test nie still an einer kaputten Sicherung vorbeiläuft.
        on_names_not_transferred: Meldeweg für Namenskonflikte; Standard wie oben.
    """
    from kartograph.infrastructure.repositories.plan_repository_factory import build_plan_repository

    def _raise(error):
        raise error

    return build_plan_repository(
        backup_root,
        on_backup_error=on_backup_error or _raise,
        on_names_not_transferred=on_names_not_transferred or _raise,
    )


@pytest.fixture(autouse=True)
def recorded_opener():
    """Jeder Test: Dateischicht wie in der App (``configure_app``), Öffner nur aufgezeichnet.

    Export-Einstellungen sind danach die bw-gui-Standards (PDF öffnen an, gesperrtes
    Ziel = Fehler melden); nach dem Test wird alles zurückgesetzt. Ein Test, der ein
    echtes Hauptfenster baut, konfiguriert dort neu (``wiring``) und muss den Öffner
    selbst wieder setzen, wenn er exportiert.
    """
    opener = RecordingOpener()
    configure_app("Kartograph", EXPORT_KINDS, external_opener=opener)
    yield opener
    reset_app_context()
