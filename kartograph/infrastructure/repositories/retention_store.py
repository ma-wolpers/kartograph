"""Datei ``<Planordner>/Register/loeschfristen.json``: Zurückstellungen, Protokoll, unterbrochene Löschläufe.

Neben dem Register, damit sie mit den Plänen auf den zweiten Rechner wandert.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path

from stammbuch.retention_ledger import RetentionLedger

from bw_gui.files import FileMissingError, FileParseError, atomic_write_json, read_json

from kartograph.core.domain.retention_items import RetentionKind
from kartograph.infrastructure.repositories.register_repository import REGISTER_DIRNAME

RETENTION_FILENAME = "loeschfristen.json"


@dataclass(frozen=True, slots=True)
class PendingDeletion:
    """Merker eines begonnenen Löschvorgangs; verschwindet mit dessen Abschluss.

    Attributes:
        key: Schlüssel des Eintrags.
        kind: Art des Eintrags.
        file: Plandatei relativ zum Planordner.
        plan_id: ID des Plans, um seine Sicherungen zu finden.
        group_id: Lerngruppe, leer bei Format v4.
        courses: Betroffene Kurse (``PlanCourse.label``).
        leftovers: Dateien im Ordner ``Verwuerfelt``, die dabei entstehen.
        is_ready: Ob sie vollständig geschrieben sind. Erst dann wird gelöscht.
    """

    key: str
    kind: RetentionKind
    file: str
    plan_id: str
    group_id: str
    courses: tuple[str, ...]
    leftovers: tuple[str, ...]
    is_ready: bool = False


@dataclass(frozen=True, slots=True)
class RetentionRecord:
    """Inhalt der Datei.

    Attributes:
        ledger: Zurückstellungen und Protokoll.
        pending: Unterbrochene Löschvorgänge.
    """

    ledger: RetentionLedger = RetentionLedger()
    pending: tuple[PendingDeletion, ...] = ()


def load_record(plans_dir: Path) -> RetentionRecord:
    """Liest die Datei; ohne Datei ist nichts zurückgestellt.

    Args:
        plans_dir: Normaler Planordner.

    Raises:
        FileParseError: Die Datei ist beschädigt. Sie gilt nie als leer, sonst stünden
            zurückgestellte Daten zum Löschen an.
        FileServiceError: Die Datei ist nicht lesbar.
    """
    path = _path(plans_dir)
    try:
        payload = read_json(path)
        return RetentionRecord(
            RetentionLedger.from_dict(payload), tuple(_read_pending(raw) for raw in payload.get("pending", []))
        )
    except FileMissingError:
        return RetentionRecord()
    except (AttributeError, KeyError, TypeError, ValueError) as error:
        raise FileParseError(f"„{path.name}“ ist beschädigt.", path=path) from error


def save_record(plans_dir: Path, record: RetentionRecord) -> None:
    """Schreibt die Datei atomar.

    Args:
        plans_dir: Normaler Planordner.
        record: Neuer Stand.
    """
    pending = [{**asdict(entry), "kind": entry.kind.value} for entry in record.pending]
    atomic_write_json(_path(plans_dir), {**record.ledger.to_dict(), "pending": pending})


def _path(plans_dir: Path) -> Path:
    """Pfad der Datei zu einem Planordner."""
    return plans_dir / REGISTER_DIRNAME / RETENTION_FILENAME


def _read_pending(raw: dict) -> PendingDeletion:
    """Liest einen Merker."""
    lists = {name: tuple(raw[name]) for name in ("courses", "leftovers")}
    return PendingDeletion(**{**raw, **lists, "kind": RetentionKind(raw["kind"])})
