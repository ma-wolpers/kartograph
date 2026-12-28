"""Kartograph Domänenmodelle — Format v4.

Ersetzt langfristig ``models.py`` (v3). Die zentralen Unterschiede:

- ``Student`` besitzt eine stabile :class:`StudentId` — Sitzwechsel
  invalidieren keine Dokumentationsdaten mehr.
- Tischgruppen-Geometrie liegt einmalig in ``TableGroup.seats``,
  nicht redundant in jedem ``Desk``.
- Dokumentation wird als geordnete ``Session``-Liste gespeichert;
  Abfragen über ein Datum erfordern kein vollständiges Desk-Iterieren.
- Farbpalette: ``color_palette[key]`` trägt nur die planweite pädagogische
  Bedeutung einer Farbe. Label und Hex-Wert stehen ausschließlich in
  ``COLOR_MARKER_PALETTE`` (SSOT, s. ``kartograph/core/domain/color_order.py``).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal, get_args

from kartograph.core.domain.grade_scale import DEFAULT_SCALE_ID
from kartograph.core.domain.note_column_kinds import NoteValueKind
from kartograph.core.domain.plan_course import PlanCourse
from kartograph.core.domain.register import PersonName
from kartograph.core.domain.student_id import StudentId

GradeCategory = Literal["schriftlich", "sonstig"]
# SSOT der Notenkategorien: Menge, Reihenfolge und Anzeigename. Prüfungen,
# Dialoge und Spaltentitel lesen nur diese beiden Konstanten.
GRADE_CATEGORIES: tuple[GradeCategory, ...] = get_args(GradeCategory)
GRADE_CATEGORY_LABELS: dict[GradeCategory, str] = {"schriftlich": "Schriftlich", "sonstig": "Sonstig"}
# Modell-Defaults der Gewichtung; die Regeln dazu stehen in ``grade_weighting.py``.
DEFAULT_COLUMN_WEIGHT = 1.0
DEFAULT_CATEGORY_PERCENT = 50
ParticipationRating = Literal["+", "o", "-", "☆"]


# ---------------------------------------------------------------------------
# Plan-Metadaten
# ---------------------------------------------------------------------------

@dataclass(slots=True)
class PlanMeta:
    """Beschreibende Metadaten eines Sitzplans (kein Domänenzustand)."""

    name: str
    school_year: str = ""
    created_at: str = ""       # ISO-8601-Datetime, z. B. "2025-08-15T09:00:00"
    last_modified: str = ""    # ISO-8601-Datetime


# ---------------------------------------------------------------------------
# Klassenraum: Lehrertisch + Schüler
# ---------------------------------------------------------------------------

@dataclass(slots=True)
class Seat:
    """Rasterkoordinaten eines Sitzplatzes."""

    x: int
    y: int


@dataclass(slots=True)
class TeacherSeat:
    """Fester Lehrertisch — kein Student, kein Tischgruppen-Mitglied."""

    x: int
    y: int


@dataclass(slots=True)
class DiagnosticProfile:
    """Dauerhaft sichtbare Schülermerkmale (Symbole, Farbmarkierungen).

    Diese Daten beschreiben den Schüler unabhängig vom Datum —
    im Gegensatz zu ``SessionEntry``, das tagesaktuelle Beobachtungen hält.
    """

    symbols: dict[str, int] = field(default_factory=dict)
    color_tags: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    # Werte eigener Notizspalten: column_id -> gespeicherte Form (s. note_column_kinds).
    note_values: dict[str, str] = field(default_factory=dict)


@dataclass(slots=True)
class Student:
    """Ein Schüler mit stabiler ID, Sitzplatz und Diagnoseprofil.

    ``permanently_absent`` markiert eine Person als dauerhaft abwesend (umkehrbar);
    was daraus folgt, entscheidet allein ``kartograph/core/domain/permanent_absence.py``.
    """

    student_id: StudentId
    first_name_official: str
    last_name: str
    seat: Seat
    nickname: str = ""
    diagnostic: DiagnosticProfile = field(default_factory=DiagnosticProfile)
    permanently_absent: bool = False

    @property
    def first_name(self) -> str:
        """Effektiver Vorname für Anzeigezwecke: Spitzname falls gesetzt, sonst der offizielle Vorname.

        Schreibgeschützt (kein Setter) — Umbenennen läuft immer explizit über
        ``first_name_official``. Das erzwingt, dass jeder Code, der ``.first_name``
        liest, automatisch spitznamen-bewusst ist, ohne das wissen zu müssen; nur
        Stellen, die wirklich den offiziellen Vornamen brauchen (Vorname-Editierfeld,
        Umbenennen-Logik, Persistenz), greifen bewusst auf ``first_name_official`` zu.
        """
        nickname = self.nickname.strip()
        return nickname if nickname else self.first_name_official

    def display_name(self) -> str:
        """Gibt „Nachname, Vorname" zurück, oder Koordinaten als Fallback."""
        last = self.last_name.strip()
        first = self.first_name.strip()
        if last and first:
            return f"{last}, {first}"
        return last or first or f"({self.seat.x},{self.seat.y})"

    def is_named(self) -> bool:
        """True, wenn der Tisch eine Person ist: Vorname, Spitzname oder Nachname gesetzt.

        Einzige Definition "Schüler:in statt leerer Tisch" -- nur benannte Tische
        tragen Personendaten (``permanent_absence``, ``drop_unnamed_desk_data``).
        Ein Nachname allein genügt (Entscheidung vom 2026-11-17).
        """
        return bool(self.first_name.strip() or self.last_name.strip())


@dataclass(slots=True)
class Classroom:
    """Der Klassenraum: Lehrertisch und alle Schülerplätze."""

    teacher_seat: TeacherSeat
    students: list[Student] = field(default_factory=list)

    def student_at(self, x: int, y: int) -> Student | None:
        """Gibt den Schüler an Koordinate (x, y) zurück, oder None.

        Args:
            x: X-Rasterkoordinate des gesuchten Sitzplatzes.
            y: Y-Rasterkoordinate des gesuchten Sitzplatzes.
        """
        for student in self.students:
            if student.seat.x == x and student.seat.y == y:
                return student
        return None

    def student_by_id(self, student_id: StudentId) -> Student | None:
        """Gibt den Schüler mit der angegebenen ID zurück, oder None.

        Args:
            student_id: ID des gesuchten Schülers.
        """
        for student in self.students:
            if student.student_id == student_id:
                return student
        return None


# ---------------------------------------------------------------------------
# Tischgruppen
# ---------------------------------------------------------------------------

@dataclass(slots=True)
class GroupSeat:
    """Ein Platz innerhalb einer Tischgruppe mit optionalem Geometrie-Offset."""

    x: int
    y: int
    shift_x: float = 0.0
    shift_y: float = 0.0
    rotation: float = 0.0


@dataclass(slots=True)
class TableGroup:
    """Eine Tischgruppe: Geometrie einmalig pro Gruppe, nicht pro Desk."""

    group_id: int
    seats: list[GroupSeat] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Farbpalette
# ---------------------------------------------------------------------------

@dataclass(slots=True)
class PaletteEntry:
    """Planweite pädagogische Bedeutung einer Farbe (Schlüssel: ``color_key``).

    Bewusst ohne Label/Hex: beides ist allein in ``COLOR_MARKER_PALETTE``
    definiert und würde hier nur als nie gelesene Kopie veralten.
    """

    meaning: str = ""


@dataclass(slots=True)
class NoteColumn:
    """Eigene Notizspalte der Datenansicht (Titel + Zeilentyp).

    Die Werte stehen pro Person in ``DiagnosticProfile.note_values`` (wandern
    so mit der Person, wie die allgemeinen Notizen); Typregeln in
    ``note_column_kinds``. Ja/Nein-Spalten sind keine ``NoteColumn``, sondern
    Farbspalten (``flag_columns``).

    Attributes:
        column_id: Stabile ID (8 Hex-Zeichen).
        title: Spaltentitel.
        kind: Typschlüssel aus ``note_column_kinds.NOTE_VALUE_KINDS``.
        created_at: Anlagezeitpunkt (ISO), nur informativ.
    """

    column_id: str
    title: str
    kind: NoteValueKind
    created_at: str = ""


# ---------------------------------------------------------------------------
# Eigene Doku-Symbole (pro Plan)
# ---------------------------------------------------------------------------

@dataclass(slots=True)
class CustomSymbolDefinition:
    """Ein vom Nutzer pro Plan definiertes Doku-Symbol (immer documentation-only).

    ``id`` ist die stabile Identität und zugleich der Schlüssel, unter dem
    Verwendungen in ``SessionEntry.symbols`` gespeichert werden — bewusst
    *nicht* ``meaning``, damit Bearbeiten (Bedeutung/Glyph/Shortcut ändern)
    bereits erfasste Dokumentationsdaten nicht verwaist zurücklässt. Siehe
    ``kartograph/core/domain/effective_symbol.py`` für die Anzeige-Projektion, die
    eigene und eingebaute Symbole für die GUI vereinheitlicht.
    """

    id: str
    glyph: str
    meaning: str
    shortcut: str


@dataclass(frozen=True)
class SymbolOverride:
    """Planbezogene Anpassung eines programmweiten Symbols (Symbol-Verwaltung des Plans).

    ``None`` heißt jeweils „Programmstandard verwenden“. Ein Eintrag, der in
    beiden Feldern dem Standard entspricht, wird gar nicht gespeichert
    (``symbol_override_usecases.set_symbol_override``). Die Diagnose bleibt
    unter dem Symbolschlüssel gespeichert; die Anpassung wirkt nur auf Anzeige
    und Legende.

    Attributes:
        name: Lokaler Anzeigename.
        competence_ids: Lokale Kompetenzen (nur Diagnosesymbole, mindestens eine).
    """

    name: str | None = None
    competence_ids: tuple[str, ...] | None = None


# ---------------------------------------------------------------------------
# Dokumentation: Notenstruktur
# ---------------------------------------------------------------------------

@dataclass(slots=True)
class GradeColumn:
    """Definition einer Notenspalte (z. B. „Mathearbeit 1").

    ``weight`` ist der Faktor der Spalte innerhalb ihrer Kategorie
    (``2`` = doppelt, ``0.5`` = halb, ``0`` = zählt nicht); Regeln in
    ``grade_weighting.py``.
    """

    column_id: str
    category: GradeCategory
    title: str
    created_at: str = ""   # ISO-8601-Datum der Erstellung
    weight: float = DEFAULT_COLUMN_WEIGHT
    exam_id: str = ""     # Prüfung im Korrektor, aus der die Noten stammen; leer ohne


@dataclass(slots=True)
class GradeWeighting:
    """Gewichtung schriftlicher vs. sonstiger Noten in Prozent (Bereinigung: ``grade_weighting``)."""

    written_percent: int = DEFAULT_CATEGORY_PERCENT
    sonstige_percent: int = DEFAULT_CATEGORY_PERCENT


# ---------------------------------------------------------------------------
# Dokumentation: Sessions (tagesaktuelle Beobachtungen)
# ---------------------------------------------------------------------------

@dataclass(slots=True)
class SessionEntry:
    """Beobachtungen eines einzelnen Schülers an einem Unterrichtstag."""

    symbols: dict[str, int] = field(default_factory=dict)
    note: str = ""
    participation: ParticipationRating | None = None

    def has_content(self) -> bool:
        """Prüft, ob der Eintrag Symbole, eine Notiz oder eine Mitarbeit-Bewertung enthält."""
        return bool(self.symbols or self.note.strip() or self.participation is not None)


@dataclass(slots=True)
class Session:
    """Alle Beobachtungen einer Klasse an einem Datum.

    ``entries`` ist nach ``StudentId`` indiziert — kein Desk-Lookup nötig.
    """

    date: str                                          # YYYY-MM-DD
    entries: dict[StudentId, SessionEntry] = field(default_factory=dict)

    def entry_for(self, student_id: StudentId) -> SessionEntry | None:
        """Gibt den Eintrag des Schülers mit *student_id* zurück, oder None.

        Args:
            student_id: ID des gesuchten Schülers.
        """
        return self.entries.get(student_id)

    def ensure_entry(self, student_id: StudentId) -> SessionEntry:
        """Gibt den Eintrag zurück; legt ihn an, falls noch nicht vorhanden.

        Args:
            student_id: ID des Schülers, dessen Eintrag geholt oder angelegt wird.
        """
        if student_id not in self.entries:
            self.entries[student_id] = SessionEntry()
        return self.entries[student_id]


@dataclass(frozen=True, slots=True)
class GradeConflict:
    """Mehrere Altnoten derselben Person in einer Spalte, bis eine davon gewählt ist.

    Entsteht nur beim Lesen alter Pläne (s. ``grade_store_codec``). Bis dahin gilt
    in ``DocumentationBlock.grades`` die neueste Note.

    Attributes:
        student_id: Betroffene Person.
        column_id: Betroffene Notenspalte.
        candidates: ``(Datum, Wert)`` aufsteigend nach Datum.
    """

    student_id: StudentId
    column_id: str
    candidates: tuple[tuple[str, float], ...]


@dataclass(slots=True)
class DocumentationBlock:
    """Alle Dokumentationsdaten eines Kurses: Spalten, Gewichtung, Skala, Noten, Sessions.

    ``grades`` hält genau eine Note je Person und Spalte -- unabhängig von den
    Sessions: Datum löschen oder Tageseintrag leeren berührt keine Noten.
    ``grade_scale`` ist die Notenskala des Kurses (ID aus
    ``kartograph/core/domain/grade_scale.py``); alle Notenwerte sind in dieser Skala
    gespeichert. Ein Wechsel läuft ausschließlich über ``set_grade_scale``, das
    alle Werte mitkonvertiert.
    """

    grade_columns: list[GradeColumn] = field(default_factory=list)
    weighting: GradeWeighting = field(default_factory=GradeWeighting)
    sessions: list[Session] = field(default_factory=list)
    grade_scale: str = DEFAULT_SCALE_ID
    grades: dict[StudentId, dict[str, float]] = field(default_factory=dict)
    grade_conflicts: list[GradeConflict] = field(default_factory=list)

    def grade_of(self, student_id: StudentId, column_id: str) -> float | None:
        """Gibt die Note der Person in der Spalte zurück, oder None.

        Args:
            student_id: ID der Person.
            column_id: ID der Notenspalte.
        """
        return self.grades.get(student_id, {}).get(column_id)

    def set_grade(self, student_id: StudentId, column_id: str, value: float | None) -> None:
        """Setzt oder löscht (``None``) die Note; ein offener Konflikt der Zelle ist damit entschieden.

        Args:
            student_id: ID der Person.
            column_id: ID der Notenspalte.
            value: Neue Note oder ``None``.
        """
        columns = self.grades.setdefault(student_id, {})
        if value is None:
            columns.pop(column_id, None)
        else:
            columns[column_id] = value
        if not columns:
            del self.grades[student_id]
        self.grade_conflicts = [
            c for c in self.grade_conflicts if (c.student_id, c.column_id) != (student_id, column_id)
        ]

    def remove_student_grades(self, student_id: StudentId) -> None:
        """Entfernt alle Noten und offenen Konflikte einer Person.

        Args:
            student_id: ID der Person.
        """
        self.grades.pop(student_id, None)
        self.grade_conflicts = [c for c in self.grade_conflicts if c.student_id != student_id]

    def remove_column_grades(self, column_id: str) -> None:
        """Entfernt alle Noten und offenen Konflikte einer Spalte.

        Args:
            column_id: ID der Notenspalte.
        """
        for student_id in list(self.grades):
            self.grades[student_id].pop(column_id, None)
            if not self.grades[student_id]:
                del self.grades[student_id]
        self.grade_conflicts = [c for c in self.grade_conflicts if c.column_id != column_id]

    def session_for_date(self, date: str) -> Session | None:
        """Gibt die Session zum Datum *date* zurück, oder None.

        Args:
            date: Gesuchtes Datum im Format YYYY-MM-DD.
        """
        for session in self.sessions:
            if session.date == date:
                return session
        return None

    def all_dates(self) -> list[str]:
        """Gibt alle Session-Daten sortiert zurück."""
        return sorted(s.date for s in self.sessions)

    def column_by_id(self, column_id: str) -> GradeColumn | None:
        """Gibt die Notenspalte mit *column_id* zurück, oder None.

        Args:
            column_id: ID der gesuchten Notenspalte.
        """
        for col in self.grade_columns:
            if col.column_id == column_id:
                return col
        return None


@dataclass(slots=True)
class CourseBook:
    """Notenbuch eines Kurses: Noten und Tagesdoku, getrennt von allen anderen Kursen der Lerngruppe.

    Attributes:
        course: Kurs, zu dem das Notenbuch gehört; je Plan höchstens einmal.
        documentation: Noten und Tagesdoku dieses Kurses.
        grade_level: Jahrgangsstufe; bleibt nach dem Verwürfeln erhalten, ``None`` solange unbekannt.
    """

    course: PlanCourse
    documentation: DocumentationBlock = field(default_factory=DocumentationBlock)
    grade_level: int | None = None


# ---------------------------------------------------------------------------
# Snapshots: Momentaufnahmen der Tischkoordinaten
# ---------------------------------------------------------------------------

@dataclass(slots=True)
class SeatingSnapshot:
    """Momentaufnahme der Tischkoordinaten (Schüler + Lehrertisch) eines Plans.

    Bewusst OHNE Diagnose-/Dokumentations-/Notiz-Daten -- ein Snapshot
    ist rein "wer sitzt wo", keine Momentaufnahme des Diagnoseprofils.
    Indiziert Schüler über :class:`StudentId` (stabil gegen Umbenennen und
    Sitzwechsel), analog zu ``Session.entries``. Enthält bewusst KEINE
    Lade-/UI-Fehlerinformation -- diese ist reine Infrastruktur-Information
    (s. ``kartograph/infrastructure/repositories/v4/snapshot_load_issue.py``), kein
    Bestandteil dieses Domainobjekts.

    ``last_used_at`` ist getrennt von ``created_at`` (unveränderlich):
    ``create_snapshot()`` setzt beide initial gleich, ``restore_snapshot()``
    aktualisiert nur ``last_used_at``, ``rename_snapshot()`` lässt es
    unverändert -- Grundlage für die "zuletzt verwendet"-Sortierung in der
    GUI.
    """

    snapshot_id: str
    name: str
    created_at: str    # ISO-8601, unveränderlich
    last_used_at: str  # ISO-8601, s. Docstring oben
    teacher_seat: Seat
    seats: dict[StudentId, Seat] = field(default_factory=dict)


# ---------------------------------------------------------------------------
# Aggregat-Root
# ---------------------------------------------------------------------------

@dataclass(slots=True)
class SeatingPlan:
    """Aggregat-Root eines Kartograph-Sitzplans (Dateiformate v4 und v5).

    Alle Mutationen erfolgen über Usecases, die eine neue Instanz
    zurückgeben (immutable-update-Muster). Direkte Zuweisung auf Felder
    dieser Klasse ist nur innerhalb von Usecases erlaubt.
    """

    format_version: int
    plan_id: str
    meta: PlanMeta
    classroom: Classroom
    tablegroups: list[TableGroup] = field(default_factory=list)
    color_palette: dict[str, PaletteEntry] = field(default_factory=dict)
    custom_symbols: dict[str, CustomSymbolDefinition] = field(default_factory=dict)
    symbol_overrides: dict[str, SymbolOverride] = field(default_factory=dict)
    note_columns: list[NoteColumn] = field(default_factory=list)
    course_books: list[CourseBook] = field(default_factory=list)
    snapshots: list[SeatingSnapshot] = field(default_factory=list)
    # Lerngruppe im Register; leer bei Plänen im Format v4.
    group_id: str = ""
    # Mitglieder der Lerngruppe ohne Tisch; steht nur im Register, nicht in der Plandatei.
    members_without_seat: dict[StudentId, PersonName] = field(default_factory=dict)

    # --- Notenbücher -----------------------------------------------------

    def has_course(self, course: PlanCourse) -> bool:
        """Ob der Plan ein Notenbuch für *course* führt.

        Args:
            course: Gesuchter Kurs.
        """
        return any(book.course == course for book in self.course_books)

    def documentation_of(self, course: PlanCourse) -> DocumentationBlock:
        """Noten und Tagesdoku von *course* (Zugriff für alles, was schreibt).

        Args:
            course: Kurs, der im Plan ein Notenbuch hat.

        Raises:
            KeyError: Der Plan hat kein Notenbuch für *course*. Es wird nie ein
                anderes genommen, sonst landeten Noten im falschen Kurs.
        """
        for book in self.course_books:
            if book.course == course:
                return book.documentation
        raise KeyError(f"Kein Notenbuch für {course}")

    def documentation_or_empty(self, course: PlanCourse | None) -> DocumentationBlock:
        """Wie ``documentation_of``, aber ein leerer Block, solange kein Kurs gewählt ist.

        Nur zum Lesen: Der leere Block gehört nicht zum Plan, Änderungen daran
        gingen verloren.

        Args:
            course: Gewählter Kurs oder ``None``.
        """
        return DocumentationBlock() if course is None else self.documentation_of(course)

    def title_for(self, course: PlanCourse | None) -> str:
        """Titel für Exporte und Fenster: mit Kurs, wenn dessen Noten oder Tagesdoku darin stehen.

        Args:
            course: Betroffener Kurs; ``None``, wenn nur Angaben der Lerngruppe vorkommen.

        Returns:
            Kursschlüssel wie ``Mat gr6 26-2``, sonst der Name der Lerngruppe.
        """
        return str(course.key(self.meta.name)) if course is not None and course.is_assigned else self.meta.name

    # --- Convenience-Shortcuts auf Classroom-Methoden --------------------

    def student_at(self, x: int, y: int) -> Student | None:
        """Gibt den Schüler an Koordinate (x, y) zurück, oder None.

        Args:
            x: X-Rasterkoordinate des gesuchten Sitzplatzes.
            y: Y-Rasterkoordinate des gesuchten Sitzplatzes.
        """
        return self.classroom.student_at(x, y)

    def student_by_id(self, student_id: StudentId) -> Student | None:
        """Gibt den Schüler mit der angegebenen ID zurück, oder None.

        Args:
            student_id: ID des gesuchten Schülers.
        """
        return self.classroom.student_by_id(student_id)

    def tablegroup_for_seat(self, x: int, y: int) -> TableGroup | None:
        """Gibt die Tischgruppe zurück, zu der Platz (x, y) gehört.

        Args:
            x: X-Rasterkoordinate des gesuchten Sitzplatzes.
            y: Y-Rasterkoordinate des gesuchten Sitzplatzes.
        """
        for group in self.tablegroups:
            for seat in group.seats:
                if seat.x == x and seat.y == y:
                    return group
        return None

    def snapshot_by_id(self, snapshot_id: str) -> SeatingSnapshot | None:
        """Gibt den Snapshot mit *snapshot_id* zurück, oder None.

        Args:
            snapshot_id: ID des gesuchten Snapshots.
        """
        for snapshot in self.snapshots:
            if snapshot.snapshot_id == snapshot_id:
                return snapshot
        return None
