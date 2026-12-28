"""Macht aus Notenbuch und Sitzplan, was ohne Personenbezug bleiben darf (rein)."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from copy import deepcopy

from stammbuch.names import mask_names

from kartograph.core.domain.leftover_data import (
    ScrambledColumn,
    ScrambledCourse,
    ScrambledDay,
    ScrambledRow,
    SeatingTemplate,
)
from kartograph.core.domain.models_v4 import CourseBook, Seat, SeatingPlan, Student, TeacherSeat
from kartograph.core.domain.student_id import StudentId


def scramble_course(
    plan: SeatingPlan, book: CourseBook, names: Iterable[str], *, school_year: str, shuffle: Callable[[list], None]
) -> ScrambledCourse | None:
    """Notenbuch ohne Namen, Kürzel, Daten und Tagesnotizen, Personen in zufälliger Reihenfolge.

    Args:
        plan: Plan des Notenbuchs (für die Bedeutung eigener Symbole).
        book: Notenbuch.
        names: Alle bekannten Namen; sie werden in Titeln und Bedeutungen ersetzt.
        school_year: Schuljahr als Text.
        shuffle: Mischt eine Liste am Ort; außerhalb von Tests nicht vorhersagbar.

    Returns:
        Das verwürfelte Notenbuch, ``None``, wenn es keine Noten oder Beobachtungen enthält.
    """
    names, documentation = tuple(names), book.documentation
    sessions = sorted(documentation.sessions, key=lambda session: session.date)
    used = {key for session in sessions for entry in session.entries.values() for key in entry.symbols}
    custom = sorted(used & plan.custom_symbols.keys(), key=lambda key: plan.custom_symbols[key].meaning.casefold())
    symbol_keys = {key: f"eigenes-{number}" for number, key in enumerate(custom, start=1)}

    def row_of(person: StudentId) -> ScrambledRow:
        """Noten und Beobachtungen einer Person ohne ihre ID."""
        days = []
        for number, session in enumerate(sessions, start=1):
            entry = session.entries.get(person)
            if entry is not None and (entry.symbols or entry.participation is not None):
                symbols = {symbol_keys.get(key, key): level for key, level in entry.symbols.items()}
                days.append(ScrambledDay(number, symbols, entry.participation))
        grades = tuple(documentation.grade_of(person, column.column_id) for column in documentation.grade_columns)
        return ScrambledRow(grades, tuple(days))

    persons = set(documentation.grades) | {person for session in sessions for person in session.entries}
    rows = [row for person in sorted(persons) if (row := row_of(person)).days or any(g is not None for g in row.grades)]
    if not rows:
        return None
    shuffle(rows)
    return ScrambledCourse(
        subject_short=book.course.subject_short,
        term=str(book.course.term or ""),
        school_year=school_year,
        grade_level=book.grade_level,
        grade_scale=documentation.grade_scale,
        weighting=documentation.weighting,
        columns=tuple(
            ScrambledColumn(mask_names(c.title, names)[0], c.category, c.weight) for c in documentation.grade_columns
        ),
        symbols={symbol_keys[key]: mask_names(plan.custom_symbols[key].meaning, names)[0] for key in custom},
        day_count=len(sessions),
        rows=tuple(rows),
    )


def names_in_titles(plan: SeatingPlan, books: Iterable[CourseBook], names: Iterable[str]) -> tuple[str, ...]:
    """Wörter in Spaltentiteln und Symbolbedeutungen, die ``scramble_course`` ersetzt, ohne Doppelte.

    Args:
        plan: Plan der Notenbücher.
        books: Notenbücher, die verwürfelt werden.
        names: Alle bekannten Namen.
    """
    names = tuple(names)
    texts = [column.title for book in books for column in book.documentation.grade_columns]
    texts += [symbol.meaning for symbol in plan.custom_symbols.values()]
    return tuple(dict.fromkeys(hit for text in texts for hit in mask_names(text, names)[1]))


def seating_template(plan: SeatingPlan) -> SeatingTemplate | None:
    """Leere Tischanordnung von *plan*; ``None``, wenn er keine Tische hat.

    Args:
        plan: Plan, dessen Personen gelöscht werden.
    """
    seats = sorted({(s.seat.x, s.seat.y) for s in plan.classroom.students}, key=lambda cell: (cell[1], cell[0]))
    if not seats:
        return None
    teacher = plan.classroom.teacher_seat
    return SeatingTemplate(Seat(teacher.x, teacher.y), tuple(Seat(x, y) for x, y in seats))


def apply_seating_template(plan: SeatingPlan, template: SeatingTemplate) -> SeatingPlan:
    """Stellt die Tische von *template* leer in *plan* auf.

    Args:
        plan: Ausgangsplan; leere Tische werden ersetzt.
        template: Tischanordnung.

    Raises:
        ValueError: An einem Tisch sitzt schon jemand. Der Text ist für die Oberfläche.
    """
    if any(student.is_named() for student in plan.classroom.students):
        raise ValueError("Die Vorlage passt nur in einen Sitzplan, in dem noch niemand sitzt.")
    next_plan = deepcopy(plan)
    next_plan.classroom.teacher_seat = TeacherSeat(template.teacher_seat.x, template.teacher_seat.y)
    next_plan.classroom.students = [Student(StudentId.new(), "", "", Seat(seat.x, seat.y)) for seat in template.seats]
    return next_plan
