"""Schreibt eine Übernahme: alter Plan ins Archiv, Lerngruppe und Plan im heutigen Format.

Reihenfolge so, dass ein Abbruch an jeder Stelle nichts verliert: erst sichern,
dann Register und neuer Plan, beides zurücklesen und vergleichen, zuletzt die alte Datei entfernen. Bleibt sie liegen,
steht der alte Plan weiter in der Liste, und ein zweiter Versuch meldet den schon
vorhandenen Kurs.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from bw_gui.files import OnExisting, copy_file, delete_file, query

from kartograph.core.domain.models_v4 import SeatingPlan
from kartograph.core.domain.plan_names import plan_names
from kartograph.core.domain.register import GroupKind, RegisterError
from kartograph.infrastructure.repositories.plan_backup import PlanBackupWriter
from kartograph.infrastructure.repositories.plan_groups import PlanGroups
from kartograph.infrastructure.repositories.v5.plan_codec_v5 import serialize_plan_v5

TAKEOVER_LABEL = "vor-uebernahme"
"""Anlass der Originalsicherung und Namenszusatz der Datei im Archiv."""


class PlanTakeover:
    """Bringt einen fertig zusammengeführten Plan samt Lerngruppe auf die Festplatte."""

    def __init__(
        self,
        backup: PlanBackupWriter,
        groups: PlanGroups,
        *,
        archive_dir: Callable[[Path], Path],
        file_stem: Callable[[str], str],
        save_plan: Callable[[SeatingPlan, Path], None],
        load_plan: Callable[[Path], SeatingPlan],
    ) -> None:
        """Verdrahtet die Teile des Plan-Repositorys.

        Args:
            backup: Bewahrt die Originale außerhalb der Rotation auf.
            groups: Lerngruppen im Register.
            archive_dir: Archivordner zu einem Planordner.
            file_stem: Dateiname ohne Endung zu einem Anzeigenamen.
            save_plan: Speicherweg des Repositorys (Register, Plandatei, Snapshot).
            load_plan: Liest eine Plandatei samt Namen; damit wird das Ergebnis geprüft.
        """
        self._backup = backup
        self._groups = groups
        self._archive_dir = archive_dir
        self._file_stem = file_stem
        self._save_plan = save_plan
        self._load_plan = load_plan

    def store(
        self, source_path: Path, plan: SeatingPlan, *, target_path: Path | None, group_name: str, kind: GroupKind
    ) -> Path:
        """Speichert *plan* und legt den alten Plan ins Archiv.

        Args:
            source_path: Alter Plan (Format v4) im normalen Planordner.
            plan: Ergebnis der Übernahme.
            target_path: Vorhandener Plan der Lerngruppe; ``None`` legt sie neu an.
            group_name: Name der Lerngruppe (nur beim Anlegen benutzt).
            kind: Art der Lerngruppe (nur beim Anlegen benutzt).

        Returns:
            Plandatei der Lerngruppe.

        Raises:
            RegisterError: Der Plan ist schon übernommen, der Name unbrauchbar oder vergeben, oder
                das Geschriebene stimmt nicht mit *plan* überein (alte Datei bleibt dann liegen).
            FileServiceError: Eine Datei ließ sich nicht sichern, schreiben oder entfernen.
        """
        if self._groups.group_id_of(source_path):
            raise RegisterError("Dieser Plan gehört schon zu einer Lerngruppe.")
        plans_dir = source_path.parent
        for path in (source_path, target_path):
            if path is not None:
                self._backup.keep_original(path, TAKEOVER_LABEL)
        if target_path is None:
            target_path = _free_path(plans_dir, self._file_stem(group_name), usable=source_path)
            group = self._groups.claim(plans_dir, target_path, group_name, kind)
            plan.group_id, plan.meta.name = group.group_id, group.name
        archived = _free_path(self._archive_dir(plans_dir), f"{source_path.stem}-{TAKEOVER_LABEL}")
        copy_file(source_path, archived, on_existing=OnExisting.REFUSE)
        self._save_plan(plan, target_path)
        if not _same_content(self._load_plan(target_path), plan):
            raise RegisterError(f"Die Übernahme ist unvollständig. Der alte Plan liegt im Archiv: {archived.name}")
        if target_path != source_path:
            delete_file(source_path)
        return target_path


def _same_content(stored: SeatingPlan, plan: SeatingPlan) -> bool:
    """Ob Namen und Notenbücher auf der Festplatte denen von *plan* entsprechen.

    Verglichen wird die gespeicherte Form: Leere Dokutage schreibt das Format
    absichtlich nicht, ihr Fehlen ist kein Verlust.

    Args:
        stored: Zurückgelesener Plan.
        plan: Plan, der gespeichert werden sollte.
    """
    books, expected = (serialize_plan_v5(p)["course_books"] for p in (stored, plan))
    return plan_names(stored) == plan_names(plan) and books == expected


def _free_path(directory: Path, stem: str, *, usable: Path | None = None) -> Path:
    """Erste freie Datei ``stem.json``, ``stem-2.json``, … in *directory*.

    Args:
        directory: Ordner.
        stem: Gewünschter Dateiname ohne Endung.
        usable: Vorhandene Datei, die ersetzt werden darf.
    """
    number, path = 1, directory / f"{stem}.json"
    while query.exists(path) and path != usable:
        number += 1
        path = directory / f"{stem}-{number}.json"
    return path
