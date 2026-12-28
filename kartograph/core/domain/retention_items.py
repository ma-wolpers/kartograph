"""Was im Planordner und in den Sicherungen einer Löschfrist unterliegt.

Die Frist selbst rechnet ``stammbuch.retention``; hier steht nur, worauf sie
angewendet wird. Regeln dazu in ``core/usecases/retention_usecases.py``.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from enum import Enum
from pathlib import Path

from stammbuch.retention import RetentionStatus

from kartograph.core.domain.models_v4 import SeatingPlan
from kartograph.core.domain.plan_course import PlanCourse


class RetentionError(ValueError):
    """Ein Löschlauf ist so nicht möglich; der Text ist für die Oberfläche bestimmt."""


class RetentionKind(Enum):
    """Art eines Eintrags; der Wert steht im Schlüssel und im Merker eines Löschlaufs."""

    COURSE = "kurs"
    GROUP = "lerngruppe"
    OLD_PLAN = "alter-plan"
    BACKUPS = "sicherungen"


@dataclass(frozen=True, slots=True)
class PlanFile:
    """Eine Plandatei im Planordner oder Archiv.

    Attributes:
        path: Datei.
        plan: Ihr Inhalt samt Namen.
        last_used: Tag der letzten Änderung; zählt nur, wenn kein Kurs das Schuljahr nennt.
    """

    path: Path
    plan: SeatingPlan
    last_used: date


@dataclass(frozen=True, slots=True)
class BackupFile:
    """Eine Sicherung eines Plans oder des Registers, mit allem, was ihre Zuordnung braucht.

    Attributes:
        path: Datei.
        day: Tag der Sicherung.
        plan_id: Plan, von dem sie stammt; leer beim Register und bei unlesbaren Dateien.
        group_ids: Enthaltene Lerngruppen; leer bei Plänen im Format v4.
        courses: Enthaltene Kurse (``PlanCourse.label``).
        is_readable: Ob die Datei gelesen werden konnte.
    """

    path: Path
    day: date
    plan_id: str = ""
    group_ids: frozenset[str] = frozenset()
    courses: frozenset[str] = frozenset()
    is_readable: bool = True


@dataclass(frozen=True, slots=True)
class RetentionItem:
    """Ein Eintrag im Dialog „Löschfristen“.

    Attributes:
        key: Eindeutiger Schlüssel; daran hängt eine Zurückstellung.
        kind: Was gelöscht wird.
        label: Anzeigename.
        status: Stand der Frist.
        source: Betroffene Plandatei; ``None`` bei ``BACKUPS``.
        courses: Kurse, deren Noten und Tagesdoku verschwinden.
        backups: Nur bei ``BACKUPS``: die Dateien.
    """

    key: str
    kind: RetentionKind
    label: str
    status: RetentionStatus
    source: PlanFile | None = None
    courses: tuple[PlanCourse, ...] = ()
    backups: tuple[Path, ...] = ()
