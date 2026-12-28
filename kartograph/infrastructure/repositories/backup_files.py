"""Findet und löscht Sicherungen nach ihrem Inhalt.

Der Ordnername genügt nicht: Nach dem Umbenennen liegen alte Stände unter dem
bisherigen Namen, und ein alter Plan teilt sich den Ordner mit der Lerngruppe
gleichen Namens. Jede Sicherung nennt aber Plan, Lerngruppe und Kurse.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from datetime import date, datetime
from pathlib import Path

from bw_gui.files import FileServiceError, delete_empty_dir, delete_file, file_entry, find_files, read_json

from kartograph.core.domain.models_v4 import SeatingPlan
from kartograph.core.domain.retention_items import BackupFile

_TIMESTAMP = re.compile(r"(\d{8})T\d+Z")


class BackupFiles:
    """Alle Sicherungen von Plänen und Register auf diesem Rechner."""

    def __init__(self, *roots: Path) -> None:
        """Merkt sich die Sicherungsordner.

        Args:
            roots: Wurzelordner der Sicherungen; müssen nicht existieren.
        """
        self._roots = roots

    def find(self, wanted_day: Callable[[date], bool] = lambda _day: True) -> list[BackupFile]:
        """Liest die Sicherungen, deren Tag gefragt ist.

        Args:
            wanted_day: Filter vor dem Lesen; hält die Prüfung beim Start kurz.
        """
        found = []
        for root in self._roots:
            for path in find_files(root, "*.json", recursive=True):
                if wanted_day(day := _day_of(path)):
                    found.append(_read(path, day))
        return found

    def of_plan(self, plan_id: str, group_id: str) -> list[BackupFile]:
        """Sicherungen eines Plans.

        Args:
            plan_id: ID des Plans.
            group_id: Seine Lerngruppe; leer bei Format v4.
        """
        return [b for b in self.find() if b.plan_id == plan_id and "".join(b.group_ids) == group_id]

    def of_plan_content(self, plan: SeatingPlan) -> list[Path]:
        """Dateien der Sicherungen von *plan* (s. ``of_plan``).

        Args:
            plan: Plan, der gelöscht wird.
        """
        return [backup.path for backup in self.of_plan(plan.plan_id, plan.group_id)]

    def of_group_register(self, group_id: str) -> list[BackupFile]:
        """Sicherungen des Registers, in denen die Lerngruppe steht.

        Args:
            group_id: ID der Lerngruppe.
        """
        return [b for b in self.find() if b.is_readable and not b.plan_id and group_id in b.group_ids]

    @staticmethod
    def delete(paths: Iterable[Path]) -> None:
        """Löscht Dateien und die dadurch leeren Ordner; deren Namen nennen oft die Lerngruppe.

        Args:
            paths: Dateien aus ``find``; schon fehlende sind in Ordnung.
        """
        for path in paths:
            delete_file(path, missing_ok=True)
            for folder in (path.parent, path.parent.parent):
                if not delete_empty_dir(folder, missing_ok=True):
                    break


def _day_of(path: Path) -> date:
    """Tag einer Sicherung: Zeitstempel im Namen, bei Originalkopien die letzte Änderung."""
    match = _TIMESTAMP.fullmatch(path.stem)
    if match is not None:
        try:
            return datetime.strptime(match.group(1), "%Y%m%d").date()
        except ValueError:
            pass
    return modified_on(path)


def modified_on(path: Path) -> date:
    """Tag der letzten Änderung einer Datei; heute, falls sie gerade verschwunden ist.

    Args:
        path: Datei.
    """
    entry = file_entry(path)
    return date.fromtimestamp(entry.mtime_ns / 1e9) if entry is not None else date.today()


def _read(path: Path, day: date) -> BackupFile:
    """Ordnet eine Sicherung zu; Unlesbares oder Fremdes bleibt ohne Zuordnung."""
    try:
        payload = read_json(path)
        if "persons" in payload:
            return BackupFile(path, day, group_ids=frozenset(str(raw["group_id"]) for raw in payload["groups"]))
        group_id = str(payload.get("group_id") or "")
        return BackupFile(
            path,
            day,
            plan_id=str(payload["plan_id"]),
            group_ids=frozenset({group_id} if group_id else ()),
            courses=frozenset(f"{raw['subject']} {raw['term']}" for raw in payload.get("course_books") or ()),
        )
    except (FileServiceError, AttributeError, KeyError, TypeError):
        return BackupFile(path, day, is_readable=False)
