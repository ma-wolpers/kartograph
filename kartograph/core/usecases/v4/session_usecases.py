"""Usecases für Session-Operationen (Anlegen, Umbenennen, Eintrag setzen).

Sessions ersetzen das frühere ``documentation_dates``-Konzept. Statt einer
globalen Datumsliste gibt es eine geordnete Liste von ``Session``-Objekten,
die alle Einträge für einen Unterrichtstag kapseln.
"""

from __future__ import annotations

from copy import deepcopy

from kartograph.core.domain.models_v4 import SeatingPlan, Session, SessionEntry
from kartograph.core.domain.permanent_absence import accepts_entries
from kartograph.core.domain.plan_course import PlanCourse
from kartograph.core.domain.student_id import StudentId
from kartograph.core.usecases.v4._shared import _normalize_doc_date


def ensure_session(plan: SeatingPlan, course: PlanCourse, date: str | None = None) -> SeatingPlan:
    """Stellt sicher, dass eine Session für *date* im Plan vorhanden ist.

    Ist die Session bereits vorhanden, wird der Plan unverändert zurückgegeben.
    Fehlt *date* oder ist None, wird das heutige Datum verwendet.

    Args:
        plan: Ausgangsplan.
        course: Kurs, dessen Notenbuch geändert wird.
        date: Datum im Format YYYY-MM-DD (optional).

    Returns:
        Neuer Plan mit der sichergestellten Session.
    """
    date_key = _normalize_doc_date(date)
    if plan.documentation_of(course).session_for_date(date_key) is not None:
        return deepcopy(plan)
    next_plan = deepcopy(plan)
    next_plan.documentation_of(course).sessions.append(Session(date=date_key))
    next_plan.documentation_of(course).sessions.sort(key=lambda s: s.date)
    return next_plan


def set_entry(plan: SeatingPlan, course: PlanCourse, student_id: StudentId, date: str | None, entry: SessionEntry) -> SeatingPlan:
    """Ersetzt den Doku-Eintrag einer Person an *date* vollständig (Einfügen, Löschen).

    Einzige Regel für "ganzen Tageseintrag schreiben": ein Eintrag mit Inhalt
    legt die Session bei Bedarf an und wird als Kopie gespeichert; ein leerer
    Eintrag entfernt den bisherigen, ohne eine Session anzulegen. Unbekannte
    Personen, leere Tische und dauerhaft Abwesende bleiben unverändert
    (``accepts_entries``). Das Diagnoseprofil bleibt unberührt -- wie beim
    Umschalten einzelner Symbole in der Datenansicht.

    Args:
        plan: Ausgangsplan.
        course: Kurs, dessen Notenbuch geändert wird.
        student_id: Betroffene Person.
        date: Datum im Format YYYY-MM-DD (None = heute).
        entry: Neuer Eintrag (Symbole, Notiz, Mitarbeit); leer = löschen.

    Returns:
        Neuer Plan.
    """
    student = plan.classroom.student_by_id(student_id)
    if student is None or not accepts_entries(student):
        return deepcopy(plan)
    date_key = _normalize_doc_date(date)
    if not entry.has_content():
        next_plan = deepcopy(plan)
        session = next_plan.documentation_of(course).session_for_date(date_key)
        if session is not None:
            session.entries.pop(student_id, None)
        return next_plan
    next_plan = ensure_session(plan, course, date_key)
    next_plan.documentation_of(course).session_for_date(date_key).entries[student_id] = deepcopy(entry)
    return next_plan


def rename_session_date(plan: SeatingPlan, course: PlanCourse, old_date: str, new_date: str) -> SeatingPlan:
    """Benennt eine Session um und migriert alle Einträge auf das neue Datum.

    Existiert unter *new_date* bereits eine Session, werden Symbole, Noten,
    Notizen und Mitarbeit-Bewertungen aus *old_date* zusammengeführt
    (bestehende Werte bleiben). Bei einem echten Konflikt (beide Tage haben
    bereits eine unterschiedliche Mitarbeit-Bewertung für denselben Schüler)
    gewinnt die Bewertung des Ziel-Termins (*new_date*), analog zur bereits
    bestehenden Regel für Notizen.

    Args:
        plan: Ausgangsplan.
        course: Kurs, dessen Notenbuch geändert wird.
        old_date: Bisheriger Datumstring.
        new_date: Neuer Datumstring; leer/None ergibt das heutige Datum.

    Returns:
        Neuer Plan mit umbenannter Session.
    """
    clean_old = str(old_date or "").strip()
    clean_new = _normalize_doc_date(new_date)
    if not clean_old or clean_old == clean_new:
        return deepcopy(plan)

    next_plan = deepcopy(plan)
    old_session = next_plan.documentation_of(course).session_for_date(clean_old)
    if old_session is None:
        return next_plan

    new_session = next_plan.documentation_of(course).session_for_date(clean_new)
    if new_session is None:
        old_session.date = clean_new
        next_plan.documentation_of(course).sessions.sort(key=lambda s: s.date)
        return next_plan

    # Merge old into existing new
    for student_id, old_entry in old_session.entries.items():
        existing = new_session.entries.get(student_id)
        if existing is None:
            new_session.entries[student_id] = deepcopy(old_entry)
        else:
            existing.symbols.update(old_entry.symbols)
            if old_entry.note.strip() and not existing.note.strip():
                existing.note = old_entry.note.strip()
            if old_entry.participation is not None and existing.participation is None:
                existing.participation = old_entry.participation

    next_plan.documentation_of(course).sessions = [
        s for s in next_plan.documentation_of(course).sessions if s.date != clean_old
    ]
    next_plan.documentation_of(course).sessions.sort(key=lambda s: s.date)
    return next_plan
