from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from kartograph.core.domain.plan_course import PlanCourse
from kartograph.core.domain.register import GroupKind
from kartograph.core.intents.base import Intent


@dataclass(frozen=True)
class OpenPlanIntent(Intent):
    """Öffnet den Sitzplan unter *plan_path* und macht ihn zum aktuellen Plan.

    *course* wählt gleich ein Notenbuch; ``None`` zeigt nur den Sitzplan.
    """

    plan_path: Path
    course: PlanCourse | None = None


@dataclass(frozen=True)
class CreatePlanIntent(Intent):
    """Legt die Lerngruppe *name* (Klasse oder Kursgruppe) mit leerem Sitzplan an und öffnet ihn.

    *overwrite* ersetzt eine vorhandene Plandatei gleichen Namens; die GUI setzt
    es nur nach ausdrücklicher Rückfrage.
    """

    name: str
    overwrite: bool = False
    kind: GroupKind = GroupKind.CLASS


@dataclass(frozen=True)
class RenamePlanIntent(Intent):
    """Benennt den Plan unter *plan_path* zu *new_name* um (verschiebt ggf. die Datei).

    Args:
        plan_path: Aktuelle Plandatei.
        new_name: Neuer Anzeigename.
        overwrite: Überschreibt eine bereits vorhandene Zieldatei, wenn True
            (analog ``DuplicatePlanIntent.overwrite``).
    """

    plan_path: Path
    new_name: str
    overwrite: bool = False


@dataclass(frozen=True)
class DeletePlanIntent(Intent):
    """Löscht die Plandatei unter *plan_path* samt Lerngruppe (per Undo umkehrbar).

    *with_backups* löscht zusätzlich endgültig alle Sicherungen des Plans; die GUI
    setzt es nur nach ausdrücklicher Rückfrage.
    """

    plan_path: Path
    with_backups: bool = False


@dataclass(frozen=True)
class ArchivePlanIntent(Intent):
    """Verschiebt den Plan unter *plan_path* ins Archiv (ALT-Unterordner)."""

    plan_path: Path


@dataclass(frozen=True)
class RestorePlanIntent(Intent):
    """Verschiebt den archivierten Plan unter *plan_path* zurück in den Plan-Ordner."""

    plan_path: Path


@dataclass(frozen=True)
class DuplicatePlanIntent(Intent):
    """Dupliziert den Plan unter *plan_path* als neuen Plan mit Namen *new_name*.

    Args:
        plan_path: Quell-Plandatei.
        new_name: Anzeigename des Duplikats.
        overwrite: Überschreibt eine bereits vorhandene Zieldatei, wenn True.
    """

    plan_path: Path
    new_name: str
    overwrite: bool = False
