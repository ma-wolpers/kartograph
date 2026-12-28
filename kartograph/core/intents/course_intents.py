"""Intents für Kurse und Mitglieder einer Lerngruppe."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from kartograph.core.domain.plan_course import PlanCourse
from kartograph.core.domain.register import PersonName
from kartograph.core.domain.student_id import StudentId
from kartograph.core.intents.base import Intent


@dataclass(frozen=True)
class SelectCourseIntent(Intent):
    """Zeigt das Notenbuch von *course*; ``None`` zeigt nur den Sitzplan."""

    course: PlanCourse | None


@dataclass(frozen=True)
class AddCourseIntent(Intent):
    """Legt einen Kurs an und wählt ihn (*template*: Aufbau dieses Kurses übernehmen)."""

    course: PlanCourse
    grade_level: int | None
    template: PlanCourse | None = None


@dataclass(frozen=True)
class RemoveCourseIntent(Intent):
    """Entfernt einen Kurs samt Noten und Tagesdoku."""

    course: PlanCourse


@dataclass(frozen=True)
class AddMembersIntent(Intent):
    """Nimmt vorhandene Personen des Registers ohne Platz in die Lerngruppe auf."""

    persons: Mapping[StudentId, PersonName]


@dataclass(frozen=True)
class RemoveUnseatedMembersIntent(Intent):
    """Nimmt Personen ohne Platz aus der Lerngruppe."""

    person_ids: tuple[StudentId, ...]


@dataclass(frozen=True)
class SeatMembersIntent(Intent):
    """Setzt Personen ohne Platz auf die markierten freien Stellen *cells*, danach auf leere Tische."""

    person_ids: tuple[StudentId, ...]
    cells: tuple[tuple[int, int], ...]
