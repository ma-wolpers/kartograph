from __future__ import annotations

import dataclasses
import logging
from pathlib import Path

from kartograph.application.app_state import AppState
from kartograph.application.handler_context import HandlerContext
from kartograph.application.handlers._shared import (
    _commit_plan_change,
    _refresh_plan_list,
    _save_plan,
    _with_course,
    _with_plan,
    requires_open_plan,
)
from kartograph.core.domain.list_action_history import DeletePlanAction, DuplicatePlanAction
from kartograph.core.domain.models_v4 import SeatingPlan
from kartograph.core.domain.register import RegisterError
from kartograph.core.usecases.course_usecases import course_to_show
from kartograph.core.intents.edit_intents import (
    CopySelectionIntent,
    CutSelectionIntent,
    PasteSelectionIntent,
    RedoIntent,
    UndoIntent,
)

_log = logging.getLogger("kartograph.handlers.edit")


def _plan_exists(ctx: HandlerContext, path: Path) -> bool:
    """Prüft, ob unter *path* bereits eine Plandatei liegt (Kollisionscheck vor Undo/Redo).

    Geht bewusst über ``ctx.plan_repository.load_plan()`` statt eines
    direkten Dateisystemzugriffs (``Path.exists()``): so funktioniert die
    Prüfung unverändert gegen jede Repository-Implementierung, inklusive
    des In-Memory-Fake-Repositorys in Tests, das keinen echten Pfad auf
    Platte hat. Ein Fehlschlag beim Laden wird als "existiert nicht"
    gewertet, unabhängig von der genauen Fehlerursache (fehlende Datei,
    korrupter Inhalt, o. Ä.) — für den Kollisionscheck zählt nur, ob am
    Zielpfad aktuell etwas Ladbares liegt, das durch ein Undo/Redo
    überschrieben werden könnte.

    Args:
        ctx: Handler-Kontext (liefert das Repository).
        path: Zu prüfender Plandatei-Pfad.

    Returns:
        True, wenn unter *path* ein Plan geladen werden kann, sonst False.
    """
    try:
        ctx.plan_repository.load_plan(path)
    except Exception:
        return False
    return True


def _list_history_flags(ctx: HandlerContext) -> tuple[bool, bool]:
    """Leitet (can_undo, can_redo) für ``ctx.list_history`` aus deren aktuellem Zustand ab.

    Reine Ableitung ohne Nebenwirkung (Peek auf beide Stacks), analog zu
    ``PlanHistory.can_undo``/``can_redo`` für die Raster-History
    (``ctx.history``) — nur für die separate Listen-Aktionen-History
    (Rename/Delete/Duplicate). Wird nach jedem erfolgreichen
    ``confirm_undo()``/``confirm_redo()`` aufgerufen, damit ``AppState``
    den tatsächlichen Stack-Zustand widerspiegelt, auch wenn aktuell keine
    GUI-Stelle diese Felder liest.

    Args:
        ctx: Handler-Kontext (liefert ``ctx.list_history``).

    Returns:
        Tupel ``(can_undo, can_redo)`` — True, wenn der jeweilige Stack
        (Undo bzw. Redo) mindestens einen Eintrag enthält.
    """
    return ctx.list_history.peek_undo() is not None, ctx.list_history.peek_redo() is not None


def _apply_list_undo(state: AppState, ctx: HandlerContext) -> AppState:
    """Macht die zuletzt aufgezeichnete Listenaktion (Rename/Delete/Duplicate) rückgängig.

    Peek-dann-confirm: die Umkehrung wird zuerst versucht; nur bei Erfolg
    wandert der Eintrag über ``confirm_undo()`` auf den Redo-Stack. Schlägt
    die Umkehrung fehl (z. B. Pfadkollision), bleibt der Stack unverändert,
    damit der Nutzer den Konflikt auflösen und erneut Undo versuchen kann.

    Args:
        state: Aktueller AppState.
        ctx: Handler-Kontext (Repository, History, Listen-History).
    """
    action = ctx.list_history.peek_undo()
    if action is None:
        return dataclasses.replace(state, status_message="Nichts rückgängig zu machen")

    if isinstance(action, DeletePlanAction):
        if _plan_exists(ctx, action.path):
            return dataclasses.replace(
                state, status_message=f"Datei existiert bereits, kann nicht wiederhergestellt werden: {action.path.name}"
            )
        try:
            ctx.plan_repository.recreate_plan(action.plan, action.path, action.group)
        except RegisterError as error:
            return dataclasses.replace(state, status_message=str(error))
        except Exception:
            _log.exception("handle_undo: restore of deleted plan failed for %s", action.path)
            return dataclasses.replace(state, status_message="Fehler beim Wiederherstellen")
        status = "Löschen rückgängig gemacht"

    elif isinstance(action, DuplicatePlanAction):
        try:
            ctx.plan_repository.delete_plan(action.path)
        except Exception:
            _log.exception("handle_undo: removing duplicate failed for %s", action.path)
            return dataclasses.replace(state, status_message="Fehler beim Rückgängigmachen des Duplikats")
        if ctx.history.plan_path == action.path:
            ctx.history.discard()
        status = "Duplizieren rückgängig gemacht"

    else:  # RenamePlanAction
        if action.before_path != action.after_path and _plan_exists(ctx, action.before_path):
            return dataclasses.replace(
                state,
                status_message=f"Datei existiert bereits, kann nicht wiederhergestellt werden: {action.before_path.name}",
            )
        try:
            ctx.plan_repository.rename_plan(action.after_path, action.before_name)
        except Exception:
            _log.exception("handle_undo: reverting rename failed for %s", action.after_path)
            return dataclasses.replace(state, status_message="Fehler beim Rückgängigmachen der Umbenennung")
        if ctx.history.plan_path == action.after_path:
            ctx.history.follow_rename(action.before_path)
        status = "Umbenennen rückgängig gemacht"

    ctx.list_history.confirm_undo()
    can_undo, can_redo = _list_history_flags(ctx)
    plan_list = _refresh_plan_list(state, ctx)
    return dataclasses.replace(
        state, plan_list=plan_list, can_undo=can_undo, can_redo=can_redo, status_message=status
    )


def _apply_list_redo(state: AppState, ctx: HandlerContext) -> AppState:
    """Wiederholt die zuletzt rückgängig gemachte Listenaktion (Rename/Delete/Duplicate).

    Spiegelbild von ``_apply_list_undo``: gleiches Peek-dann-confirm-Muster.
    Ein Redo eines Duplicate stellt exakt den beim ursprünglichen Duplizieren
    entstandenen Snapshot wieder her (kein erneuter Aufruf der generischen
    Duplicate-Operation, die z. B. eine neue ``plan_id`` erzeugen würde).

    Args:
        state: Aktueller AppState.
        ctx: Handler-Kontext (Repository, History, Listen-History).
    """
    action = ctx.list_history.peek_redo()
    if action is None:
        return dataclasses.replace(state, status_message="Nichts wiederherzustellen")

    if isinstance(action, DeletePlanAction):
        try:
            ctx.plan_repository.delete_plan(action.path)
        except Exception:
            _log.exception("handle_redo: re-deleting plan failed for %s", action.path)
            return dataclasses.replace(state, status_message="Fehler beim Wiederholen des Löschens")
        if ctx.history.plan_path == action.path:
            ctx.history.discard()
        status = "Löschen wiederholt"

    elif isinstance(action, DuplicatePlanAction):
        if _plan_exists(ctx, action.path):
            return dataclasses.replace(
                state, status_message=f"Datei existiert bereits, kann nicht wiederhergestellt werden: {action.path.name}"
            )
        try:
            ctx.plan_repository.recreate_plan(action.plan, action.path, action.group)
        except RegisterError as error:
            return dataclasses.replace(state, status_message=str(error))
        except Exception:
            _log.exception("handle_redo: recreating duplicate failed for %s", action.path)
            return dataclasses.replace(state, status_message="Fehler beim Wiederholen des Duplizierens")
        status = "Duplizieren wiederholt"

    else:  # RenamePlanAction
        if action.before_path != action.after_path and _plan_exists(ctx, action.after_path):
            return dataclasses.replace(
                state,
                status_message=f"Datei existiert bereits, kann nicht wiederhergestellt werden: {action.after_path.name}",
            )
        try:
            ctx.plan_repository.rename_plan(action.before_path, action.after_name)
        except Exception:
            _log.exception("handle_redo: reapplying rename failed for %s", action.before_path)
            return dataclasses.replace(state, status_message="Fehler beim Wiederholen der Umbenennung")
        if ctx.history.plan_path == action.before_path:
            ctx.history.follow_rename(action.after_path)
        status = "Umbenennen wiederholt"

    ctx.list_history.confirm_redo()
    can_undo, can_redo = _list_history_flags(ctx)
    plan_list = _refresh_plan_list(state, ctx)
    return dataclasses.replace(
        state, plan_list=plan_list, can_undo=can_undo, can_redo=can_redo, status_message=status
    )


def _apply_restored_plan(
    state: AppState,
    ctx: HandlerContext,
    restored: SeatingPlan | None,
    *,
    status: str,
    nothing_status: str,
) -> AppState:
    """Übernimmt den Plan aus einem Undo oder Redo, speichert ihn und meldet das Ergebnis.

    Betraf der Schritt einen anderen Kurs, wechselt die Ansicht dorthin und die
    Meldung nennt ihn; sonst änderte sich scheinbar nichts.

    Args:
        state: Bisheriger AppState mit geöffnetem Plan.
        ctx: Handler-Kontext (Repository, History).
        restored: Wiederhergestellter Plan; ``None``, wenn es nichts zu tun gab.
        status: Statusmeldung nach erfolgter Wiederherstellung.
        nothing_status: Statusmeldung, wenn es nichts zu tun gab.

    Returns:
        Neuer AppState.
    """
    if restored is None:
        return dataclasses.replace(state, status_message=nothing_status)
    try:
        _save_plan(restored, state.current_plan_path, ctx)
    except Exception:
        _log.exception("Speichern nach Undo/Redo fehlgeschlagen")
    course = course_to_show(state.current_plan, restored, state.active_course)
    if course is not None and course != state.active_course and course.is_assigned:
        status = f"{status} im Kurs {course.label()}"
    return _with_course(_with_plan(state, restored, ctx, status=status), course)


def handle_undo(intent: UndoIntent, state: AppState, ctx: HandlerContext) -> AppState:
    """Macht *intent.steps* Planänderungen rückgängig und persistiert den wiederhergestellten Plan.

    Ist kein Plan geöffnet (Listenansicht), operiert Undo stattdessen auf
    ``ctx.list_history`` (Rename/Delete/Duplicate von Plandateien) statt auf
    dem Raster-Verlauf des geöffneten Plans — siehe ``_apply_list_undo``.

    Args:
        intent: Anzahl der rückgängig zu machenden Schritte.
        state: Aktueller AppState.
        ctx: Handler-Kontext (Repository, History).
    """
    if state.current_plan is None or state.current_plan_path is None:
        return _apply_list_undo(state, ctx)
    return _apply_restored_plan(
        state, ctx, ctx.history.undo(intent.steps), status="Rückgängig", nothing_status="Nichts rückgängig zu machen"
    )


def handle_redo(intent: RedoIntent, state: AppState, ctx: HandlerContext) -> AppState:
    """Stellt *intent.steps* zuvor rückgängig gemachte Planänderungen wieder her und persistiert sie.

    Ist kein Plan geöffnet (Listenansicht), operiert Redo stattdessen auf
    ``ctx.list_history`` — siehe ``_apply_list_redo``.

    Args:
        intent: Anzahl der wiederherzustellenden Schritte.
        state: Aktueller AppState.
        ctx: Handler-Kontext (Repository, History).
    """
    if state.current_plan is None or state.current_plan_path is None:
        return _apply_list_redo(state, ctx)
    return _apply_restored_plan(
        state, ctx, ctx.history.redo(intent.steps), status="Wiederhergestellt", nothing_status="Nichts wiederherzustellen"
    )


def handle_copy_selection(intent: CopySelectionIntent, state: AppState, ctx: HandlerContext) -> AppState:
    """Kopiert die Schüler in ``intent.cells`` in ``ctx.clipboard``.

    Reine Zwischenablage-Operation: verändert weder den Plan noch die
    History, es wird auch nichts gespeichert — nur ``ctx.clipboard`` wird
    befüllt (s. ``kartograph/core/domain/student_clipboard.py``).

    Args:
        intent: Rasterzellen der aktuellen Selektion.
        state: Aktueller AppState.
        ctx: Handler-Kontext (liefert ``ctx.clipboard``).
    """
    if state.current_plan is None:
        return state
    count = ctx.clipboard.copy_from_plan(state.current_plan, list(intent.cells))
    if count == 0:
        return dataclasses.replace(state, status_message="Nichts zum Kopieren ausgewählt")
    return dataclasses.replace(state, status_message=f"{count} Schüler kopiert")


def handle_cut_selection(intent: CutSelectionIntent, state: AppState, ctx: HandlerContext) -> AppState:
    """Markiert die Schüler in ``intent.cells`` zum Verschieben in ``ctx.clipboard``.

    Löscht noch nichts aus dem Plan — die tatsächliche Verschiebung erfolgt
    erst bei ``PasteSelectionIntent``. Wie ``handle_copy_selection`` rein eine
    Zwischenablage-Operation ohne History-/Speicher-Effekt.

    Args:
        intent: Rasterzellen der aktuellen Selektion.
        state: Aktueller AppState.
        ctx: Handler-Kontext (liefert ``ctx.clipboard``).
    """
    if state.current_plan is None:
        return state
    count = ctx.clipboard.mark_for_cut(state.current_plan, list(intent.cells))
    if count == 0:
        return dataclasses.replace(state, status_message="Nichts zum Ausschneiden ausgewählt")
    return dataclasses.replace(state, status_message=f"{count} Schüler zum Verschieben markiert")


@requires_open_plan
def handle_paste_selection(intent: PasteSelectionIntent, state: AppState, ctx: HandlerContext) -> AppState:
    """Fügt den Inhalt von ``ctx.clipboard`` ab der Zielzelle in den Plan ein.

    Bei zuvor ausgeschnittenen Schülern entspricht dies einer echten
    Verschiebung (``StudentId`` und Dokumentationshistorie bleiben erhalten);
    bei kopierten Schülern erhält jede eingefügte Kopie eine neue
    ``StudentId`` ohne Dokumentationshistorie. Zeichnet einen History-Eintrag
    auf und speichert nur, wenn tatsächlich etwas eingefügt wurde.

    Args:
        intent: Ziel-Rasterkoordinaten der linken oberen Einfüge-Ankerzelle.
        state: Aktueller AppState.
        ctx: Handler-Kontext (Repository, History, Clipboard).
    """
    if not ctx.clipboard.has_content():
        return dataclasses.replace(state, status_message="Zwischenablage ist leer")

    next_plan, pasted, teacher_conflict = ctx.clipboard.paste_into_plan(
        state.current_plan, intent.target_x, intent.target_y
    )
    if pasted == 0:
        message = "Lehrertisch blockiert das Einfügen" if teacher_conflict else "Nichts eingefügt"
        return dataclasses.replace(state, status_message=message)

    message = f"{pasted} Schüler eingefügt"
    if teacher_conflict:
        message += " (Lehrertisch übersprungen)"
    return _commit_plan_change(state, ctx, next_plan, status=message)
