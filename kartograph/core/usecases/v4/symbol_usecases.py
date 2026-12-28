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


def summarize_latest_symbols_by_student(plan: SeatingPlan, course: PlanCourse | None) -> dict[StudentId, dict[str, int]]:
    """Neueste Symbolstärken je Person in der Tagesdoku eines Kurses (spätere Tage überschreiben frühere).

    Für Anzeigen des Kurses (Zusammenfassungsspalte). Was am Tisch steht, gilt für
    alle Kurse und kommt aus ``desk_symbols_by_student``.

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


def desk_symbols_by_student(plan: SeatingPlan) -> dict[StudentId, dict[str, int]]:
    """Symbole, die am Tisch stehen (Raster, PDF), je Person und unabhängig vom gewählten Kurs.

    Diagnosesymbole gelten für die ganze Lerngruppe, eingetragen werden sie aber in
    der Tagesdoku eines Kurses. Je Symbol zählt deshalb der jüngste Tag über alle
    Kurse. Stehen an diesem Tag in zwei Kursen verschiedene Stärken, entscheidet das
    Diagnoseprofil, weil es bei jedem Umschalten mitgeführt wird. Was nur im Profil
    steht (z. B. weil der Kurs mit dem Eintrag entfernt wurde), gilt weiter.

    Args:
        plan: Plan der Lerngruppe.

    Returns:
        Person → (Symbolname → Stärke); ohne Symbole fehlt die Person.
    """
    newest: dict[StudentId, dict[str, tuple[str, set[int]]]] = {}
    for book in plan.course_books:
        for session in book.documentation.sessions:
            for student_id, entry in session.entries.items():
                for symbol, strength in entry.symbols.items():
                    per_symbol = newest.setdefault(student_id, {})
                    date, strengths = per_symbol.get(symbol, ("", set()))
                    if session.date > date:
                        per_symbol[symbol] = (session.date, {strength})
                    elif session.date == date:
                        strengths.add(strength)

    result: dict[StudentId, dict[str, int]] = {}
    for student in plan.classroom.students:
        profile = student.diagnostic.symbols
        documented = {
            symbol: profile.get(symbol, max(strengths)) if len(strengths) > 1 else next(iter(strengths))
            for symbol, (_date, strengths) in newest.get(student.student_id, {}).items()
        }
        symbols = {**profile, **documented}
        if symbols and student.is_named():
            result[student.student_id] = symbols
    return result
