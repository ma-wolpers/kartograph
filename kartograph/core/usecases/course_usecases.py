"""Kurse einer Lerngruppe: Notenbuch anlegen, entfernen und nach Undo wiederfinden (rein)."""

from __future__ import annotations

import re
from copy import deepcopy

from kartograph.core.domain.models_v4 import CourseBook, DocumentationBlock, SeatingPlan
from kartograph.core.domain.plan_course import PlanCourse

_GRADE_LEVELS_IN_NAMES = range(5, 14)


def add_course(
    plan: SeatingPlan, course: PlanCourse, grade_level: int | None, *, template: PlanCourse | None = None
) -> SeatingPlan:
    """Legt ein leeres Notenbuch an, auf Wunsch mit dem Aufbau eines vorhandenen.

    Übernommen werden nur Notenspalten, Gewichtung und Skala, nie Noten,
    Tagesdoku oder der Verweis auf eine Prüfung.

    Args:
        plan: Ausgangsplan.
        course: Neuer Kurs mit Fach und Halbjahr.
        grade_level: Jahrgangsstufe, falls bekannt.
        template: Kurs desselben Plans, dessen Aufbau übernommen wird.

    Raises:
        ValueError: Fach oder Halbjahr fehlt, oder den Kurs gibt es schon.
    """
    if not course.is_assigned:
        raise ValueError("Der Kurs braucht Fach und Halbjahr.")
    if plan.has_course(course):
        raise ValueError(f"Den Kurs {course.label()} gibt es schon.")
    documentation = DocumentationBlock()
    if template is not None:
        source = deepcopy(plan.documentation_of(template))
        for column in source.grade_columns:
            column.exam_id = ""
        documentation = DocumentationBlock(
            grade_columns=source.grade_columns, weighting=source.weighting, grade_scale=source.grade_scale
        )
    next_plan = deepcopy(plan)
    next_plan.course_books.append(CourseBook(course, documentation, grade_level))
    return next_plan


def remove_course(plan: SeatingPlan, course: PlanCourse) -> SeatingPlan:
    """Entfernt ein Notenbuch samt Noten und Tagesdoku; Sitzplan und Personen bleiben.

    Args:
        plan: Ausgangsplan.
        course: Zu entfernender Kurs.

    Raises:
        KeyError: Der Plan hat kein Notenbuch für *course*.
    """
    plan.documentation_of(course)
    next_plan = deepcopy(plan)
    next_plan.course_books = [book for book in next_plan.course_books if book.course != course]
    return next_plan


def sorted_courses(plan: SeatingPlan) -> list[PlanCourse]:
    """Kurse in Anzeigereihenfolge: jüngstes Halbjahr zuerst, darin nach Fach.

    Notenbücher ohne Kurs (Format v4) fehlen; sie sind keine Auswahl.

    Args:
        plan: Plan der Lerngruppe.
    """
    courses = [book.course for book in plan.course_books if book.course.is_assigned]
    return sorted(courses, key=lambda c: (-c.term.year, -c.term.half, c.subject_short.casefold()))


def suggested_grade_level(plan: SeatingPlan) -> int | None:
    """Vorschlag für die Stufe eines neuen Kurses: die eines vorhandenen, sonst aus dem Gruppennamen.

    Args:
        plan: Plan der Lerngruppe.

    Returns:
        ``6`` für ``gr6``; ``None``, wenn der Name keine Zahl von 5 bis 13 enthält
        (``ma1`` nennt eine laufende Nummer, keine Stufe).
    """
    for book in plan.course_books:
        if book.grade_level is not None:
            return book.grade_level
    return grade_level_in_name(plan.meta.name)


def grade_level_in_name(name: str) -> int | None:
    """Stufe, die ein Gruppenname nennt: ``6`` für ``gr6``, ``None`` für ``ma1`` (laufende Nummer).

    Args:
        name: Name einer Lerngruppe oder eines alten Plans.
    """
    numbers = [int(digits) for digits in re.findall(r"\d+", name)]
    return next((number for number in numbers if number in _GRADE_LEVELS_IN_NAMES), None)


def course_to_show(before: SeatingPlan, after: SeatingPlan, active: PlanCourse | None) -> PlanCourse | None:
    """Kurs, der nach Undo oder Redo gezeigt werden muss, damit die Änderung sichtbar ist.

    Args:
        before: Plan vor dem Schritt.
        after: Plan danach.
        active: Bisher gewählter Kurs.

    Returns:
        *active*, solange der Schritt ihn oder gar kein Notenbuch betraf; sonst
        der betroffene Kurs. ``None``, wenn der gewählte Kurs entfernt wurde.
    """
    old = {book.course: book for book in before.course_books}
    new = {book.course: book for book in after.course_books}
    if active is not None and active not in new:
        active = None
    changed = [course for course, book in new.items() if old.get(course) != book]
    return active if active in changed or not changed else changed[0]
