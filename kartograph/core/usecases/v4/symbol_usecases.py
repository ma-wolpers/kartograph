"""Usecases für Symbol-Operationen (diagnostisch + dokumentationsgebunden).

Diagnostische Symbole (z.B. „Laptop") beschreiben den Schüler dauerhaft.
Dokumentationssymbole (z.B. „Beteiligung") sind sessions-/datumsgebunden.
"""

from __future__ import annotations

from copy import deepcopy

from kartograph.core.domain.models_v4 import SeatingPlan
from kartograph.core.domain.permanent_absence import accepts_entries
from kartograph.core.domain.plan_course import PlanCourse
from kartograph.core.domain.student_id import StudentId
from kartograph.core.domain.symbol_catalog import symbol_level
from kartograph.core.domain.symbol_toggle import next_symbol_toggle_strength
from kartograph.core.usecases.v4._shared import _normalize_doc_date
from kartograph.core.usecases.v4.session_usecases import ensure_session


def toggle_diagnostic_symbol(
    plan: SeatingPlan, course: PlanCourse, student_id: StudentId, date: str | None, symbol: str
) -> SeatingPlan:
    """Wechselt den Zähler eines diagnostischen Symbols zyklisch (0→1→2→3→0) und dokumentiert ihn.

    Profil und Doku-Eintrag des Datums ändern sich gemeinsam, damit ein
    Tastendruck genau ein Undo-Schritt ist. Bei Zähler 0 verschwinden beide Einträge.

    Args:
        plan: Ausgangsplan.
        course: Kurs, dessen Notenbuch geändert wird.
        student_id: ID des betroffenen Schülers.
        date: Datum des Doku-Eintrags im Format YYYY-MM-DD (None = heute).
        symbol: Symbolname (z.B. ``"Laptop"``).

    Returns:
        Neuer Plan mit dem aktualisierten Symbolzähler; bei unbekannter ID unverändert.
    """
    student = plan.classroom.student_by_id(student_id)
    if student is None or not accepts_entries(student):
        return deepcopy(plan)
    current = int(student.diagnostic.symbols.get(symbol, 0))
    next_count = next_symbol_toggle_strength(current, is_diagnostic=True)

    next_plan = record_symbol(plan, course, student_id, date, symbol, next_count)
    symbols = next_plan.classroom.student_by_id(student_id).diagnostic.symbols
    if next_count == 0:
        symbols.pop(symbol, None)
    else:
        symbols[symbol] = next_count
    return next_plan


def record_symbol(
    plan: SeatingPlan,
    course: PlanCourse,
    student_id: StudentId,
    date: str | None,
    symbol: str,
    strength: int,
) -> SeatingPlan:
    """Setzt oder entfernt ein Dokumentationssymbol für ein bestimmtes Datum.

    Stärke 0 entfernt den Eintrag. Stärken außerhalb von 1–3 werden geclampt.
    Die Session wird bei Bedarf angelegt.

    Args:
        plan: Ausgangsplan.
        course: Kurs, dessen Notenbuch geändert wird.
        student_id: ID des betroffenen Schülers.
        date: Datum im Format YYYY-MM-DD (None = heute).
        symbol: Symbolname.
        strength: Neue Stärke (0 = löschen, 1–3 = setzen).

    Returns:
        Neuer Plan mit dem aktualisierten Dokumentationseintrag.
    """
    clean_symbol = str(symbol or "").strip()
    if not clean_symbol:
        return deepcopy(plan)

    next_plan = ensure_session(plan, course, date)
    apply_symbol_strength_in_place(next_plan, course, student_id, date, clean_symbol, strength)
    return next_plan


def apply_symbol_strength_in_place(
    plan: SeatingPlan,
    course: PlanCourse,
    student_id: StudentId,
    date: str | None,
    symbol: str,
    strength: int,
) -> None:
    """Setzt/entfernt ein Dokumentationssymbol direkt in *plan* (ohne Kopie).

    Einzige Stelle der Regel "Stärke 0 entfernt, sonst auf 1–3 clampen, leere
    Einträge verschwinden". Nur für Usecases gedacht, die *plan* bereits
    selbst kopiert und die Session per ``ensure_session`` angelegt haben —
    so kostet z. B. das Setzen mehrerer Symbole in einem Schritt nur eine
    Plankopie statt einer pro Symbol. Unbenannte Schüler und fehlende
    Sessions werden still übergangen.

    Args:
        plan: Bereits kopierter Plan, der verändert wird.
        course: Kurs, dessen Notenbuch geändert wird.
        student_id: ID des betroffenen Schülers.
        date: Datum im Format YYYY-MM-DD (None = heute).
        symbol: Bereits bereinigter Symbolname.
        strength: Neue Stärke (0 = löschen, 1–3 = setzen).
    """
    student = plan.classroom.student_by_id(student_id)
    if student is None or not accepts_entries(student):
        return
    session = plan.documentation_of(course).session_for_date(_normalize_doc_date(date))
    if session is None:
        return

    try:
        parsed = int(strength)
    except (TypeError, ValueError):
        parsed = 0

    entry = session.ensure_entry(student_id)
    if parsed <= 0:
        entry.symbols.pop(symbol, None)
    else:
        entry.symbols[symbol] = symbol_level(parsed)

    if not entry.has_content():
        session.entries.pop(student_id, None)


def summarize_latest_symbols(plan: SeatingPlan, course: PlanCourse | None, student_id: StudentId) -> dict[str, int]:
    """Gibt die jeweils neuesten Symbol-Stärken eines Schülers zurück.

    Iteriert alle Sessions chronologisch; spätere Einträge überschreiben
    frühere Werte für dasselbe Symbol.

    Args:
        plan: Plan, aus dem gelesen wird.
        course: Kurs, dessen Notenbuch gelesen wird; ``None`` (kein Kurs gewählt) heißt leer.
        student_id: ID des Schülers.

    Returns:
        Dict von Symbolname → neueste Stärke (1–3). Leer, wenn keine Einträge.
    """
    student = plan.classroom.student_by_id(student_id)
    if student is None or not student.is_named():
        return {}

    summary: dict[str, int] = {}
    for session in sorted(plan.documentation_or_empty(course).sessions, key=lambda s: s.date):
        entry = session.entry_for(student_id)
        if entry is not None:
            summary.update(entry.symbols)
    return summary


def summarize_latest_symbols_by_student(plan: SeatingPlan, course: PlanCourse | None) -> dict[StudentId, dict[str, int]]:
    """Berechnet für alle Schüler gleichzeitig die jeweils neuesten Symbol-Stärken.

    Iteriert alle Sessions genau einmal in Datumsreihenfolge, statt (wie ein
    naiver pro-Schüler-Aufruf von :func:`summarize_latest_symbols` es täte)
    für jeden Schüler erneut zu sortieren und zu scannen. Für Hot Paths, die
    die Zusammenfassung mehrerer/aller Schüler gleichzeitig brauchen
    (Doku-Tabelle, Raster-Redraw) — Einzelabfragen bleiben bei
    :func:`summarize_latest_symbols`.

    Args:
        plan: Plan, aus dem gelesen wird.
        course: Kurs, dessen Notenbuch gelesen wird; ``None`` (kein Kurs gewählt) heißt leer.

    Returns:
        Dict von StudentId → (Dict von Symbolname → neueste Stärke). Schüler
        ohne jegliche Symbol-Einträge fehlen im Ergebnis.
    """
    summaries: dict[StudentId, dict[str, int]] = {}
    for session in sorted(plan.documentation_or_empty(course).sessions, key=lambda s: s.date):
        for student_id, entry in session.entries.items():
            if not entry.symbols:
                continue
            summaries.setdefault(student_id, {}).update(entry.symbols)
    return summaries
