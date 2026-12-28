"""Handler für die Übernahme alter Pläne in eine Lerngruppe."""

from __future__ import annotations

import dataclasses
import logging

from kartograph.application.app_state import AppState
from kartograph.application.handler_context import HandlerContext
from kartograph.application.handlers._shared import _refresh_plan_list
from kartograph.application.handlers.plan_handlers import handle_open_plan
from kartograph.core.intents.plan_intents import OpenPlanIntent
from kartograph.core.intents.takeover_intents import TakeOverPlanIntent
from kartograph.core.usecases.takeover_merge import take_over

_log = logging.getLogger("kartograph.handlers.takeover")


def handle_take_over_plan(intent: TakeOverPlanIntent, state: AppState, ctx: HandlerContext) -> AppState:
    """Übernimmt einen alten Plan als Kurs und öffnet danach die Lerngruppe.

    Liest beide Pläne und das Register frisch, prüft alles und schreibt erst dann.
    Nicht per Undo umkehrbar: Der alte Plan bleibt im Archiv, und der Undo-Verlauf
    wird verworfen, damit er nicht zum alten Stand zurückführt.

    Args:
        intent: Alle Entscheidungen des Assistenten.
        state: Aktueller AppState.
        ctx: Handler-Kontext (Repository, History).

    Returns:
        Zustand mit geöffneter Lerngruppe; bei einem Fehler der bisherige mit Meldung.
    """
    repository, plans_dir = ctx.plan_repository, intent.source_path.parent
    try:
        source = repository.load_plan(intent.source_path)
        target_path = repository.group_plan_path(plans_dir, intent.group_name)
        target = repository.open_plan(target_path) if target_path is not None else None
        plan = take_over(
            source,
            target,
            repository.load_register(plans_dir).persons,
            course=intent.course,
            grade_level=intent.grade_level,
            persons=intent.persons,
            answers=intent.answers,
            use_incoming_seats=intent.use_incoming_seats,
        )
        path = repository.store_takeover(
            intent.source_path, plan, target_path=target_path, group_name=intent.group_name, kind=intent.kind
        )
    except ValueError as error:
        return dataclasses.replace(state, status_message=str(error))
    except Exception as error:
        _log.exception("handle_take_over_plan: failed for %s", intent.source_path)
        return dataclasses.replace(state, plan_list=_refresh_plan_list(state, ctx), status_message=f"Fehler bei der Übernahme: {error}")

    ctx.history.discard()
    opened = handle_open_plan(OpenPlanIntent(plan_path=path, course=intent.course), state, ctx)
    return dataclasses.replace(
        opened, status_message=f"{intent.course.label()} übernommen. Der alte Plan liegt im Archiv."
    )
