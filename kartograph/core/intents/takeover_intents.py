"""Intent für die Übernahme eines alten Plans in eine Lerngruppe."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from kartograph.core.domain.plan_course import PlanCourse
from kartograph.core.domain.register import GroupKind
from kartograph.core.domain.student_id import StudentId
from kartograph.core.intents.base import Intent


@dataclass(frozen=True)
class TakeOverPlanIntent(Intent):
    """Macht aus dem alten Plan *source_path* einen Kurs der Lerngruppe *group_name*.

    Attributes:
        source_path: Plandatei im Format v4.
        group_name: Vorhandene oder neue Lerngruppe.
        kind: Art, falls sie neu entsteht.
        course: Kurs, zu dem Noten und Tagesdoku gehören.
        grade_level: Jahrgangsstufe.
        persons: Person des alten Plans → Person des Registers (``None`` = neu).
        answers: Antwort je Widerspruch (``TakeoverConflict.key`` → Wert).
        use_incoming_seats: ``True`` nimmt die Sitzordnung des alten Plans.
    """

    source_path: Path
    group_name: str
    kind: GroupKind
    course: PlanCourse
    grade_level: int | None
    persons: Mapping[StudentId, StudentId | None]
    answers: Mapping[tuple[str, ...], str] = field(default_factory=dict)
    use_incoming_seats: bool = False
