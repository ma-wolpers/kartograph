"""Handler für "Abgaben zählen": lösen die Symbolnamen aus dem Katalog auf und speichern undo-fähig."""

from __future__ import annotations

import dataclasses

from kartograph.application.app_state import AppState
from kartograph.application.handler_context import HandlerContext
from kartograph.application.handlers._shared import _commit_plan_change, requires_course
from kartograph.core.domain.submission_status import (
    ABSENT_CODEPOINT,
    CatalogSymbolMissing,
    resolve_symbol_name,
    submission_symbol_names,
)
from kartograph.core.intents.submission_intents import ApplyMissingSubmissionsIntent, SetSubmissionStatusIntent
from kartograph.core.usecases.v4.submission_usecases import apply_missing_submissions, set_submission_status


@requires_course
def handle_apply_missing_submissions(
    intent: ApplyMissingSubmissionsIntent, state: AppState, ctx: HandlerContext
) -> AppState:
    """Setzt X für alle Personen ohne Abgabe gemäß *intent*.

    Fehlt eines der benötigten Symbole im Katalog, bleibt der Plan
    unverändert und die Statuszeile nennt den fehlenden Codepoint.

    Args:
        intent: Datum, Abgebende, Abwesenden-Wahl und Modus.
        state: Aktueller AppState.
        ctx: Handler-Kontext (Repository, History).
    """
    try:
        names = submission_symbol_names(state.symbol_catalog)
        absent = resolve_symbol_name(state.symbol_catalog, ABSENT_CODEPOINT)
    except CatalogSymbolMissing as err:
        return dataclasses.replace(state, status_message=str(err))
    next_plan = apply_missing_submissions(
        state.current_plan, state.active_course,
        intent.date,
        intent.submitted,
        names,
        absent_symbol=absent,
        mark_absent=intent.mark_absent,
        mode="complement" if intent.mode == "complement" else "replace",
    )
    return _commit_plan_change(state, ctx, next_plan)


@requires_course
def handle_set_submission_status(intent: SetSubmissionStatusIntent, state: AppState, ctx: HandlerContext) -> AppState:
    """Setzt den Abgabestatus einer Person (genau eines von ✓/◐/X).

    Args:
        intent: Person, Datum und Status.
        state: Aktueller AppState.
        ctx: Handler-Kontext (Repository, History).
    """
    try:
        names = submission_symbol_names(state.symbol_catalog)
    except CatalogSymbolMissing as err:
        return dataclasses.replace(state, status_message=str(err))
    next_plan = set_submission_status(state.current_plan, state.active_course, intent.student_id, intent.date, intent.status, names)
    # Jede Bewertung ist eine eigene Entscheidung: nie mit der vorigen zusammenfassen.
    return _commit_plan_change(state, ctx, next_plan)
