"""Usecases für die planweite Notenskala (Schulnoten 1–6 / Punkte 0–15).

Eigene Datei neben ``grade_usecases.py``, damit dort das Zeilenlimit
eingehalten bleibt. Die Umrechnungsregeln selbst liegen ausschließlich in
``kartograph/core/domain/grade_scale.py``; hier wird nur über den Plan iteriert.
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import replace

from kartograph.core.domain.grade_scale import convert_value, scale_for
from kartograph.core.domain.models_v4 import SeatingPlan


def count_grades(plan: SeatingPlan) -> int:
    """Zählt alle eingetragenen Noten des Plans.

    Grundlage für die Warnung vor einem Skalenwechsel: bei ``0`` kann ohne
    Rückfrage umgeschaltet werden, sonst nennt die Warnung die Anzahl.

    Args:
        plan: Plan, aus dem gelesen wird.
    """
    return sum(len(columns) for columns in plan.documentation.grades.values())


def set_grade_scale(plan: SeatingPlan, scale_id: str) -> SeatingPlan:
    """Stellt die Notenskala des Plans um und rechnet alle Werte mit um.

    Jede Note und jeder Wert offener Konflikte wird über
    :func:`~app.core.domain.grade_scale.convert_value` in die Zielskala
    übertragen (z. B. 3.2 → 7 Punkte, 3.15 → 7.5 Punkte). Die Gesamt- und
    Teilnoten folgen automatisch, da sie stets aus den Einzelwerten
    berechnet werden. Unbekannte IDs werden über ``scale_for`` auf die
    Standardskala normalisiert; bei gleicher Skala bleibt alles unverändert.

    Args:
        plan: Ausgangsplan.
        scale_id: ID der Zielskala.

    Returns:
        Neuer Plan in der Zielskala.
    """
    next_plan = deepcopy(plan)
    source = scale_for(plan.documentation.grade_scale).scale_id
    target = scale_for(scale_id).scale_id
    if source == target:
        return next_plan
    doc = next_plan.documentation
    doc.grades = {
        sid: {col_id: convert_value(value, source, target) for col_id, value in columns.items()}
        for sid, columns in doc.grades.items()
    }
    doc.grade_conflicts = [
        replace(c, candidates=tuple((date, convert_value(value, source, target)) for date, value in c.candidates))
        for c in doc.grade_conflicts
    ]
    doc.grade_scale = target
    return next_plan
