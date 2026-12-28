"""Übernahme alter Pläne: aus einem Plan im Format v4 wird ein Kurs einer Lerngruppe (rein).

Ablauf (``take_over``): ``with_person_ids`` gibt den Personen des alten Plans ihre IDs aus dem
Register, ``as_group_plan`` ordnet das einzige Notenbuch einem Kurs zu. Gibt es die
Lerngruppe noch nicht, ist das schon der neue Plan. Sonst führt ``merge_plans``
beide zusammen; Widersprüche (``takeover_conflicts``) müssen vorher entschieden sein.
"""

from __future__ import annotations

import uuid
from collections.abc import Mapping
from copy import deepcopy
from dataclasses import replace

from kartograph.core.domain.models_v4 import CourseBook, SeatingPlan, SeatingSnapshot, Student
from kartograph.core.domain.plan_course import UNASSIGNED_COURSE, PlanCourse
from kartograph.core.domain.plan_names import plan_names
from kartograph.core.domain.register import PersonName
from kartograph.core.domain.student_id import StudentId
from kartograph.core.usecases.takeover_conflicts import RECOLOR, TAKE, matching_column, same_color_meaning
from kartograph.core.usecases.takeover_matching import assignment_problem
from kartograph.core.usecases.v4.color_usecases import used_color_tags
from kartograph.core.usecases.v4.snapshot_usecases import restore_snapshot, snapshot_of


def take_over(
    source: SeatingPlan,
    target: SeatingPlan | None,
    names: Mapping[StudentId, PersonName],
    *,
    course: PlanCourse,
    grade_level: int | None,
    persons: Mapping[StudentId, StudentId | None],
    answers: Mapping[tuple[str, ...], str],
    use_incoming_seats: bool,
) -> SeatingPlan:
    """Baut den Plan der Lerngruppe nach der Übernahme; prüft alle Entscheidungen noch einmal.

    Args:
        source: Alter Plan (Format v4).
        target: Heutiger Plan der Lerngruppe, ``None`` für eine neue.
        names: Heutige Namen des Registers.
        course: Kurs, zu dem Noten und Tagesdoku gehören.
        grade_level: Jahrgangsstufe.
        persons: Zuordnung jeder benannten Person des alten Plans (``None`` = neu).
        answers: Antwort je Widerspruch.
        use_incoming_seats: ``True`` nimmt die Sitzordnung des alten Plans.

    Raises:
        ValueError: Eine Entscheidung fehlt oder passt nicht (mehr); der Text ist für die Oberfläche.
    """
    if source.group_id:
        raise ValueError("Dieser Plan gehört schon zu einer Lerngruppe.")
    unknown = {chosen for chosen in persons.values() if chosen is not None} - names.keys()
    if unknown or persons.keys() != plan_names(source).keys():
        raise ValueError("Plan oder Register haben sich inzwischen geändert. Bitte starte die Übernahme noch einmal.")
    if problem := assignment_problem(persons, names):
        raise ValueError(problem)
    incoming = as_group_plan(with_person_ids(source, persons, names), course, grade_level)
    if target is None:
        return incoming
    try:
        return merge_plans(target, incoming, answers, use_incoming_seats=use_incoming_seats)
    except KeyError as error:
        raise ValueError("Mindestens ein Widerspruch ist noch nicht entschieden.") from error


def with_person_ids(
    source: SeatingPlan, choices: Mapping[StudentId, StudentId | None], names: Mapping[StudentId, PersonName]
) -> SeatingPlan:
    """Ersetzt die Personen-IDs in Tischen, Notenbüchern und Snapshots durch die des Registers.

    Zugeordnete Personen bekommen den Namen aus dem Register. Eine neue Person
    behält ihre ID, außer das Register kennt sie schon für jemand anderen.

    Args:
        source: Alter Plan.
        choices: Person des alten Plans → Person des Registers, ``None`` = neu.
        names: Namen des Registers.
    """
    ids = {
        source_id: chosen if chosen is not None else (StudentId.new() if source_id in names else source_id)
        for source_id, chosen in choices.items()
    }

    def new_id(person_id: StudentId) -> StudentId:
        """Zugeordnete ID; leere Tische behalten ihre."""
        return ids.get(person_id, person_id)

    plan = deepcopy(source)
    for student in plan.classroom.students:
        chosen = choices.get(student.student_id)
        student.student_id = new_id(student.student_id)
        if chosen is not None:
            name = names[chosen]
            student.first_name_official, student.last_name, student.nickname = name.first_name, name.last_name, name.nickname
    for book in plan.course_books:
        documentation = book.documentation
        documentation.grades = {new_id(p): grades for p, grades in documentation.grades.items()}
        documentation.grade_conflicts = [
            replace(conflict, student_id=new_id(conflict.student_id)) for conflict in documentation.grade_conflicts
        ]
        for session in documentation.sessions:
            session.entries = {new_id(p): entry for p, entry in session.entries.items()}
    for snapshot in plan.snapshots:
        snapshot.seats = {new_id(p): seat for p, seat in snapshot.seats.items()}
    return plan


def as_group_plan(source: SeatingPlan, course: PlanCourse, grade_level: int | None) -> SeatingPlan:
    """Alter Plan mit seinem Notenbuch unter *course*; Lerngruppe und Format setzt das Repository.

    Args:
        source: Alter Plan, Personen-IDs schon ersetzt.
        course: Kurs, zu dem Noten und Tagesdoku gehören.
        grade_level: Jahrgangsstufe.

    Raises:
        ValueError: Der Kurs ist unvollständig.
    """
    if not course.is_assigned:
        raise ValueError("Der Kurs braucht Fach und Halbjahr.")
    plan = deepcopy(source)
    plan.course_books = [CourseBook(course, plan.documentation_of(UNASSIGNED_COURSE), grade_level)]
    return plan


def merge_plans(
    target: SeatingPlan, incoming: SeatingPlan, answers: Mapping[tuple[str, ...], str], *, use_incoming_seats: bool
) -> SeatingPlan:
    """Nimmt *incoming* als weiteren Kurs in den Plan der Lerngruppe auf.

    Es bleibt genau ein Sitzplan; der andere wird Snapshot. Wer im bleibenden nicht
    vorkommt, bekommt darunter einen Tisch, damit Notizen und Symbole erhalten bleiben.

    Args:
        target: Plan der Lerngruppe.
        incoming: Ergebnis von ``as_group_plan``.
        answers: Antwort je Widerspruch (``TakeoverConflict.key`` → Wert).
        use_incoming_seats: ``True`` nimmt die Sitzordnung des alten Plans.

    Raises:
        KeyError: Ein Widerspruch ist nicht entschieden.
        ValueError: Die Lerngruppe hat diesen Kurs schon.
    """
    (book,) = incoming.course_books
    if target.has_course(book.course):
        raise ValueError(f"Den Kurs {book.course.label()} gibt es in dieser Lerngruppe schon.")
    plan, incoming = deepcopy(target), deepcopy(incoming)
    suffix = book.course.label()

    recolored = _merge_palette(plan, incoming, answers)
    columns = _merge_note_columns(plan, incoming)
    _merge_definitions(plan, incoming, answers)
    for student in incoming.classroom.students:
        if not student.is_named():
            continue
        student.diagnostic.color_tags = [recolored.get(tag, tag) for tag in student.diagnostic.color_tags]
        known = plan.student_by_id(student.student_id)
        if known is not None:
            _merge_person(known, student, columns, answers)
        else:
            _rename_note_values(student, columns)
    plan.course_books.append(book)
    plan.snapshots += [replace(s, snapshot_id=uuid.uuid4().hex, name=f"{s.name} ({suffix})") for s in incoming.snapshots]
    return _merge_seats(plan, target, incoming, suffix, use_incoming_seats=use_incoming_seats)


def _merge_palette(plan: SeatingPlan, incoming: SeatingPlan, answers: Mapping[tuple[str, ...], str]) -> dict[str, str]:
    """Übernimmt Farbbedeutungen und liefert, welche Farbe des alten Plans eine andere wurde."""
    recolored: dict[str, str] = {}
    ours = used_color_tags(plan) | plan.color_palette.keys()
    for key in used_color_tags(incoming) | incoming.color_palette.keys():
        if key in ours and same_color_meaning(plan, incoming, key):
            continue
        answer = answers[("color", key)] if key in ours else TAKE
        if answer.startswith(RECOLOR):
            recolored[key] = answer.removeprefix(RECOLOR)
        elif answer != TAKE:
            continue
        entry, kept_as = incoming.color_palette.get(key), recolored.get(key, key)
        if entry is None:
            plan.color_palette.pop(kept_as, None)
        else:
            plan.color_palette[kept_as] = entry
    return recolored


def _merge_note_columns(plan: SeatingPlan, incoming: SeatingPlan) -> dict[str, str]:
    """Hängt fehlende Notizspalten an; liefert Spalten-ID des alten Plans → ID in der Lerngruppe."""
    columns: dict[str, str] = {}
    for column in incoming.note_columns:
        same = matching_column(plan, column)
        if same is None:
            taken = any(c.column_id == column.column_id for c in plan.note_columns)
            same = replace(column, column_id=uuid.uuid4().hex[:8]) if taken else column
            plan.note_columns.append(same)
        columns[column.column_id] = same.column_id
    return columns


def _merge_definitions(plan: SeatingPlan, incoming: SeatingPlan, answers: Mapping[tuple[str, ...], str]) -> None:
    """Übernimmt eigene Symbole und Symbol-Anpassungen."""
    for kind, ours, theirs in (
        ("custom_symbol", plan.custom_symbols, incoming.custom_symbols),
        ("override", plan.symbol_overrides, incoming.symbol_overrides),
    ):
        for key, definition in theirs.items():
            if key not in ours or (ours[key] != definition and answers[(kind, key)] == TAKE):
                ours[key] = definition


def _merge_person(
    known: Student, student: Student, columns: Mapping[str, str], answers: Mapping[tuple[str, ...], str]
) -> None:
    """Führt Notizen, Symbole, Farben, Spaltenwerte und Abwesenheit einer Person zusammen."""
    person_id, ours, theirs = str(student.student_id), known.diagnostic, student.diagnostic
    ours.notes += [line for line in theirs.notes if line not in ours.notes]
    ours.color_tags += [tag for tag in theirs.color_tags if tag not in ours.color_tags]
    for symbol, strength in theirs.symbols.items():
        if ours.symbols.get(symbol, strength) == strength or answers[("symbol", person_id, symbol)] == TAKE:
            ours.symbols[symbol] = strength
    for column_id, value in theirs.note_values.items():
        own_id = columns.get(column_id, column_id)
        if not ours.note_values.get(own_id) or ours.note_values[own_id] == value or answers[("note", person_id, column_id)] == TAKE:
            ours.note_values[own_id] = value
    if known.permanently_absent != student.permanently_absent and answers[("absent", person_id)] == TAKE:
        known.permanently_absent = student.permanently_absent


def _rename_note_values(student: Student, columns: Mapping[str, str]) -> None:
    """Stellt die Werte einer hinzukommenden Person auf die Spalten der Lerngruppe um."""
    values = student.diagnostic.note_values
    student.diagnostic.note_values = {columns.get(column_id, column_id): value for column_id, value in values.items()}


def _merge_seats(
    plan: SeatingPlan, target: SeatingPlan, incoming: SeatingPlan, suffix: str, *, use_incoming_seats: bool
) -> SeatingPlan:
    """Setzt alle Personen nach dem bleibenden Sitzplan und legt den anderen als Snapshot ab.

    Args:
        plan: Zusammengeführter Plan mit den Tischen der Lerngruppe.
        target: Unveränderter Plan der Lerngruppe.
        incoming: Übernommener Plan.
        suffix: Kursbezeichnung für den Namen des Snapshots.
        use_incoming_seats: Welcher Sitzplan bleibt.
    """
    staying, other = (incoming, target) if use_incoming_seats else (target, incoming)
    persons = [s for s in plan.classroom.students if s.is_named()]
    present = {s.student_id for s in persons}
    persons += [s for s in incoming.classroom.students if s.is_named() and s.student_id not in present]
    empty_desks = [deepcopy(s) for s in staying.classroom.students if not s.is_named()]
    plan.classroom.students = persons + empty_desks
    plan.tablegroups = deepcopy(staying.tablegroups)
    for student in persons:
        plan.members_without_seat.pop(student.student_id, None)

    arrangement: SeatingSnapshot = snapshot_of(staying, "")
    plan.snapshots.append(arrangement)
    plan = restore_snapshot(plan, arrangement.snapshot_id).plan
    plan.snapshots = [s for s in plan.snapshots if s.snapshot_id != arrangement.snapshot_id]
    if any(s.is_named() for s in other.classroom.students):
        name = "Sitzplan vor der Übernahme" if use_incoming_seats else f"Sitzplan aus {suffix}"
        plan.snapshots.append(snapshot_of(other, name))
    return plan
