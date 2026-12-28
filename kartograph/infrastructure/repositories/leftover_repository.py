"""Ordner ``<Planordner>/Verwuerfelt``: was nach dem Löschen ohne Namen bleibt.

Dateinamen sind zufällig, damit auch sie nichts über die Lerngruppe verraten.
Im Unterordner, weil ``list_plans`` jede ``*.json`` im Planordner als Plan liest.
"""

from __future__ import annotations

import uuid
from pathlib import Path

from bw_gui.files import FileServiceError, atomic_write_json, find_files, read_json

from kartograph.core.domain.leftover_data import ScrambledCourse, SeatingTemplate
from kartograph.core.domain.models_v4 import Seat
from kartograph.core.domain.retention_items import RetentionError

LEFTOVER_DIRNAME = "Verwuerfelt"
_FORMAT_VERSION = 1
_COURSE_PREFIX = "noten"
_TEMPLATE_PREFIX = "sitzplan"


def leftover_file(content: ScrambledCourse | SeatingTemplate) -> tuple[str, dict]:
    """Zufälliger Dateiname und JSON-Inhalt zu *content*.

    Args:
        content: Verwürfeltes Notenbuch oder leere Tischanordnung.
    """
    is_course = isinstance(content, ScrambledCourse)
    prefix, payload = (_COURSE_PREFIX, _serialize_course) if is_course else (_TEMPLATE_PREFIX, _serialize_template)
    return f"{prefix}-{uuid.uuid4().hex[:12]}.json", {"format_version": _FORMAT_VERSION, **payload(content)}


def write_leftover(plans_dir: Path, name: str, payload: dict) -> None:
    """Schreibt eine Datei und liest sie zur Kontrolle zurück.

    Args:
        plans_dir: Normaler Planordner.
        name: Dateiname aus ``leftover_file``.
        payload: Inhalt aus ``leftover_file``.

    Raises:
        RetentionError: Das Zurückgelesene weicht ab; dann darf nichts gelöscht werden.
        FileServiceError: Schreiben oder Lesen scheiterte.
    """
    path = plans_dir / LEFTOVER_DIRNAME / name
    atomic_write_json(path, payload)
    if read_json(path) != payload:
        raise RetentionError(f"„{name}“ wurde nicht vollständig geschrieben. Es wurde nichts gelöscht.")


def list_seating_templates(plans_dir: Path) -> list[SeatingTemplate]:
    """Alle lesbaren Tischanordnungen, größte zuerst.

    Args:
        plans_dir: Normaler Planordner.
    """
    templates = []
    for path in find_files(plans_dir / LEFTOVER_DIRNAME, f"{_TEMPLATE_PREFIX}-*.json"):
        try:
            templates.append(_deserialize_template(read_json(path)))
        except (FileServiceError, KeyError, TypeError, ValueError):
            continue  # an unreadable template is no loss: it holds only table positions
    return sorted(templates, key=lambda template: -len(template.seats))


def _serialize_course(course: ScrambledCourse) -> dict:
    """Verwürfeltes Notenbuch als JSON-Dict."""
    return {
        "subject": course.subject_short,
        "term": course.term,
        "school_year": course.school_year,
        "grade_level": course.grade_level,
        "grade_scale": course.grade_scale,
        "weighting": {
            "written_percent": course.weighting.written_percent,
            "sonstige_percent": course.weighting.sonstige_percent,
        },
        "grade_columns": [{"title": c.title, "category": c.category, "weight": c.weight} for c in course.columns],
        "symbols": dict(course.symbols),
        "day_count": course.day_count,
        "rows": [
            {
                "grades": list(row.grades),
                "days": [
                    {"day": day.number, "symbols": dict(day.symbols), "participation": day.participation}
                    for day in row.days
                ],
            }
            for row in course.rows
        ],
    }


def _serialize_template(template: SeatingTemplate) -> dict:
    """Tischanordnung als JSON-Dict."""
    return {
        "teacher_seat": {"x": template.teacher_seat.x, "y": template.teacher_seat.y},
        "seats": [{"x": seat.x, "y": seat.y} for seat in template.seats],
    }


def _deserialize_template(payload: dict) -> SeatingTemplate:
    """Liest eine Tischanordnung; fehlende Felder sind ein Fehler."""

    def seat(raw: dict) -> Seat:
        """Rasterstelle aus ``{"x": …, "y": …}``."""
        return Seat(int(raw["x"]), int(raw["y"]))

    return SeatingTemplate(seat(payload["teacher_seat"]), tuple(seat(raw) for raw in payload["seats"]))
