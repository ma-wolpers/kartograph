"""Plandatei Format v5: ein Plan je Lerngruppe, ein Notenbuch je Kurs, keine Namen.

Gegenüber v4 ändern sich nur drei Teile, alles andere schreiben und lesen
dieselben Funktionen:

- ``group_id`` verweist auf die Lerngruppe im Register; deren Name ist der Planname.
- Tische tragen statt der Namen nur ``named``. So bleibt ein leerer Tisch von
  einer Person unterscheidbar, die im Register fehlt.
- ``course_books`` ersetzt ``documentation``.

Eine einzeln kopierte Plandatei und jede Sicherung davon enthalten damit keine
Namen aus dem Register. GRENZE: Freitexte (Notizen, Spaltentitel) können
trotzdem welche enthalten.
"""

from __future__ import annotations

from stammbuch.school_term import SchoolTerm

from kartograph.core.domain.models_v4 import CourseBook, SeatingPlan
from kartograph.core.domain.plan_course import PlanCourse
from kartograph.core.domain.plan_names import MISSING_PERSON_NAME
from kartograph.core.domain.register import PersonName, Register
from kartograph.infrastructure.repositories.v4.deserializer_v4 import deserialize_documentation, deserialize_shared
from kartograph.infrastructure.repositories.v4.serializer_v4 import serialize_documentation, serialize_shared

PLAN_FORMAT_V5 = 5
_NAME_FIELDS = ("first_name", "nickname", "last_name")


def serialize_plan_v5(plan: SeatingPlan) -> dict:
    """Wandelt *plan* in ein JSON-kompatibles Dict (Format v5) um.

    Args:
        plan: Plan mit Lerngruppe, dessen Notenbücher alle einen Kurs haben.

    Raises:
        ValueError: Lerngruppe oder Kurs fehlt; so ein Plan gehört in Format v4.
    """
    if not plan.group_id or not all(book.course.is_assigned for book in plan.course_books):
        raise ValueError("Ein Plan im Format v5 braucht eine Lerngruppe und je Notenbuch einen Kurs.")
    shared = serialize_shared(plan)
    del shared["meta"]["name"]
    for raw, student in zip(shared["classroom"]["students"], plan.classroom.students, strict=True):
        for name_field in _NAME_FIELDS:
            del raw[name_field]
        raw["named"] = student.is_named()
    return {
        "format_version": PLAN_FORMAT_V5,
        "group_id": plan.group_id,
        **shared,
        "course_books": [_serialize_course_book(book) for book in plan.course_books],
    }


def deserialize_plan_v5(payload: dict, register: Register, *, fallback_name: str) -> SeatingPlan:
    """Liest einen Plan im Format v5 und setzt die Namen aus dem Register ein.

    Args:
        payload: Geparster Inhalt der Plandatei.
        register: Register desselben Planordners.
        fallback_name: Planname, falls das Register die Lerngruppe nicht kennt.

    Raises:
        ValueError: Lerngruppe fehlt, ein Kurs ist unlesbar oder doppelt. Hier wird
            nichts repariert, sonst landeten Noten im falschen Kurs.
    """
    group_id = str(payload.get("group_id") or "").strip()
    if not group_id:
        raise ValueError("Der Plan nennt keine Lerngruppe.")
    plan = deserialize_shared(payload)
    group = register.group_by_id(group_id)
    plan.group_id = group_id
    plan.meta.name = group.name if group is not None else fallback_name

    raw_students = [raw for raw in payload["classroom"].get("students") or [] if isinstance(raw, dict)]
    for student, raw in zip(plan.classroom.students, raw_students, strict=True):
        name = PersonName()
        if raw.get("named") is True:
            name = register.persons.get(student.student_id, MISSING_PERSON_NAME)
        student.first_name_official, student.last_name, student.nickname = name.first_name, name.last_name, name.nickname

    student_ids = [student.student_id for student in plan.classroom.students]
    if group is not None:
        plan.members_without_seat = {m: register.persons[m] for m in group.member_ids if m not in student_ids}
    plan.course_books = [_deserialize_course_book(raw, student_ids) for raw in payload.get("course_books") or []]
    if len({book.course for book in plan.course_books}) != len(plan.course_books):
        raise ValueError("Der Plan enthält zwei Notenbücher für denselben Kurs.")
    return plan


def _serialize_course_book(book: CourseBook) -> dict:
    """Wandelt ein Notenbuch samt Kurs und Stufe in ein JSON-Dict um."""
    return {
        "subject": book.course.subject_short,
        "term": str(book.course.term),
        "grade_level": book.grade_level,
        "documentation": serialize_documentation(book.documentation),
    }


def _deserialize_course_book(raw: object, student_ids: list) -> CourseBook:
    """Liest ein Notenbuch.

    Args:
        raw: Eintrag aus ``course_books``.
        student_ids: IDs aller Tische des Plans.

    Raises:
        ValueError: Fach, Halbjahr oder Stufe fehlen oder sind unlesbar.
    """
    if not isinstance(raw, dict):
        raise ValueError("Ein Notenbuch des Plans ist kein Objekt.")
    subject = str(raw.get("subject") or "").strip()
    if not subject:
        raise ValueError("Ein Notenbuch des Plans nennt kein Fach.")
    grade_level = raw.get("grade_level")
    if grade_level is not None and type(grade_level) is not int:
        raise ValueError(f"Unlesbare Stufe im Notenbuch: {grade_level!r}")
    course = PlanCourse(subject, SchoolTerm.parse(str(raw.get("term") or "")))
    return CourseBook(course, deserialize_documentation(raw.get("documentation") or {}, student_ids), grade_level)
