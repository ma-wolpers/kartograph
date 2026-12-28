from __future__ import annotations

import dataclasses
from copy import deepcopy
from datetime import date

from kartograph.application.app_state import AppState
from kartograph.application.handler_context import HandlerContext
from kartograph.application.handlers._shared import _commit_plan_change, requires_course
from kartograph.core.domain.models_v4 import SeatingPlan, SessionEntry
from kartograph.core.domain.note_column_kinds import format_date_value
from kartograph.core.domain.plan_course import PlanCourse
from kartograph.core.intents.session_intents import (
    AddSessionIntent,
    ClearDocEntryIntent,
    DeleteSessionIntent,
    GoToTodayIntent,
    NavigateSessionIntent,
    RenameSessionIntent,
    SetDocEntryIntent,
)
from kartograph.core.usecases.v4.session_usecases import ensure_session, rename_session_date, set_entry


def _delete_session(plan: SeatingPlan, course: PlanCourse, target_date: str) -> SeatingPlan:
    """Entfernt die Session an *target_date* (inkl. aller Einträge) aus dem Plan.

    Args:
        plan: Plan, aus dem die Session entfernt wird.
        course: Kurs, dessen Notenbuch geändert wird.
        target_date: Datum (YYYY-MM-DD) der zu löschenden Session.
    """
    next_plan = deepcopy(plan)
    next_plan.documentation_of(course).sessions = [
        s for s in next_plan.documentation_of(course).sessions if s.date != target_date
    ]
    return next_plan


@requires_course
def handle_add_session(intent: AddSessionIntent, state: AppState, ctx: HandlerContext) -> AppState:
    """Stellt sicher, dass für *intent.date* eine Session existiert, und wählt sie aus.

    Args:
        intent: Datum (YYYY-MM-DD), für das eine Session sichergestellt wird.
        state: Aktueller AppState.
        ctx: Handler-Kontext (Repository, History).
    """
    next_plan = ensure_session(state.current_plan, state.active_course, intent.date)
    return dataclasses.replace(
        _commit_plan_change(state, ctx, next_plan),
        doc_selected_date=intent.date,
    )


@requires_course
def handle_rename_session(intent: RenameSessionIntent, state: AppState, ctx: HandlerContext) -> AppState:
    """Verlegt einen Dokumentationstermin auf ein anderes Datum (ein Undo-Schritt) und wählt ihn aus.

    Einträge wandern mit; gibt es das Zieldatum schon, werden sie
    zusammengeführt (``rename_session_date``). Hatte der alte Termin noch keine
    Session (z. B. die heutige Spalte), entsteht die neue leer -- im selben Schritt.

    Args:
        intent: Altes und neues Datum (YYYY-MM-DD).
        state: Aktueller AppState.
        ctx: Handler-Kontext (Repository, History).
    """
    renamed = rename_session_date(state.current_plan, state.active_course, intent.old_date, intent.new_date)
    next_plan = ensure_session(renamed, state.active_course, intent.new_date)
    return dataclasses.replace(
        _commit_plan_change(state, ctx, next_plan, status=f"Termin auf {format_date_value(intent.new_date)} verlegt"),
        doc_selected_date=intent.new_date,
    )


@requires_course
def handle_delete_session(intent: DeleteSessionIntent, state: AppState, ctx: HandlerContext) -> AppState:
    """Löscht die Session aus *intent*; hebt die Datumsauswahl auf, falls sie diese betraf.

    Args:
        intent: Datum (YYYY-MM-DD) der zu löschenden Session.
        state: Aktueller AppState.
        ctx: Handler-Kontext (Repository, History).
    """
    next_plan = _delete_session(state.current_plan, state.active_course, intent.date)
    cleared_date = None if state.doc_selected_date == intent.date else state.doc_selected_date
    return dataclasses.replace(
        _commit_plan_change(state, ctx, next_plan),
        doc_selected_date=cleared_date,
    )


def handle_navigate_session(intent: NavigateSessionIntent, state: AppState, ctx: HandlerContext) -> AppState:
    """Wählt das vorige/nächste Datum relativ zu ``state.doc_selected_date`` (*intent.direction*).

    Ist die aktuelle Auswahl in der Datumsliste nicht (mehr) enthalten,
    springt die Auswahl auf das späteste Datum statt eine Richtung zu
    interpretieren — es gibt sonst keinen sinnvollen "relativ zu was".

    Args:
        intent: Navigationsrichtung ("prev" oder "next").
        state: Aktueller AppState.
        ctx: Handler-Kontext (von diesem Handler nicht benötigt).
    """
    if state.current_plan is None:
        return state
    # Heutiges Datum ist immer navigierbar, auch ohne gespeicherte Session
    # (entspricht der virtuellen "Heute"-Spalte in der Doku-Tabelle, s. GUI).
    dates = sorted(set(state.current_plan.documentation_or_empty(state.active_course).all_dates()) | {date.today().isoformat()})
    if not dates:
        return state
    current = state.doc_selected_date
    if current not in dates:
        idx = len(dates) - 1
    else:
        idx = dates.index(current)
        if intent.direction == "prev":
            idx = max(0, idx - 1)
        else:
            idx = min(len(dates) - 1, idx + 1)
    return dataclasses.replace(state, doc_selected_date=dates[idx])


def handle_go_to_today(intent: GoToTodayIntent, state: AppState, ctx: HandlerContext) -> AppState:
    """Wählt das heutige Datum als aktuellen Dokumentationstermin (legt noch keine Session an).

    Args:
        intent: Trägt keine Felder.
        state: Aktueller AppState.
        ctx: Handler-Kontext (von diesem Handler nicht benötigt).
    """
    return dataclasses.replace(state, doc_selected_date=date.today().isoformat())


@requires_course
def handle_clear_doc_entry(intent: ClearDocEntryIntent, state: AppState, ctx: HandlerContext) -> AppState:
    """Löscht den Dokumentationseintrag eines Schülers an *intent.date*.

    Args:
        intent: Schüler-ID und Datum (YYYY-MM-DD) des zu löschenden Eintrags.
        state: Aktueller AppState.
        ctx: Handler-Kontext (Repository, History).
    """
    next_plan = set_entry(state.current_plan, state.active_course, intent.student_id, intent.date, SessionEntry())
    return _commit_plan_change(state, ctx, next_plan)


@requires_course
def handle_set_doc_entry(intent: SetDocEntryIntent, state: AppState, ctx: HandlerContext) -> AppState:
    """Ersetzt den Dokumentationseintrag einer Person an *intent.date* (Einfügen, ein Undo-Schritt).

    Args:
        intent: Person, Datum (YYYY-MM-DD) und neuer Eintrag.
        state: Aktueller AppState.
        ctx: Handler-Kontext (Repository, History).
    """
    next_plan = set_entry(state.current_plan, state.active_course, intent.student_id, intent.date, intent.entry)
    return _commit_plan_change(state, ctx, next_plan)
