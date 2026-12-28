"""Interne Hilfsfunktionen für die Handler-Schicht."""

from __future__ import annotations

import dataclasses
from collections.abc import Callable, Hashable
from functools import wraps
from pathlib import Path
from typing import TypeVar

from kartograph.application.app_state import AppState, PlanListEntry
from kartograph.application.handler_context import HandlerContext
from kartograph.application.plan_listing import build_plan_list
from kartograph.core.domain.models_v4 import SeatingPlan
from kartograph.core.domain.plan_course import NO_COURSE_MESSAGE, OLD_PLAN_MESSAGE, UNASSIGNED_COURSE, PlanCourse
from kartograph.core.domain.settings import resolve_plans_dir
from kartograph.core.usecases.v4.color_usecases import drop_abandoned_palette_entries
from kartograph.core.usecases.v4.student_usecases import drop_unnamed_desk_data
from kartograph.core.usecases.v4.tablegroup_usecases import apply_normalized_tablegroups

IntentT = TypeVar("IntentT")


def requires_open_plan(
    handler: Callable[[IntentT, AppState, HandlerContext], AppState],
) -> Callable[[IntentT, AppState, HandlerContext], AppState]:
    """Lässt einen Handler nur mit geöffnetem Plan laufen; sonst bleibt der Zustand unverändert.

    Args:
        handler: Handler, der einen geöffneten Plan voraussetzt.

    Returns:
        Der abgesicherte Handler.
    """

    @wraps(handler)
    def guarded(intent: IntentT, state: AppState, ctx: HandlerContext) -> AppState:
        """Prüft den geöffneten Plan und ruft erst dann den eigentlichen Handler auf."""
        if state.current_plan is None or state.current_plan_path is None:
            return state
        return handler(intent, state, ctx)

    return guarded


def requires_course(
    handler: Callable[[IntentT, AppState, HandlerContext], AppState],
) -> Callable[[IntentT, AppState, HandlerContext], AppState]:
    """Lässt einen Handler nur mit geöffnetem Plan **und** gewähltem Kurs laufen.

    Einzige Sperre für Noten und Tagesdoku: Ohne Kurs bleibt der Zustand
    unverändert und die Statuszeile nennt den Grund.

    Args:
        handler: Handler, der ``state.active_course`` beschreibt.

    Returns:
        Der abgesicherte Handler.
    """

    @requires_open_plan
    @wraps(handler)
    def guarded(intent: IntentT, state: AppState, ctx: HandlerContext) -> AppState:
        """Prüft den gewählten Kurs und ruft erst dann den eigentlichen Handler auf."""
        if state.active_course is None:
            return dataclasses.replace(state, status_message=NO_COURSE_MESSAGE)
        return handler(intent, state, ctx)

    return guarded


def _course_on_open(plan: SeatingPlan, wanted: PlanCourse | None = None) -> PlanCourse | None:
    """Kurs, der nach dem Öffnen eines Plans gewählt ist.

    Args:
        plan: Gerade geöffneter Plan.
        wanted: Beim Öffnen gewünschter Kurs.

    Returns:
        *wanted*, wenn der Plan ihn führt; sonst das eine Notenbuch eines Plans
        im Format v4 oder ``None`` (nur Sitzplan).
    """
    if wanted is not None and plan.has_course(wanted):
        return wanted
    return UNASSIGNED_COURSE if plan.has_course(UNASSIGNED_COURSE) else None


def _with_course(state: AppState, course: PlanCourse | None) -> AppState:
    """Wechselt den gewählten Kurs; Datums- und Spaltenauswahl gehören zum alten und entfallen.

    Args:
        state: Bisheriger AppState.
        course: Neuer Kurs, den der Plan führt, oder ``None``.
    """
    if course == state.active_course:
        return state
    return dataclasses.replace(state, active_course=course, doc_selected_date=None, doc_selected_column_id=None)


def _record_and_save(
    plan: SeatingPlan,
    path: Path,
    ctx: HandlerContext,
    *,
    previous: SeatingPlan | None,
    merge_key: Hashable | None = None,
) -> None:
    """Schreibt *plan* als eigenen Undo-Schritt in die History und persistiert ihn unter *path*.

    Vorher werden die Tischgruppen von *plan* in-place aus der aktuellen
    Sitznachbarschaft neu berechnet (``apply_normalized_tablegroups``). Weil
    jeder planverändernde Handler hier durchläuft, gilt die Invariante
    "Tischgruppen passen zur Sitznachbarschaft" für jeden übernommenen
    Zustand: Editor-Raster, Sitzplan-Vorschau und Exporte sehen dieselbe
    Geometrie, History und Datei ebenso. In-place ist sicher, weil die
    Handler hier das frisch erzeugte Ergebnis eines Use-Cases übergeben.
    Ein Use-Case, der im No-op-Fall den Eingabeplan zurückgibt, ist ebenfalls
    unkritisch: Der ist bereits normalisiert, die Neuberechnung idempotent.
    Ebenso verschwinden Farb-/Ja-Nein-Spalten, deren letzte Markierung mit
    diesem Schritt wegfiel (``drop_abandoned_palette_entries`` gegen
    *previous*, gleiche In-place-Begründung).

    Die History-Aufzeichnung ist immer synchron (unverändert) — sie ist die
    Grundlage für Undo/Redo und muss bei jedem Edit sofort aktuell sein.
    Das eigentliche Schreiben auf die Festplatte kann dagegen über
    ``ctx.plan_save_scheduler`` an einen debounced GUI-Hook delegiert werden
    (s. ``HandlerContext.plan_save_scheduler``, ``_mixin_plan_save.py``) —
    ohne GUI (z. B. in Tests) bleibt das Verhalten unverändert synchron.

    Args:
        plan: Neuer Planzustand.
        path: Zieldatei für die Persistenz.
        ctx: Handler-Kontext mit Zugriff auf History und Repository.
        previous: Bisher angezeigter Stand (für Übergangsregeln, s. ``_apply_plan_invariants``).
        merge_key: An ``PlanHistory.record`` durchgereicht; nur für laufende Texteingaben.
    """
    _apply_plan_invariants(plan, previous)
    ctx.history.record(plan, merge_key=merge_key)
    _save_plan(plan, path, ctx)


def _apply_plan_invariants(plan: SeatingPlan, previous: SeatingPlan | None = None) -> None:
    """Setzt alle Plan-Invarianten in-place durch -- einzige Liste, genutzt beim Öffnen und Aufzeichnen.

    1. Personendaten nur an benannten Tischen (``drop_unnamed_desk_data``) --
       zuerst, damit Schritt 3 auch Farben leerer Tische als entfernt sieht.
    2. Tischgruppen passen zur Sitznachbarschaft (``apply_normalized_tablegroups``).
    3. Übergangsregel der Palette: Spalten, deren letzte Markierung gegenüber
       *previous* wegfiel, verschwinden (``drop_abandoned_palette_entries``;
       beim Öffnen ohne *previous* bleibt die Palette unverändert).

    Args:
        plan: Planzustand, der direkt angepasst wird (idempotent).
        previous: Bisher angezeigter Stand (``state.current_plan``), ``None`` beim Öffnen.
    """
    drop_unnamed_desk_data(plan)
    apply_normalized_tablegroups(plan)
    drop_abandoned_palette_entries(previous, plan)


def _save_plan(plan: SeatingPlan, path: Path, ctx: HandlerContext) -> None:
    """Persistiert *plan* über den einen Speicherweg: verzögert, falls eingerichtet, sonst sofort.

    Jeder Plan, der den angezeigten Stand ersetzt, muss hier durchlaufen. Ein neuer
    verzögerter Schreibvorgang ersetzt den ausstehenden; wer direkt schreibt, ließe
    den ausstehenden stehen, und der schriebe danach den älteren Stand zurück.

    Args:
        plan: Zu speichernder Plan.
        path: Zieldatei für die Persistenz.
        ctx: Handler-Kontext mit Scheduler und Repository.
    """
    if ctx.plan_save_scheduler is not None:
        ctx.plan_save_scheduler(plan, path)
    else:
        ctx.plan_repository.save_plan(plan, path)


def _with_plan(
    state: AppState,
    plan: SeatingPlan,
    ctx: HandlerContext,
    *,
    status: str = "",
) -> AppState:
    """Gibt einen neuen AppState mit dem aktualisierten Plan zurück.

    Führt der neue Plan den gewählten Kurs nicht mehr (z. B. nach Undo), ist
    danach keiner gewählt.

    Args:
        state: Bisheriger AppState.
        plan: Neuer Planzustand, der in den State übernommen wird.
        ctx: Handler-Kontext, aus dem ``can_undo``/``can_redo`` abgeleitet werden.
        status: Statusmeldung für die GUI.
    """
    course = state.active_course
    return dataclasses.replace(
        state,
        current_plan=plan,
        active_course=course if course is not None and plan.has_course(course) else None,
        can_undo=ctx.history.can_undo,
        can_redo=ctx.history.can_redo,
        status_message=status,
    )


def _commit_plan_change(
    state: AppState,
    ctx: HandlerContext,
    plan: SeatingPlan,
    *,
    merge_key: Hashable | None = None,
    status: str = "",
) -> AppState:
    """Nimmt eine Planänderung auf, speichert sie und überträgt sie in den AppState.

    Einzige Sperre für alte Pläne: Ein Plan ohne Lerngruppe (Format v4) bleibt, wie
    er ist, und die Statuszeile nennt den Weg zur Übernahme.

    Args:
        state: Bisheriger AppState mit geöffnetem Plan.
        ctx: Handler-Kontext (History, Repository).
        plan: Neuer Planzustand.
        merge_key: An ``_record_and_save`` durchgereicht.
        status: Statusmeldung für die GUI.

    Returns:
        Neuer AppState mit dem geänderten Plan.
    """
    if not state.current_plan.group_id:
        return dataclasses.replace(state, status_message=OLD_PLAN_MESSAGE)
    _record_and_save(plan, state.current_plan_path, ctx, previous=state.current_plan, merge_key=merge_key)
    return _with_plan(state, plan, ctx, status=status)


def _refresh_plan_list(state: AppState, ctx: HandlerContext) -> list[PlanListEntry]:
    """Liest alle Pläne aus dem konfigurierten Plan-Ordner neu ein; gibt bei Fehlern eine leere Liste zurück.

    Args:
        state: Aktueller AppState (liefert den konfigurierten Plan-Ordner).
        ctx: Handler-Kontext mit Zugriff auf Repository und Fallback-Verzeichnis.
    """
    plans_dir = resolve_plans_dir(state.settings.plans_dir, ctx.default_plans_dir)
    try:
        return build_plan_list(ctx.plan_repository, plans_dir, include_archived=state.settings.show_archived_plans)
    except Exception:
        return []
