"""Kurs innerhalb eines Plans: Fach und Halbjahr, der Schlüssel eines Notenbuchs.

Der Plan gehört zu genau einer Lerngruppe. Ihr Name steht nur im Register und
wird hier nicht wiederholt; erst zusammen ergeben beide den programmweiten
Kursschlüssel (``PlanCourse.key``), z. B. ``Mat gr6 26-2``.
"""

from __future__ import annotations

from dataclasses import dataclass

from stammbuch.course_key import CourseKey
from stammbuch.school_term import SchoolTerm


@dataclass(frozen=True, slots=True)
class PlanCourse:
    """Ein Kurs der Lerngruppe eines Plans.

    Attributes:
        subject_short: Fachkürzel, z. B. ``Mat``; leer nur bei ``UNASSIGNED_COURSE``.
        term: Halbjahr; ``None`` nur bei ``UNASSIGNED_COURSE``.
    """

    subject_short: str
    term: SchoolTerm | None

    @property
    def is_assigned(self) -> bool:
        """Ob Fach und Halbjahr bekannt sind (nicht so bei Plänen vor Format v5)."""
        return bool(self.subject_short) and self.term is not None

    def key(self, group_name: str) -> CourseKey:
        """Der programmweite Kursschlüssel.

        Args:
            group_name: Name der Lerngruppe aus dem Register.

        Raises:
            ValueError: Der Kurs ist noch nicht zugeordnet.
        """
        if self.term is None:
            raise ValueError("Diesem Notenbuch ist noch kein Kurs zugeordnet.")
        return CourseKey(self.subject_short, group_name, self.term)

    def label(self) -> str:
        """Anzeigetext innerhalb der Lerngruppe, z. B. ``Mat 26-2``; leer ohne Zuordnung."""
        return f"{self.subject_short} {self.term}" if self.is_assigned else ""


UNASSIGNED_COURSE = PlanCourse("", None)
"""Kurs des einzigen Notenbuchs eines Plans im Format v4, der noch kein Fach und Halbjahr nennt."""

NO_COURSE_MESSAGE = "Erst einen Kurs wählen"
"""Hinweis, wenn Noten oder Tagesdoku ohne gewählten Kurs geändert werden sollen."""

OLD_PLAN_MESSAGE = "Alter Plan, nur zum Ansehen. Zum Bearbeiten erst in eine Lerngruppe übernehmen (Menü Datei)."
"""Hinweis, wenn ein Plan im Format v4 geändert werden soll."""
