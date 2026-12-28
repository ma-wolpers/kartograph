"""Überträgt Namensänderungen eines geöffneten Plans ins Register.

Merkt sich je Lerngruppe, welche Namen beim Öffnen oder letzten Speichern galten, und
gibt beim Speichern nur den Unterschied weiter (``merge_group_edit``). Ein Plan,
an dem kein Name geändert wurde, rührt das Register nicht an.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from kartograph.core.domain.models_v4 import SeatingPlan
from kartograph.core.domain.plan_names import plan_names
from kartograph.core.domain.register import PersonName, Register
from kartograph.core.domain.student_id import StudentId
from kartograph.core.usecases.register_usecases import NamesNotTransferredError, merge_group_edit
from kartograph.infrastructure.repositories.register_repository import JsonRegisterRepository, ResultT


class PlanRegisterSync:
    """Hält den Vergleichsstand der geöffneten Pläne (nur im Speicher)."""

    def __init__(
        self, registers: JsonRegisterRepository, *, on_names_not_transferred: Callable[[NamesNotTransferredError], None]
    ) -> None:
        """Verdrahtet Register und Meldeweg.

        Args:
            registers: Zugriff auf die Registerdatei.
            on_names_not_transferred: Erhält Namen, die nicht übernommen wurden, weil die
                Person inzwischen anderswo anders umbenannt wurde.
        """
        self._registers = registers
        self._on_names_not_transferred = on_names_not_transferred
        self._synced: dict[str, dict[StudentId, PersonName]] = {}

    def update_register(self, plans_dir: Path, change: Callable[[Register], tuple[Register, ResultT]]) -> ResultT:
        """Ändert das Register und liefert das Ergebnis (s. ``JsonRegisterRepository.update``).

        Args:
            plans_dir: Normaler Planordner.
            change: Reine Änderung aus ``register_usecases``.
        """
        return self._registers.update(plans_dir, change)[1]

    def load_register(self, plans_dir: Path) -> Register:
        """Liest das Register zu *plans_dir* (s. ``JsonRegisterRepository.load``).

        Args:
            plans_dir: Normaler Planordner.
        """
        return self._registers.load(plans_dir)

    def remember(self, plan: SeatingPlan) -> None:
        """Nimmt die Namen des gerade geöffneten *plan* als Vergleichsstand.

        Args:
            plan: Frisch geladener Plan. Nur beim Öffnen aufrufen: Ein Laden für
                die Planliste würde sonst den Stand eines offenen Plans verschieben.
        """
        if plan.group_id:  # an old plan has nothing in the register yet: its takeover must transfer every name
            self._synced[plan.group_id] = plan_names(plan)

    def drop(self, group_id: str) -> None:
        """Vergisst die Namen einer gelöschten Lerngruppe.

        Args:
            group_id: ID der Lerngruppe.
        """
        self._synced.pop(group_id, None)

    def transfer(self, plan: SeatingPlan, plans_dir: Path) -> None:
        """Schreibt die seit dem Vergleichsstand geänderten Namen und Mitglieder ins Register.

        Ohne Vergleichsstand (Plan nie geöffnet) gelten alle Namen als neu; das
        Zusammenführen lässt gleiche unberührt.

        Args:
            plan: Zu speichernder Plan mit Lerngruppe.
            plans_dir: Normaler Planordner.

        Raises:
            RegisterError: Die Lerngruppe gibt es nicht mehr.
            FileServiceError: Das Register ist nicht les- oder schreibbar.
        """
        before, after = self._synced.get(plan.group_id, {}), plan_names(plan)
        if before == after:
            return
        _register, conflicts = self._registers.update(
            plans_dir, lambda register: merge_group_edit(register, plan.group_id, before, after)
        )
        self._synced[plan.group_id] = after
        if conflicts:
            self._on_names_not_transferred(NamesNotTransferredError(conflicts))
