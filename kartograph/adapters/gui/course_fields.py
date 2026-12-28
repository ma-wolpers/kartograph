"""Eingabefelder für einen Kurs: Fach, Stufe, Halbjahr (Dialog „Neuer Kurs“ und Übernahme-Assistent)."""

from __future__ import annotations

from datetime import date

from stammbuch.learning_group import parse_grade_level
from stammbuch.school_term import SchoolTerm
from stammbuch.subjects import COURSE_SUBJECT_TO_SHORT

from kartograph.core.domain.plan_course import PlanCourse
from bw_gui.runtime import ui
from bw_gui.runtime import widgets as tui
from bw_gui.widgets import RadioGroup


def term_label(term: SchoolTerm) -> str:
    """Halbjahr für Menschen, z. B. ``26-2 (1. Halbjahr 2026/27)``.

    Args:
        term: Halbjahr eines Kurses.
    """
    return f"{term} ({term.school_half}. Halbjahr {term.school_year})"


class CourseFields:
    """Baut die drei Felder untereinander und liest sie geprüft aus."""

    def __init__(
        self, parent: ui.Widget, *, subject_short: str, grade_level: int | None, term: SchoolTerm, past_terms: int
    ) -> None:
        """Legt die Felder in *parent* an.

        Args:
            parent: Rahmen, in den gepackt wird.
            subject_short: Vorausgewähltes Fachkürzel oder leer.
            grade_level: Vorausgefüllte Stufe.
            term: Vorausgewähltes Halbjahr.
            past_terms: Wie viele Halbjahre vor dem laufenden wählbar sind.
        """
        self._subject_var = ui.StringVar(value=subject_short)
        self.subjects = RadioGroup(
            parent, title="Fach", variable=self._subject_var,
            options=[(short, name) for name, short in COURSE_SUBJECT_TO_SHORT.items()],
        )
        self.subjects.pack(anchor="w", pady=(0, 10))
        self.grade_var = ui.StringVar(value="" if grade_level is None else str(grade_level))
        tui.Label(parent, text="Stufe").pack(anchor="w")
        tui.Entry(parent, textvariable=self.grade_var, width=6).pack(anchor="w", pady=(2, 10))
        current = SchoolTerm.containing(date.today())
        terms = sorted({term, *(current.shifted(step) for step in range(-past_terms, 2))}, key=lambda t: (t.year, t.half))
        self._terms = {term_label(choice): choice for choice in terms}
        self._term_var = ui.StringVar(value=term_label(term))
        tui.Label(parent, text="Halbjahr").pack(anchor="w")
        tui.Combobox(parent, textvariable=self._term_var, values=list(self._terms), state="readonly", width=30).pack(
            anchor="w", pady=(2, 10)
        )

    def read(self) -> tuple[PlanCourse, int]:
        """Kurs und Stufe.

        Raises:
            ValueError: Fach oder Stufe fehlt oder ist unbrauchbar; der Text ist für die Oberfläche.
        """
        course = PlanCourse(self._subject_var.get(), self._terms[self._term_var.get()])
        if not course.is_assigned:
            raise ValueError("Bitte wähle ein Fach.")
        return course, parse_grade_level(self.grade_var.get())
