"""Serialisierung eines SeatingPlan (v4) in ein JSON-kompatibles Dict.

Das Ergebnis entspricht dem v4-Schema aus ``docs/architecture-plan-v2.md``.
Einträge ohne Inhalt (leere Session-Entries) werden weggelassen; leere
Sessions werden komplett übersprungen.
"""

from __future__ import annotations

from kartograph.infrastructure.repositories.v4.note_column_codec import serialize_note_columns
from kartograph.infrastructure.repositories.v4.symbol_override_codec import serialize_symbol_overrides
from kartograph.core.domain.models_v4 import DocumentationBlock, SeatingPlan
from kartograph.core.domain.plan_course import UNASSIGNED_COURSE
from kartograph.infrastructure.repositories.v4.grade_store_codec import serialize_grade_store


def serialize_plan(plan: SeatingPlan) -> dict:
    """Wandelt *plan* in ein JSON-kompatibles Dict (Format v4) um.

    Args:
        plan: Zu serialisierender Sitzplan (v4-Domänenmodell).

    Returns:
        Dict, das direkt via ``json.dumps`` gespeichert werden kann.
    """
    # Format v4 kennt genau ein Notenbuch ohne Kurs.
    documentation = serialize_documentation(plan.documentation_of(UNASSIGNED_COURSE))
    return {"format_version": 4, **serialize_shared(plan), "documentation": documentation}


def serialize_shared(plan: SeatingPlan) -> dict:
    """Teile der Plandatei, die in Format v4 und v5 gleich aussehen (v5 entfernt daraus die Namen).

    Args:
        plan: Zu serialisierender Sitzplan.
    """
    return {
        "plan_id": plan.plan_id,
        "meta": _serialize_meta(plan),
        "classroom": _serialize_classroom(plan),
        "tablegroups": _serialize_tablegroups(plan),
        "color_palette": _serialize_color_palette(plan),
        "custom_symbols": _serialize_custom_symbols(plan),
        "symbol_overrides": serialize_symbol_overrides(plan.symbol_overrides),
        "note_columns": serialize_note_columns(plan.note_columns),
        "snapshots": _serialize_snapshots(plan),
    }


# ---------------------------------------------------------------------------
# Interne Hilfsfunktionen
# ---------------------------------------------------------------------------

def _serialize_meta(plan: SeatingPlan) -> dict:
    """Wandelt ``plan.meta`` in ein JSON-Dict um.

    Args:
        plan: Sitzplan, dessen Metadaten serialisiert werden.
    """
    return {
        "name": plan.meta.name,
        "school_year": plan.meta.school_year,
        "created_at": plan.meta.created_at,
        "last_modified": plan.meta.last_modified,
    }


def _serialize_classroom(plan: SeatingPlan) -> dict:
    """Wandelt Lehrertisch und alle Schüler von *plan* in ein JSON-Dict um.

    Args:
        plan: Sitzplan, dessen Klassenraum serialisiert wird.
    """
    ts = plan.classroom.teacher_seat
    return {
        "teacher_seat": {"x": ts.x, "y": ts.y},
        "students": [_serialize_student(s) for s in plan.classroom.students],
    }


def _serialize_student(student) -> dict:
    """Wandelt einen einzelnen Schüler samt Diagnoseprofil in ein JSON-Dict um.

    Args:
        student: Zu serialisierender Schüler.
    """
    payload = {
        "student_id": str(student.student_id),
        "first_name": student.first_name_official,
        "nickname": student.nickname,
        "last_name": student.last_name,
        "seat": {"x": student.seat.x, "y": student.seat.y},
        "diagnostic": {
            "symbols": dict(student.diagnostic.symbols),
            "color_tags": list(student.diagnostic.color_tags),
            "notes": list(student.diagnostic.notes),
            "note_values": dict(student.diagnostic.note_values),
        },
    }
    if student.permanently_absent:  # nur gesetzt geschrieben: Dateien ohne Markierung bleiben unverändert
        payload["permanently_absent"] = True
    return payload


def _serialize_tablegroups(plan: SeatingPlan) -> list:
    """Wandelt alle Tischgruppen samt ihrer Sitz-Geometrie in eine JSON-Liste um.

    Args:
        plan: Sitzplan, dessen Tischgruppen serialisiert werden.
    """
    result = []
    for group in plan.tablegroups:
        result.append({
            "group_id": group.group_id,
            "seats": [
                {
                    "x": seat.x,
                    "y": seat.y,
                    "shift_x": float(seat.shift_x),
                    "shift_y": float(seat.shift_y),
                    "rotation": float(seat.rotation),
                }
                for seat in group.seats
            ],
        })
    return result


def _serialize_color_palette(plan: SeatingPlan) -> dict:
    """Wandelt die Farbpalette von *plan* in ein JSON-Dict um (nur die Bedeutung je Farbe).

    Label und Hex werden nicht geschrieben; sie stehen allein in
    ``COLOR_MARKER_PALETTE``. Ältere Dateien mit diesen Feldern verlieren sie
    beim nächsten Speichern.

    Args:
        plan: Sitzplan, dessen Farbpalette serialisiert wird.
    """
    return {
        key: {"meaning": entry.meaning}
        for key, entry in plan.color_palette.items()
    }


def _serialize_custom_symbols(plan: SeatingPlan) -> dict:
    """Wandelt die eigenen Doku-Symbole von *plan* in ein JSON-Dict um.

    Args:
        plan: Sitzplan, dessen eigene Symbole serialisiert werden.
    """
    return {
        symbol_id: {"id": cs.id, "glyph": cs.glyph, "meaning": cs.meaning, "shortcut": cs.shortcut}
        for symbol_id, cs in plan.custom_symbols.items()
    }


def serialize_documentation(doc: DocumentationBlock) -> dict:
    """Wandelt Notenspalten, Gewichtung, Noten und Sessions eines Notenbuchs in ein JSON-Dict um.

    Args:
        doc: Noten und Tagesdoku eines Kurses.
    """
    return {
        "grade_columns": [
            {
                "column_id": col.column_id,
                "category": col.category,
                "title": col.title,
                "created_at": col.created_at,
                "weight": col.weight,
                **({"exam_id": col.exam_id} if col.exam_id else {}),
            }
            for col in doc.grade_columns
        ],
        "grade_weighting": {
            "written_percent": doc.weighting.written_percent,
            "sonstige_percent": doc.weighting.sonstige_percent,
        },
        "grade_scale": doc.grade_scale,
        **serialize_grade_store(doc),
        "sessions": _serialize_sessions(doc),
    }


def _serialize_snapshots(plan: SeatingPlan) -> list:
    """Wandelt alle Snapshots von *plan* in eine JSON-Liste um.

    Args:
        plan: Sitzplan, dessen Snapshots serialisiert werden.
    """
    result = []
    for snapshot in plan.snapshots:
        result.append({
            "snapshot_id": snapshot.snapshot_id,
            "name": snapshot.name,
            "created_at": snapshot.created_at,
            "last_used_at": snapshot.last_used_at,
            "teacher_seat": {"x": snapshot.teacher_seat.x, "y": snapshot.teacher_seat.y},
            "seats": {
                str(student_id): {"x": seat.x, "y": seat.y}
                for student_id, seat in snapshot.seats.items()
            },
        })
    return result


def _serialize_sessions(doc) -> list:
    """Wandelt alle Sessions von *doc* in eine JSON-Liste um.

    Symbol-Stärken außerhalb von 1–3 und nicht in Zahlen umwandelbare
    Noten werden verworfen. Leere Einträge (ohne Symbole, Noten, Notiz
    oder Mitarbeit-Bewertung) sowie Sessions ohne verbleibende Einträge
    werden komplett weggelassen, damit die gespeicherte Datei nicht mit
    Leerdaten aufgebläht wird.

    Args:
        doc: Dokumentationsblock, dessen Sessions serialisiert werden.
    """
    result = []
    for session in doc.sessions:
        serialized_entries: dict[str, dict] = {}
        for student_id, entry in session.entries.items():
            if not entry.has_content():
                continue
            entry_symbols: dict[str, int] = {}
            for symbol, strength in entry.symbols.items():
                symbol = str(symbol).strip()
                if not symbol:
                    continue
                try:
                    parsed = int(strength)
                except (TypeError, ValueError):
                    continue
                if 1 <= parsed <= 3:
                    entry_symbols[symbol] = parsed
            note = entry.note.strip()
            if not entry_symbols and not note and entry.participation is None:
                continue
            serialized_entries[str(student_id)] = {
                "symbols": entry_symbols,
                "note":    note,
                "participation": entry.participation,
            }
        if not serialized_entries:
            continue
        result.append({
            "date":    session.date,
            "entries": serialized_entries,
        })
    return result
