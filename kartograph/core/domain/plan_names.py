"""Namen zwischen Register und geöffnetem Plan.

Im Speicher tragen Tische ihre Namen wie bisher (``Student``); in einer Plandatei
ab Format v5 stehen sie nicht mehr. Dieses Modul sagt, welche Namen ein Plan
trägt und was an einem Tisch steht, dessen Person im Register fehlt.
"""

from __future__ import annotations

from kartograph.core.domain.models_v4 import SeatingPlan
from kartograph.core.domain.register import PersonName
from kartograph.core.domain.student_id import StudentId

MISSING_PERSON_NAME = PersonName(last_name="Nicht im Register")
"""Anzeige für eine Person, die das Register nicht (mehr) kennt.

Der Tisch gilt damit als benannt; sonst räumte ``drop_unnamed_desk_data`` ihre
Noten und Notizen weg. Ins Register gelangt dieser Text nie (``plan_names``).
"""


def plan_names(plan: SeatingPlan) -> dict[StudentId, PersonName]:
    """Name jedes Mitglieds, mit oder ohne Tisch, außer den im Register fehlenden Personen.

    Args:
        plan: Geöffneter Plan.
    """
    names = {
        s.student_id: PersonName(s.first_name_official, s.last_name, s.nickname)
        for s in plan.classroom.students
        if s.is_named()
    }
    seated = {person_id: name for person_id, name in names.items() if name != MISSING_PERSON_NAME}
    return {**plan.members_without_seat, **seated}
