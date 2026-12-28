"""Welche Kurse, Lerngruppen, alten Pläne und Sicherungen wann zu löschen sind (rein).

- Ein **Kurs** gehört zu dem Schuljahr seines Halbjahrs.
- Eine **Lerngruppe** wird fällig, sobald keiner ihrer Kurse mehr läuft oder
  zurückgestellt ist. Dann ist sie ein einziger Eintrag samt allen Kursen. Ohne
  Kurs zählt das Schuljahr der letzten Änderung.
- Ein **alter Plan** (Format v4) nennt keinen Kurs; auch hier zählt die letzte Änderung.
- **Sicherungen** werden mit ihrem Plan gelöscht. Ein eigener Eintrag entsteht nur
  für die übrigen: zu keinem Plan gehörig oder mit einem inzwischen entfernten Kurs.

GRENZE: Eine Lerngruppe ohne Plan im Register nennt kein Datum und erscheint
deshalb nicht. Kartograph selbst legt keine an.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import date

from stammbuch.retention import Deferral, RetentionPolicy, RetentionState
from stammbuch.school_term import SchoolYear

from kartograph.core.domain.models_v4 import SeatingPlan
from kartograph.core.domain.register import Register
from kartograph.core.domain.retention_items import BackupFile, PlanFile, RetentionItem, RetentionKind
from kartograph.core.usecases.course_usecases import sorted_courses

_STILL_NEEDED = {RetentionState.RUNNING, RetentionState.DEFERRED}


def plan_items(
    files: Iterable[PlanFile], policy: RetentionPolicy, today: date, deferrals: Mapping[str, Deferral]
) -> list[RetentionItem]:
    """Einträge zu allen Plandateien, auch die noch laufenden.

    Args:
        files: Plandateien aus Planordner und Archiv.
        policy: Eingestellte Fristen.
        today: Heutiger Tag.
        deferrals: Zurückstellungen je Schlüssel.

    Returns:
        Einträge mit eindeutigen Schlüsseln. Zwei Dateien desselben Plans
        (Konfliktkopie der Synchronisation) unterscheiden sich durch den Dateinamen.
    """
    items: list[RetentionItem] = []
    seen: set[str] = set()
    for file in files:
        copy = f":{file.path.name}" if _identity_key(file.plan) in seen else ""
        seen.add(_identity_key(file.plan))
        items += _items_of(file, copy, policy, today, deferrals)
    return items


def _identity_key(plan: SeatingPlan) -> str:
    """Schlüssel eines Plans: seine Lerngruppe, bei Format v4 die Plan-ID."""
    kind = RetentionKind.GROUP if plan.group_id else RetentionKind.OLD_PLAN
    return f"{kind.value}:{plan.group_id or plan.plan_id}"


def _items_of(
    file: PlanFile, copy: str, policy: RetentionPolicy, today: date, deferrals: Mapping[str, Deferral]
) -> list[RetentionItem]:
    """Einträge einer Plandatei: die Lerngruppe als Ganzes oder ihre einzelnen Kurse.

    Args:
        file: Plandatei.
        copy: Zusatz für den Schlüssel einer Konfliktkopie, sonst leer.
        policy: Eingestellte Fristen.
        today: Heutiger Tag.
        deferrals: Zurückstellungen je Schlüssel.
    """
    plan, courses = file.plan, tuple(sorted_courses(file.plan))
    single = [
        RetentionItem(
            key := f"{RetentionKind.COURSE.value}:{plan.group_id}:{course.label()}{copy}",
            RetentionKind.COURSE,
            f"Kurs {course.key(plan.meta.name)}",
            policy.status(course.term.school_year, today, deferral=deferrals.get(key)),
            file,
            (course,),
        )
        for course in courses
    ]
    if any(item.status.state in _STILL_NEEDED for item in single):
        return single

    years = [course.term.school_year for course in courses] or [SchoolYear.containing(file.last_used, policy.year_end)]
    key = _identity_key(plan) + copy
    kind, label = RetentionKind.GROUP, f"Lerngruppe {plan.meta.name}"
    if not plan.group_id:
        kind, label = RetentionKind.OLD_PLAN, f"Alter Plan {plan.meta.name} ({file.path.stem})"
    latest = max(years, key=lambda year: year.start_year)
    return [RetentionItem(key, kind, label, policy.status(latest, today, deferral=deferrals.get(key)), file, courses)]


def leftover_backups(backups: Iterable[BackupFile], plans: Iterable[SeatingPlan], register: Register) -> list[BackupFile]:
    """Sicherungen, die etwas enthalten, was es in Plänen und Register nicht mehr gibt.

    Args:
        backups: Vorhandene Sicherungen von Plänen und Register.
        plans: Alle Pläne aus Planordner und Archiv.
        register: Aktuelles Register.
    """
    known_groups = {group.group_id for group in register.groups}
    courses = {}
    for plan in plans:
        courses.setdefault((plan.plan_id, plan.group_id), set()).update(c.label() for c in sorted_courses(plan))

    def is_covered(backup: BackupFile) -> bool:
        """Ob alles in *backup* noch zu einem vorhandenen Plan oder einer Lerngruppe gehört."""
        if not backup.plan_id:
            return backup.is_readable and backup.group_ids <= known_groups
        known = courses.get((backup.plan_id, "".join(backup.group_ids)))
        return known is not None and backup.courses <= known

    return [backup for backup in backups if not is_covered(backup)]


def backup_items(
    leftovers: Iterable[BackupFile], policy: RetentionPolicy, today: date, deferrals: Mapping[str, Deferral]
) -> list[RetentionItem]:
    """Je Schuljahr ein Eintrag für die übrigen Sicherungen.

    Args:
        leftovers: Ergebnis von ``leftover_backups``.
        policy: Eingestellte Fristen.
        today: Heutiger Tag.
        deferrals: Zurückstellungen je Schlüssel.
    """
    by_year: dict[int, list[BackupFile]] = {}
    for backup in leftovers:
        by_year.setdefault(SchoolYear.containing(backup.day, policy.year_end).start_year, []).append(backup)
    items = []
    for start_year, files in sorted(by_year.items()):
        year, key = SchoolYear(start_year), f"{RetentionKind.BACKUPS.value}:{start_year}"
        status = policy.status(year, today, deferral=deferrals.get(key))
        label = f"Übrige Sicherungen aus {year}"
        items.append(RetentionItem(key, RetentionKind.BACKUPS, label, status, backups=tuple(f.path for f in files)))
    return items
