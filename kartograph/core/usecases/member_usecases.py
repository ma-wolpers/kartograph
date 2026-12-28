"""Mitglieder der Lerngruppe, die noch keinen Tisch haben (rein).

Wer in der Lerngruppe steht, aber im Plan nirgends sitzt, liegt in
``SeatingPlan.members_without_seat``. So bleibt die Person auch dann Mitglied,
wenn das Setzen rückgängig gemacht wird.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from copy import deepcopy

from kartograph.core.domain.models_v4 import Seat, SeatingPlan, Student
from kartograph.core.domain.register import PersonName
from kartograph.core.domain.student_id import StudentId


def add_members(plan: SeatingPlan, persons: Mapping[StudentId, PersonName]) -> SeatingPlan:
    """Nimmt vorhandene Personen (z. B. aus einer Klasse) ohne Platz auf; Mitglieder bleiben, wie sie sind.

    Args:
        plan: Ausgangsplan.
        persons: Namen je Personen-ID, wie sie im Register stehen.
    """
    next_plan = deepcopy(plan)
    for person_id, name in persons.items():
        if next_plan.student_by_id(person_id) is None:
            next_plan.members_without_seat.setdefault(person_id, name)
    return next_plan


def remove_unseated_members(plan: SeatingPlan, person_ids: Sequence[StudentId]) -> SeatingPlan:
    """Nimmt Personen ohne Platz aus der Lerngruppe.

    Args:
        plan: Ausgangsplan.
        person_ids: Zu entfernende Personen; wer einen Platz hat, bleibt.
    """
    next_plan = deepcopy(plan)
    for person_id in person_ids:
        next_plan.members_without_seat.pop(person_id, None)
    return next_plan


def seat_members(plan: SeatingPlan, person_ids: Sequence[StudentId], cells: Sequence[tuple[int, int]]) -> SeatingPlan:
    """Setzt Personen ohne Platz: zuerst auf die markierten freien Stellen, dann auf übrige leere Tische.

    Beides der Reihe nach, zeilenweise von oben links. Wer eine Fläche markiert,
    bekommt dort also neue Tische; ohne passende Markierung füllen sich die leeren.

    Args:
        plan: Ausgangsplan.
        person_ids: Zu setzende Personen in gewünschter Reihenfolge.
        cells: Markierte Rasterstellen; belegte zählen nicht.

    Raises:
        ValueError: Es gibt zu wenige freie Plätze, oder eine Person hat schon
            einen Platz. Der Text ist für die Oberfläche.
    """
    if any(person_id not in plan.members_without_seat for person_id in person_ids):
        raise ValueError("Diese Person hat schon einen Platz.")
    teacher = plan.classroom.teacher_seat
    taken = {(teacher.x, teacher.y)} | {(s.seat.x, s.seat.y) for s in plan.classroom.students if s.is_named()}
    marked = _reading_order(set(cells) - taken)
    empty = _reading_order({(s.seat.x, s.seat.y) for s in plan.classroom.students} - taken - set(marked))
    seats = marked + empty
    if len(person_ids) > len(seats):
        raise ValueError(
            f"{len(person_ids)} Personen, aber nur {len(seats)} freie Plätze. "
            "Markiere vorher im Raster eine größere freie Fläche."
        )

    next_plan = deepcopy(plan)
    for person_id, (x, y) in zip(person_ids, seats):
        name = next_plan.members_without_seat.pop(person_id)
        students = [s for s in next_plan.classroom.students if (s.seat.x, s.seat.y) != (x, y)]
        students.append(Student(person_id, name.first_name, name.last_name, Seat(x, y), nickname=name.nickname))
        next_plan.classroom.students = students
    return next_plan


def _reading_order(cells: set[tuple[int, int]]) -> list[tuple[int, int]]:
    """Stellen zeilenweise von oben links."""
    return sorted(cells, key=lambda cell: (cell[1], cell[0]))
