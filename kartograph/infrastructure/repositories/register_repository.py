"""Register-Datei ``<Planordner>/Register/lerngruppen.json`` lesen und ändern.

Der Unterordner ist nötig, weil ``list_plans`` jede ``*.json`` direkt im
Planordner als Plan liest. Geändert wird nur über :meth:`JsonRegisterRepository.update`:
frisch lesen, die eine Änderung anwenden, atomar ersetzen. So geht nichts
verloren, was der zweite Rechner oder eine andere Lerngruppe inzwischen schrieb.

GRENZE: Schreiben zwei Rechner innerhalb derselben Synchronisation, entscheidet
das Sync-Programm (Konfliktkopie); das kann Kartograph nicht erkennen.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import TypeVar

from bw_gui.files import FileMissingError, FileParseError, FileServiceError, atomic_write_json, read_json

from kartograph.core.domain.register import Register
from kartograph.infrastructure.repositories.plan_backup import PlanBackupWriter
from kartograph.infrastructure.repositories.register_codec import (
    RegisterFormatError,
    deserialize_register,
    serialize_register,
)

ResultT = TypeVar("ResultT")

REGISTER_DIRNAME = "Register"
REGISTER_FILENAME = "lerngruppen.json"


def register_path(plans_dir: Path) -> Path:
    """Pfad der Registerdatei zu einem Planordner (einzige Stelle, die ihn bildet).

    Args:
        plans_dir: Normaler Planordner.
    """
    return plans_dir / REGISTER_DIRNAME / REGISTER_FILENAME


class JsonRegisterRepository:
    """Liest und ändert das Register eines Planordners."""

    def __init__(self, backup: PlanBackupWriter, *, on_backup_error: Callable[[FileServiceError], None]) -> None:
        """Verdrahtet Sicherung und Fehlermeldung.

        Args:
            backup: Schreibt Snapshots; braucht einen eigenen Wurzelordner, damit
                ein Plan namens „lerngruppen“ nicht dieselbe Rotation teilt.
            on_backup_error: Erhält Fehler der Sicherung nach erfolgreichem Schreiben.
        """
        self._backup = backup
        self._on_backup_error = on_backup_error

    def load(self, plans_dir: Path) -> Register:
        """Liest das Register; ohne Datei ist es leer.

        Args:
            plans_dir: Normaler Planordner.

        Raises:
            FileParseError: Die Datei ist beschädigt oder hat ein anderes Format.
                Sie gilt nie als leer.
            FileServiceError: Die Datei ist nicht lesbar.
        """
        path = register_path(plans_dir)
        try:
            return deserialize_register(read_json(path))
        except FileMissingError:
            return Register()
        except RegisterFormatError as error:
            raise FileParseError(f"„{path.name}“ ist kein lesbares Register: {error}.", path=path) from error

    def update(
        self, plans_dir: Path, change: Callable[[Register], tuple[Register, ResultT]]
    ) -> tuple[Register, ResultT]:
        """Wendet eine Änderung auf den frisch gelesenen Stand an und speichert ihn.

        Args:
            plans_dir: Normaler Planordner.
            change: Reine Funktion; liefert das neue Register und ihr Ergebnis.
                Unverändertes wird nicht geschrieben.

        Returns:
            Das gespeicherte Register und das Ergebnis von *change*.

        Raises:
            RegisterError: *change* lehnt ab; die Datei bleibt, wie sie war.
            FileServiceError: Lesen oder Schreiben scheiterte.
        """
        current = self.load(plans_dir)
        changed, result = change(current)
        if changed != current:
            path = register_path(plans_dir)
            payload = serialize_register(changed)
            atomic_write_json(path, payload)
            try:
                self._backup.write_backup(path, payload)
            except FileServiceError as error:
                self._on_backup_error(error)
        return changed, result
