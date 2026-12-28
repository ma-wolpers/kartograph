"""Was nach dem Löschen übrig bleiben darf: Noten ohne Namen und die leere Tischanordnung.

Beide Teile kennen weder Lerngruppe noch Person noch einander. Es gibt bewusst
keine Zuordnung zu den alten IDs, auch nicht vorübergehend.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from kartograph.core.domain.models_v4 import GradeCategory, GradeWeighting, ParticipationRating, Seat


@dataclass(frozen=True, slots=True)
class ScrambledColumn:
    """Notenspalte ohne ID und Datum; bekannte Namen im Titel sind ersetzt."""

    title: str
    category: GradeCategory
    weight: float


@dataclass(frozen=True, slots=True)
class ScrambledDay:
    """Beobachtungen einer Person an einem Unterrichtstag, ohne Notiz.

    Attributes:
        number: Laufende Nummer des Tages im Kurs („Tag 1“); das Datum entfällt.
        symbols: Stärke je Symbol (Schlüssel aus ``ScrambledCourse.symbols`` oder dem Katalog).
        participation: Mitarbeit.
    """

    number: int
    symbols: Mapping[str, int]
    participation: ParticipationRating | None


@dataclass(frozen=True, slots=True)
class ScrambledRow:
    """Eine Person ohne Namen und Kürzel; ihre Stelle in der Liste ist zufällig.

    Attributes:
        grades: Note je Spalte in Spaltenreihenfolge.
        days: Nur Tage mit Eintrag.
    """

    grades: tuple[float | None, ...]
    days: tuple[ScrambledDay, ...]


@dataclass(frozen=True, slots=True)
class ScrambledCourse:
    """Notenbuch eines Kurses ohne Personenbezug.

    Attributes:
        subject_short: Fachkürzel; leer bei einem alten Plan.
        term: Halbjahr wie ``26-2``; leer bei einem alten Plan.
        school_year: Schuljahr wie ``2026/27``.
        grade_level: Jahrgangsstufe, falls bekannt.
        grade_scale: ID der Notenskala.
        weighting: Gewichtung der Kategorien.
        columns: Notenspalten.
        symbols: Bedeutung der eigenen Symbole je neuem Schlüssel.
        day_count: Zahl der Unterrichtstage.
        rows: Personen in Zufallsreihenfolge.
    """

    subject_short: str
    term: str
    school_year: str
    grade_level: int | None
    grade_scale: str
    weighting: GradeWeighting
    columns: tuple[ScrambledColumn, ...]
    symbols: Mapping[str, str]
    day_count: int
    rows: tuple[ScrambledRow, ...]


@dataclass(frozen=True, slots=True)
class SeatingTemplate:
    """Leere Tischanordnung, die sich in einen neuen Sitzplan übernehmen lässt.

    GRENZE: Verschiebung und Drehung von Tischgruppen fehlen. Eine Gruppe entsteht
    erst, wenn jemand daran sitzt (``compute_normalized_tablegroups``); an leeren
    Tischen ginge die Angabe beim ersten Speichern verloren.

    Attributes:
        teacher_seat: Lehrertisch.
        seats: Tische zeilenweise von oben links.
    """

    teacher_seat: Seat
    seats: tuple[Seat, ...]

    def label(self) -> str:
        """Kurzbeschreibung für die Auswahl, z. B. ``28 Plätze, 8 breit, 5 tief``."""
        columns, rows = {seat.x for seat in self.seats}, {seat.y for seat in self.seats}
        return f"{len(self.seats)} Plätze, {_span(columns)} breit, {_span(rows)} tief"


def _span(values: set[int]) -> int:
    """Ausdehnung in Rasterschritten."""
    return max(values) - min(values) + 1 if values else 0
