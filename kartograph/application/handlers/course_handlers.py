"""Handler für Kurswahl, Kurse und Mitglieder ohne Platz."""

from __future__ import annotations

import dataclasses

from kartograph.application.app_state import AppState
from kartograph.application.handler_context import HandlerContext
from kartograph.application.handlers._shared import _commit_plan_change, _with_course, requires_open_plan
from kartograph.core.intents.course_intents import (
    AddCourseIntent,
    AddMembersIntent,
    RemoveCourseIntent,
    RemoveUnseatedMembersIntent,
    SeatMembersIntent,
    SelectCourseIntent,
)
from kartograph.core.usecases.course_usecases import add_course, remove_course
from kartograph.core.usecases.member_usecases import add_members, remove_unseated_members, seat_members


@requires_open_plan
def handle_select_course(intent: SelectCourseIntent, state: AppState, ctx: HandlerContext) -> AppState:
    """Wählt den Kurs, dessen Notenbuch gezeigt wird (reiner Ansichtswechsel).

    Args:
        intent: Gewünschter Kurs oder ``None``.
        state: Aktueller AppState.
        ctx: Handler-Kontext (nicht benötigt).
    """
    if intent.course is not None and not state.current_plan.has_course(intent.course):
        return dataclasses.replace(state, status_message=f"Den Kurs {intent.course.label()} gibt es hier nicht mehr")
    return _with_course(state, intent.course)


@requires_open_plan
def handle_add_course(intent: AddCourseIntent, state: AppState, ctx: HandlerContext) -> AppState:
    """Legt einen Kurs an und wählt ihn (ein Undo-Schritt).

    Nur Pläne mit Lerngruppe können Kurse führen; ein Plan im alten Format muss
    zuerst übernommen werden.

    Args:
        intent: Kurs, Stufe und Vorlage.
        state: Aktueller AppState.
        ctx: Handler-Kontext (Repository, History).
    """
    if not state.current_plan.group_id:
        return dataclasses.replace(state, status_message="Dieser Plan ist noch keiner Lerngruppe zugeordnet")
    try:
        plan = add_course(state.current_plan, intent.course, intent.grade_level, template=intent.template)
    except ValueError as error:
        return dataclasses.replace(state, status_message=str(error))
    changed = _commit_plan_change(state, ctx, plan, status=f"Kurs {intent.course.label()} angelegt")
    return _with_course(changed, intent.course)


@requires_open_plan
def handle_remove_course(intent: RemoveCourseIntent, state: AppState, ctx: HandlerContext) -> AppState:
    """Entfernt einen Kurs samt Noten und Tagesdoku (ein Undo-Schritt).

    Args:
        intent: Zu entfernender Kurs.
        state: Aktueller AppState.
        ctx: Handler-Kontext (Repository, History).
    """
    if not state.current_plan.has_course(intent.course):
        return dataclasses.replace(state, status_message=f"Den Kurs {intent.course.label()} gibt es hier nicht mehr")
    plan = remove_course(state.current_plan, intent.course)
    return _commit_plan_change(state, ctx, plan, status=f"Kurs {intent.course.label()} entfernt")


@requires_open_plan
def handle_add_members(intent: AddMembersIntent, state: AppState, ctx: HandlerContext) -> AppState:
    """Nimmt Personen ohne Platz in die Lerngruppe auf (ein Undo-Schritt).

    Args:
        intent: Personen mit Namen aus dem Register.
        state: Aktueller AppState.
        ctx: Handler-Kontext (Repository, History).
    """
    plan = add_members(state.current_plan, intent.persons)
    added = len(plan.members_without_seat) - len(state.current_plan.members_without_seat)
    if not added:
        return dataclasses.replace(state, status_message="Alle ausgewählten Personen sind schon dabei")
    return _commit_plan_change(state, ctx, plan, status=f"{added} {'Person' if added == 1 else 'Personen'} aufgenommen, noch ohne Platz")


@requires_open_plan
def handle_remove_unseated_members(
    intent: RemoveUnseatedMembersIntent, state: AppState, ctx: HandlerContext
) -> AppState:
    """Nimmt Personen ohne Platz aus der Lerngruppe (ein Undo-Schritt).

    Args:
        intent: Zu entfernende Personen.
        state: Aktueller AppState.
        ctx: Handler-Kontext (Repository, History).
    """
    plan = remove_unseated_members(state.current_plan, intent.person_ids)
    return _commit_plan_change(state, ctx, plan, status="Aus der Lerngruppe entfernt")


@requires_open_plan
def handle_seat_members(intent: SeatMembersIntent, state: AppState, ctx: HandlerContext) -> AppState:
    """Setzt Personen ohne Platz an Tische (ein Undo-Schritt).

    Args:
        intent: Personen und markierte Stellen.
        state: Aktueller AppState.
        ctx: Handler-Kontext (Repository, History).
    """
    if not intent.person_ids:
        return dataclasses.replace(state, status_message="Niemand ausgewählt")
    try:
        plan = seat_members(state.current_plan, intent.person_ids, intent.cells)
    except ValueError as error:
        return dataclasses.replace(state, status_message=str(error))
    count = len(intent.person_ids)
    return _commit_plan_change(state, ctx, plan, status=f"{count} {'Person' if count == 1 else 'Personen'} gesetzt")
