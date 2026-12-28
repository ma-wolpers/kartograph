"""Handler für Löschläufe und Tischvorlagen."""

from __future__ import annotations

import dataclasses
import logging

from kartograph.application.app_state import AppState, InteractionMode
from kartograph.application.handler_context import HandlerContext
from kartograph.application.handlers._shared import _commit_plan_change, _refresh_plan_list, requires_open_plan
from kartograph.core.domain.list_action_history import ListActionHistory
from kartograph.core.domain.settings import resolve_plans_dir
from kartograph.core.domain.student_clipboard import StudentClipboard
from kartograph.core.intents.retention_intents import ApplySeatingTemplateIntent, RunRetentionIntent
from kartograph.core.usecases.leftover_usecases import apply_seating_template

_log = logging.getLogger("kartograph.handlers.retention")


def handle_run_retention(intent: RunRetentionIntent, state: AppState, ctx: HandlerContext) -> AppState:
    """Stellt zurück und löscht, was bestätigt wurde.

    Nach jedem Löschversuch, auch einem gescheiterten, ist kein Plan mehr offen, und
    Verläufe wie Zwischenablage sind leer. Sonst brächte ein Undo oder das nächste
    Speichern gelöschte Daten zurück.

    Args:
        intent: Entscheidungen aus dem Dialog.
        state: Aktueller AppState; ausstehende Änderungen müssen schon gespeichert sein.
        ctx: Handler-Kontext (Löschfristen, Verläufe).
    """
    plans_dir = resolve_plans_dir(state.settings.plans_dir, ctx.default_plans_dir)
    try:
        if intent.defer:
            ctx.retention.defer(plans_dir, intent.defer)
        deleted = ctx.retention.run(plans_dir, intent.delete, intent.policy, intent.today) if intent.delete else 0
        message = ", ".join(
            text for count, text in (
                (deleted, f"{deleted} endgültig gelöscht"), (len(intent.defer), f"{len(intent.defer)} zurückgestellt")
            ) if count
        )
    except Exception as error:
        _log.exception("handle_run_retention failed")
        message = f"Löschen nicht abgeschlossen: {error}"
    if not intent.delete:
        return dataclasses.replace(state, status_message=message)

    ctx.history.discard()
    ctx.list_history = ListActionHistory()
    ctx.clipboard = StudentClipboard()
    return dataclasses.replace(
        state,
        current_plan=None,
        current_plan_path=None,
        active_course=None,
        plan_list=_refresh_plan_list(state, ctx),
        interaction_mode=InteractionMode.LIST,
        can_undo=False,
        can_redo=False,
        status_message=message,
    )


@requires_open_plan
def handle_apply_seating_template(intent: ApplySeatingTemplateIntent, state: AppState, ctx: HandlerContext) -> AppState:
    """Stellt die Tische einer Vorlage im offenen, noch leeren Sitzplan auf (ein Undo-Schritt).

    Args:
        intent: Vorlage.
        state: Aktueller AppState.
        ctx: Handler-Kontext (Repository, History).
    """
    try:
        plan = apply_seating_template(state.current_plan, intent.template)
    except ValueError as error:
        return dataclasses.replace(state, status_message=str(error))
    return _commit_plan_change(state, ctx, plan, status="Tischanordnung übernommen")
