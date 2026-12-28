"""Hält Lerngruppen im Register und ihre Plandateien zusammen.

Umbenennen, Duplizieren und Löschen betreffen immer beides. Reihenfolge überall:
Beim Anlegen und Ändern zuerst das Register, beim Löschen zuerst die Plandatei.
Bricht es dazwischen ab, bleibt höchstens eine Lerngruppe ohne Plan übrig; legt
man sie unter demselben Namen neu an, bekommt sie wieder einen.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from bw_gui.files import find_files, read_json_or_default

from kartograph.core.domain.register import GroupKind, LearningGroup, PersonName, Register, RegisterError
from kartograph.core.domain.student_id import StudentId
from kartograph.core.usecases.register_usecases import (
    copy_group,
    create_group,
    delete_group,
    find_group,
    rename_group,
    restore_group,
)
from kartograph.infrastructure.repositories.plan_register_sync import PlanRegisterSync


class PlanGroups:
    """Änderungen an Lerngruppen, die auch eine Plandatei betreffen."""

    def __init__(self, names: PlanRegisterSync, *, plan_dirs: Callable[[Path], tuple[Path, ...]]) -> None:
        """Verdrahtet Register und Ordner.

        Args:
            names: Zugang zum Register.
            plan_dirs: Alle Ordner mit Plandateien zu einem Planordner (er selbst und sein Archiv).
        """
        self._names = names
        self._plan_dirs = plan_dirs

    def group_id_of(self, plan_path: Path) -> str:
        """Lerngruppe einer Plandatei; leer bei Format v4, fehlender oder unlesbarer Datei.

        Args:
            plan_path: Plandatei.
        """
        payload = read_json_or_default(plan_path, {}, tolerate={"missing", "unreadable", "invalid"})
        return str(payload.get("group_id") or "") if isinstance(payload, dict) else ""

    def group_of(self, plans_dir: Path, plan_path: Path) -> LearningGroup | None:
        """Lerngruppe einer Plandatei, wie sie im Register steht, sonst ``None``.

        Args:
            plans_dir: Normaler Planordner.
            plan_path: Plandatei.
        """
        group_id = self.group_id_of(plan_path)
        return self._names.load_register(plans_dir).group_by_id(group_id) if group_id else None

    def claim(self, plans_dir: Path, plan_path: Path, name: str, kind: GroupKind) -> LearningGroup:
        """Liefert die Lerngruppe für einen neuen Plan: eine ohne Plan oder eine neu angelegte.

        Args:
            plans_dir: Normaler Planordner.
            plan_path: Künftige Plandatei; eine vorhandene wird samt Lerngruppe ersetzt.
            name: Gewünschter Name.
            kind: Art, falls die Lerngruppe neu entsteht.

        Raises:
            RegisterError: Name unbrauchbar oder von einer Lerngruppe mit Plan belegt.
        """

        def change(register: Register) -> tuple[Register, LearningGroup]:
            """Ersetzt die alte Lerngruppe und nimmt eine vorhandene ohne Plan oder legt sie an."""
            register = self._without_group_at(register, plans_dir, plan_path)
            known = find_group(register, name)
            if known is not None and not self._has_plan(plans_dir, known.group_id):
                return register, known
            if known is not None and not self._has_plan_in(plans_dir, known.group_id):
                raise _archived_error(known)
            return create_group(register, name, kind)

        return self._names.update_register(plans_dir, change)

    def plan_path(self, plans_dir: Path, name: str) -> Path | None:
        """Plandatei der Lerngruppe *name*; ``None``, wenn es sie nicht gibt oder sie keinen Plan hat.

        Args:
            plans_dir: Normaler Planordner.
            name: Name, Schreibweise wie eingegeben.

        Raises:
            RegisterError: Ihr Plan liegt im Archiv.
        """
        group = find_group(self._names.load_register(plans_dir), name)
        if group is None or not self._has_plan(plans_dir, group.group_id):
            return None
        for path in find_files(plans_dir, "*.json"):
            if self.group_id_of(path) == group.group_id:
                return path
        raise _archived_error(group)

    def rename(self, plans_dir: Path, source: Path, target: Path, name: str) -> None:
        """Benennt die Lerngruppe von *source* um; eine andere unter *target* wird ersetzt.

        Args:
            plans_dir: Normaler Planordner.
            source: Plandatei der Lerngruppe.
            target: Künftiger Dateiname (darf *source* sein).
            name: Neuer Name.

        Raises:
            RegisterError: Lerngruppe unbekannt, Name unbrauchbar oder vergeben.
        """
        group_id = self.group_id_of(source)

        def change(register: Register) -> tuple[Register, None]:
            """Macht bei Bedarf den Namen frei und benennt dann um."""
            if target != source:
                register = self._without_group_at(register, plans_dir, target)
            return rename_group(register, group_id, name), None

        self._names.update_register(plans_dir, change)

    def copy(self, plans_dir: Path, source: Path, target: Path, name: str) -> LearningGroup:
        """Legt zu *source* eine zweite Lerngruppe mit denselben Personen an.

        Args:
            plans_dir: Normaler Planordner.
            source: Plandatei der Vorlage.
            target: Künftige Plandatei; eine vorhandene wird samt Lerngruppe ersetzt.
            name: Name der neuen Lerngruppe.

        Raises:
            RegisterError: Vorlage unbekannt, Name unbrauchbar oder vergeben.
        """
        group_id = self.group_id_of(source)
        return self._names.update_register(
            plans_dir, lambda r: copy_group(self._without_group_at(r, plans_dir, target), group_id, name)
        )

    def forget(self, plans_dir: Path, group_id: str) -> None:
        """Entfernt eine Lerngruppe, zu der es keine Plandatei mehr gibt, samt ihren Personen.

        Args:
            plans_dir: Normaler Planordner.
            group_id: Lerngruppe der gelöschten Datei; leer tut nichts.
        """
        if group_id and not self._has_plan(plans_dir, group_id):
            self._names.update_register(plans_dir, lambda r: (_without(r, group_id), None))
            self._names.drop(group_id)

    def restore(self, plans_dir: Path, group: LearningGroup, names: dict[StudentId, PersonName]) -> None:
        """Stellt eine gelöschte Lerngruppe wieder her (Undo des Löschens).

        Args:
            plans_dir: Normaler Planordner.
            group: Lerngruppe vor dem Löschen.
            names: Namen ihrer Mitglieder.

        Raises:
            RegisterError: Der Name ist inzwischen vergeben.
        """
        self._names.update_register(plans_dir, lambda r: (restore_group(r, group, names), None))

    def _without_group_at(self, register: Register, plans_dir: Path, plan_path: Path) -> Register:
        """Register ohne die Lerngruppe der Datei *plan_path*, sofern keine andere Datei sie nutzt."""
        group_id = self.group_id_of(plan_path)
        return register if self._has_plan(plans_dir, group_id, ignoring=plan_path) else _without(register, group_id)

    def _has_plan(self, plans_dir: Path, group_id: str, *, ignoring: Path | None = None) -> bool:
        """Ob eine Plandatei (auch im Archiv) zu *group_id* gehört.

        Args:
            plans_dir: Normaler Planordner.
            group_id: Gesuchte Lerngruppe.
            ignoring: Datei, die nicht zählt.
        """
        return any(self._has_plan_in(d, group_id, ignoring=ignoring) for d in self._plan_dirs(plans_dir))

    def _has_plan_in(self, directory: Path, group_id: str, *, ignoring: Path | None = None) -> bool:
        """Wie ``_has_plan``, aber nur in diesem einen Ordner."""
        files = find_files(directory, "*.json")
        return any(path != ignoring and self.group_id_of(path) == group_id for path in files)


def _archived_error(group: LearningGroup) -> RegisterError:
    """Meldung, wenn der Name zu einer archivierten Lerngruppe gehört."""
    return RegisterError(
        f"Die Lerngruppe „{group.name}“ liegt im Archiv. Benenne sie dort um oder lösche sie, "
        "dann ist der Name wieder frei."
    )


def _without(register: Register, group_id: str) -> Register:
    """Register ohne die Lerngruppe; unverändert, wenn es sie nicht gibt."""
    return register if register.group_by_id(group_id) is None else delete_group(register, group_id)
