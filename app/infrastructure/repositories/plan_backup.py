"""Backup-Schreiber für Sitzplandateien.

Sichert Pläne als versionierte Snapshots unter einem Sicherungsordner, den die
Composition-Root aus dem Nutzer-Datenordner bildet (``AppPaths``, Windows:
``%APPDATA%/Kartograph/backups``). Ältere Snapshots werden automatisch rotiert,
sobald das Limit pro Plan überschritten wird.

Fehler werden nie verschluckt (bw-gui-Entscheidung 45): Dieses Modul wirft
``FileServiceError``; ob ein Fehler das Speichern abbricht (Originalsicherung vor
der Notenumstellung) oder nur gemeldet wird (Snapshot nach dem Speichern),
entscheidet das Plan-Repository.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from bw_gui.files import (
    FileAlreadyExistsError,
    OnExisting,
    atomic_write_json,
    copy_file,
    delete_file,
    find_files,
)


class PlanBackupWriter:
    """Schreibt Backup-Snapshots von Sitzplandaten auf die Festplatte.

    Snapshots werden als Zeitstempel-benannte JSON-Dateien in einem
    planspezifischen Unterverzeichnis gespeichert. Pro Plan werden maximal
    ``_BACKUP_LIMIT_PER_PLAN`` Snapshots aufbewahrt; ältere werden gelöscht.
    """

    _BACKUP_LIMIT_PER_PLAN = 20

    def __init__(self, root_dir: Path) -> None:
        """Merkt sich den Sicherungsordner.

        Args:
            root_dir: Wurzel aller Sicherungen (muss nicht existieren; wird beim
                ersten Schreiben angelegt).
        """
        self.root_dir = root_dir

    def keep_original(self, plan_path: Path, label: str) -> None:
        """Bewahrt die Plandatei unverändert auf, bevor sie in einem neuen Format überschrieben wird.

        Liegt in ``<root_dir>/<plan_stem>/<label>/`` und damit außerhalb der
        Rotation von :meth:`write_backup`. Eine vorhandene Kopie bleibt bestehen
        (``OnExisting.REFUSE``); Inhalt und Zeitstempel werden mitkopiert.

        Args:
            plan_path: Zu sichernde Plandatei.
            label: Name des Unterordners (Anlass der Sicherung).

        Raises:
            FileServiceError: Die Kopie konnte nicht angelegt werden.
        """
        target = self.root_dir / plan_path.stem / label / plan_path.name
        try:
            copy_file(plan_path, target, on_existing=OnExisting.REFUSE)
        except FileAlreadyExistsError:
            return

    def write_backup(self, plan_path: Path, payload: dict) -> None:
        """Schreibt einen Snapshot von *payload* und rotiert ältere Snapshots dieses Plans.

        Der Snapshot liegt in ``<root_dir>/<plan_stem>/<Zeitstempel>.json`` und hat
        dasselbe Dateiformat wie die Plandatei. Danach bleiben die neuesten
        ``_BACKUP_LIMIT_PER_PLAN`` Snapshots stehen.

        Args:
            plan_path: Pfad der Plandatei (Dateiname dient als Backup-Ordnername).
            payload: Serialisiertes Plan-Dict (bereits JSON-kompatibel).

        Raises:
            FileServiceError: Snapshot oder Rotation scheiterte (z. B. Ordner
                schreibgeschützt, Datenträger voll).
        """
        backup_dir = self.root_dir / plan_path.stem
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        atomic_write_json(backup_dir / f"{timestamp}.json", payload)

        backups = sorted(find_files(backup_dir, "*.json"), key=lambda p: p.name, reverse=True)
        for stale in backups[self._BACKUP_LIMIT_PER_PLAN:]:
            delete_file(stale, missing_ok=True)
