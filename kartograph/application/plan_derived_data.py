"""PlanDerivedData — alle aus dem Plan abgeleiteten Anzeigedaten, einmal pro Inhaltsstand.

Einzige Quelle für Werte, die Raster, Doku-Tabelle und Details aus dem
aktuellen Plan berechnen (neueste Symbole, Abgabenbilanz, Notenlisten/-anzeigen,
Sitzgeometrien, Anzeigenamen). Der Controller hält genau ein Objekt
pro ``content_version``; jede Größe wird erst beim ersten Zugriff berechnet
und danach wiederverwendet. Eine reine Cursorbewegung ändert die
``content_version`` nicht und kostet hier daher nichts. Tk-frei.
"""

from __future__ import annotations

from functools import cached_property
from typing import Mapping

from kartograph.core.domain.models_v4 import SeatingPlan
from kartograph.core.domain.plan_course import PlanCourse
from kartograph.core.domain.student_naming import compute_display_names
from kartograph.core.domain.submission_status import SubmissionStatus
from kartograph.core.domain.table_groups import build_seat_geometries_v4
from kartograph.core.usecases.v4.grade_usecases import (
    collect_grade_value_lists_by_student,
    compute_grade_display_by_student,
    compute_grade_subtotal_display_by_student,
)
from kartograph.core.usecases.v4.submission_usecases import count_submission_statuses_by_student
from kartograph.core.usecases.v4.symbol_usecases import desk_symbols_by_student, summarize_latest_symbols_by_student


class PlanDerivedData:
    """Lazily berechnete Ableitungen eines Plans (unveränderlich für einen Inhaltsstand)."""

    def __init__(self, plan: SeatingPlan, course: PlanCourse | None) -> None:
        """Bindet die Ableitungen an *plan* (wird nicht kopiert und nicht verändert).

        Args:
            plan: Aktueller Plan dieses Inhaltsstands.
            course: Gewählter Kurs; ``None`` lässt alle Noten- und Doku-Werte leer.
        """
        self.plan = plan
        self.course = course
        self._names: dict[tuple[str, bool], dict] = {}
        self._subtotals: dict[str, dict] = {}
        self._submission_counts: dict[tuple[str, ...], dict] = {}

    def submission_counts(self, names: Mapping[SubmissionStatus, str]) -> dict:
        """Abgabenbilanz je Schüler (``count_submission_statuses_by_student``), je Namenszuordnung einmal.

        Args:
            names: Status → gespeicherter Symbolname (aus dem Katalog aufgelöst).
        """
        key = tuple(names[status] for status in SubmissionStatus)
        if key not in self._submission_counts:
            self._submission_counts[key] = count_submission_statuses_by_student(self.plan, self.course, names)
        return self._submission_counts[key]

    @cached_property
    def latest_symbols(self) -> dict:
        """Neueste Symbolstärken je Schüler (``summarize_latest_symbols_by_student``)."""
        return summarize_latest_symbols_by_student(self.plan, self.course)

    @cached_property
    def desk_symbols(self) -> dict:
        """Symbole am Tisch je Schüler, für alle Kurse gleich (``desk_symbols_by_student``)."""
        return desk_symbols_by_student(self.plan)

    @cached_property
    def grade_value_lists(self) -> dict:
        """Alle Notenwerte je Schüler und Kategorie (gemeinsame Basis aller Notenanzeigen)."""
        return collect_grade_value_lists_by_student(self.plan, self.course)

    @cached_property
    def grade_display(self) -> dict:
        """Gesamtnoten-Anzeige je Schüler (inkl. vorläufiger Klammernoten)."""
        return compute_grade_display_by_student(self.plan, self.course, value_lists=self.grade_value_lists)

    @cached_property
    def seat_geometries(self) -> list:
        """Sitzgeometrien inkl. Tischgruppen (``build_seat_geometries_v4``)."""
        return build_seat_geometries_v4(self.plan)

    def subtotal_display(self, category: str) -> dict:
        """Teilnoten-Anzeige je Schüler für *category* (``"schriftlich"``/``"sonstig"``).

        Args:
            category: Notenkategorie.
        """
        if category not in self._subtotals:
            self._subtotals[category] = compute_grade_subtotal_display_by_student(
                self.plan, self.course, category, value_lists=self.grade_value_lists
            )
        return self._subtotals[category]

    def display_names(self, name_format: str, disambiguate: bool) -> dict:
        """Anzeigenamen je Schüler für ein Namensformat (je Format einmal berechnet).

        Args:
            name_format: Namensformat aus den Einstellungen.
            disambiguate: Kollidierende Namen unterscheidbar machen.
        """
        key = (name_format, disambiguate)
        if key not in self._names:
            self._names[key] = compute_display_names(self.plan.classroom.students, name_format, disambiguate)
        return self._names[key]
