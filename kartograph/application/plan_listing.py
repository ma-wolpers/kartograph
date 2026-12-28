"""Gemeinsamer Helfer zum Zusammensetzen der anzuzeigenden Planliste.

Es gibt zwei Stellen, die aus Repository-Ergebnissen eine ``PlanListEntry``-Liste
bauen müssen: den Intent-Handler-Pfad (``handlers._shared._refresh_plan_list``)
und den direkten GUI-Refresh (``PlanListMixin.refresh_plan_list``, u. a. beim
App-Start). Damit "normale + optional archivierte Pläne zusammenführen" nicht an
zwei Stellen unabhängig implementiert wird (Drift-Risiko), lebt diese Logik hier
als einzige, reine Funktion.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Protocol

from kartograph.application.app_state import PlanListEntry
from kartograph.core.domain.models_v4 import SeatingPlan
from kartograph.core.usecases.course_usecases import sorted_courses


class _PlanRepository(Protocol):
    """Minimaler Vertrag, den ``build_plan_list`` von einem Plan-Repository braucht."""

    def list_plans(self, plans_dir: Path) -> list[tuple[Path, SeatingPlan]]: ...

    def list_archived_plans(self, plans_dir: Path) -> list[tuple[Path, SeatingPlan]]: ...


def build_plan_list(
    plan_repository: _PlanRepository, plans_dir: Path, *, include_archived: bool
) -> list[PlanListEntry]:
    """Baut die anzuzeigende Planliste aus normalen und optional archivierten Plänen.

    Einzige Stelle im Projekt, die Repository-Ergebnisse (normal + Archiv) zu
    ``PlanListEntry``-Objekten zusammenführt.

    Args:
        plan_repository: Repository mit ``list_plans``/``list_archived_plans``.
        plans_dir: Plan-Ordner.
        include_archived: Ob archivierte Pläne (aus dem ``ALT``-Unterordner) mit
            aufgenommen werden.

    Returns:
        Normale Pläne zuerst (Repository-Sortierung), je Lerngruppe eine Zeile und
        darunter ihre Kurse (``sorted_courses``). Danach, falls *include_archived*,
        archivierte Pläne ohne ihre Kurse, weil man sie nur wiederherstellen kann.
    """
    entries: list[PlanListEntry] = []
    for path, plan in plan_repository.list_plans(plans_dir):
        group_row = _group_row(path, plan)
        entries += [group_row, *(replace(group_row, course=course) for course in sorted_courses(plan))]
    if include_archived:
        entries += [
            replace(_group_row(path, plan), is_archived=True)
            for path, plan in plan_repository.list_archived_plans(plans_dir)
        ]
    return entries


def _group_row(path: Path, plan: SeatingPlan) -> PlanListEntry:
    """Zeile der Lerngruppe von *plan*."""
    return PlanListEntry(
        path=path, name=plan.meta.name, student_count=len(plan.classroom.students), is_old_format=not plan.group_id
    )
