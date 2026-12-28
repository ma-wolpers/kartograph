"""Baut das Plan-Repository samt Register; einzige Verdrahtung für Programm, Tests und Benchmarks."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from bw_gui.files import FileServiceError

from kartograph.core.usecases.register_usecases import NamesNotTransferredError
from kartograph.infrastructure.repositories.plan_backup import PlanBackupWriter
from kartograph.infrastructure.repositories.plan_register_sync import PlanRegisterSync
from kartograph.infrastructure.repositories.register_repository import JsonRegisterRepository
from kartograph.infrastructure.repositories.v4.json_plan_repository_v4 import JsonSeatingPlanRepositoryV4

REGISTER_BACKUP_DIRNAME = "register-backups"


def build_plan_repository(
    backup_root: Path,
    *,
    on_backup_error: Callable[[FileServiceError], None],
    on_names_not_transferred: Callable[[NamesNotTransferredError], None],
) -> JsonSeatingPlanRepositoryV4:
    """Verdrahtet Pläne, Register und beide Sicherungsordner.

    Die Register-Sicherungen liegen neben *backup_root*, nicht darin: Ein Plan
    namens „lerngruppen“ teilte sich sonst die Rotation mit dem Register.

    Args:
        backup_root: Ordner der Plan-Sicherungen.
        on_backup_error: Meldet Sicherungen, die nach dem Speichern scheiterten.
        on_names_not_transferred: Meldet Namen, die das Register nicht übernahm.
    """
    registers = JsonRegisterRepository(
        PlanBackupWriter(backup_root.with_name(REGISTER_BACKUP_DIRNAME)), on_backup_error=on_backup_error
    )
    return JsonSeatingPlanRepositoryV4(
        PlanBackupWriter(backup_root),
        PlanRegisterSync(registers, on_names_not_transferred=on_names_not_transferred),
        on_backup_error=on_backup_error,
    )
