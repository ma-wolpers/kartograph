from __future__ import annotations

from kartograph.application.app_state import AppState
from kartograph.application.handler_context import HandlerContext
from kartograph.application.handlers._shared import _commit_plan_change, requires_course
from kartograph.core.intents.symbol_intents import (
    RecordDocumentationSymbolIntent,
    ToggleDiagnosticSymbolIntent,
)
from kartograph.core.usecases.v4.symbol_usecases import record_symbol, toggle_diagnostic_symbol


@requires_course
def handle_toggle_diagnostic_symbol(
    intent: ToggleDiagnosticSymbolIntent, state: AppState, ctx: HandlerContext
) -> AppState:
    """Schaltet ein Diagnose-Symbol um und trägt es am Datum ein, als ein Undo-Schritt.

    Args:
        intent: Schüler-ID, Datum des Doku-Eintrags und umzuschaltendes Symbol.
        state: Aktueller AppState.
        ctx: Handler-Kontext (Repository, History).
    """
    next_plan = toggle_diagnostic_symbol(state.current_plan, state.active_course, intent.student_id, intent.date, intent.symbol)
    return _commit_plan_change(state, ctx, next_plan)


@requires_course
def handle_record_documentation_symbol(
    intent: RecordDocumentationSymbolIntent, state: AppState, ctx: HandlerContext
) -> AppState:
    """Trägt die Symbolstärke aus *intent* für den Schüler an diesem Datum in die Dokumentation ein (0 = löschen).

    Args:
        intent: Schüler-ID, Datum, Symbol und einzutragende Stärke.
        state: Aktueller AppState.
        ctx: Handler-Kontext (Repository, History).
    """
    next_plan = record_symbol(
        state.current_plan, state.active_course, intent.student_id, intent.date, intent.symbol, intent.strength
    )
    return _commit_plan_change(state, ctx, next_plan)
