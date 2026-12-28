from __future__ import annotations

import dataclasses
import logging

from kartograph.application.app_state import AppState, InteractionMode
from kartograph.application.handler_context import HandlerContext
from kartograph.application.handlers._shared import _apply_plan_invariants, _course_on_open, _refresh_plan_list
from kartograph.core.domain.list_action_history import DeletePlanAction, DuplicatePlanAction, RenamePlanAction
from kartograph.core.domain.models_v4 import SeatingPlan
from kartograph.core.domain.plan_names import plan_names
from kartograph.core.domain.plan_selection import RectSelection
from kartograph.core.domain.register import RegisterError
from kartograph.core.domain.settings import resolve_plans_dir
from kartograph.core.intents.plan_intents import (
    ArchivePlanIntent,
    CreatePlanIntent,
    DeletePlanIntent,
    DuplicatePlanIntent,
    OpenPlanIntent,
    RenamePlanIntent,
    RestorePlanIntent,
)

_log = logging.getLogger("kartograph.handlers.plan")


def _same_names(known: SeatingPlan | None, loaded: SeatingPlan) -> bool:
    """Ob der Verlauf dieselben Namen führt wie der gerade geladene Plan.

    Args:
        known: Jüngster Zustand im Verlauf.
        loaded: Frisch geladener Plan.
    """
    return known is not None and plan_names(known) == plan_names(loaded)


def handle_open_plan(intent: OpenPlanIntent, state: AppState, ctx: HandlerContext) -> AppState:
    """Lädt den Plan aus *intent* und macht ihn zum aktuellen Plan.

    Wird derselbe Plan erneut geöffnet, dessen Verlauf noch im Speicher steht
    (z. B. weil der Kurs nur kurz verlassen und wieder betreten wurde), bleibt
    dessen Undo/Redo-Verlauf erhalten statt verworfen zu werden. Bei einem
    Wechsel auf einen anderen Plan wird der Verlauf wie bisher zurückgesetzt.
    Ebenso, wenn inzwischen anderswo ein Name geändert wurde: Ein Undo brächte
    sonst den alten Namen ins Register zurück.

    Der geladene Plan durchläuft alle Plan-Invarianten (``_apply_plan_invariants``:
    keine Personendaten an leeren Tischen, Tischgruppen passend zur
    Sitznachbarschaft; die Palette bleibt beim Öffnen unverändert, weil leere
    Ja/Nein-Spalten bestehen bleiben dürfen), damit auch ältere
    Dateien sofort konsistent angezeigt werden. Das
    Repository bleibt bewusst ein treuer Speichern/Laden-Spiegel. Die
    korrigierte Fassung landet mit der nächsten Änderung in der Datei.

    Args:
        intent: Pfad der zu öffnenden Plandatei.
        state: Aktueller AppState.
        ctx: Handler-Kontext (Repository, History, Plan-Verzeichnis).
    """
    try:
        plan = ctx.plan_repository.open_plan(intent.plan_path)
    except Exception:
        _log.exception("handle_open_plan: load failed for %s", intent.plan_path)
        return dataclasses.replace(state, status_message=f"Fehler beim Öffnen: {intent.plan_path.name}")
    _apply_plan_invariants(plan)

    if ctx.history.plan_path == intent.plan_path and _same_names(ctx.history.current, plan):
        can_undo = ctx.history.can_undo
        can_redo = ctx.history.can_redo
    else:
        ctx.history.reset(plan, intent.plan_path)
        can_undo = False
        can_redo = False

    plan_list = _refresh_plan_list(state, ctx)
    return dataclasses.replace(
        state,
        current_plan=plan,
        current_plan_path=intent.plan_path,
        active_course=_course_on_open(plan, intent.course),
        plan_list=plan_list,
        selection=RectSelection(0, 0),
        interaction_mode=InteractionMode.GRID,
        can_undo=can_undo,
        can_redo=can_redo,
        status_message="",
    )


def handle_create_plan(intent: CreatePlanIntent, state: AppState, ctx: HandlerContext) -> AppState:
    """Legt einen neuen Plan namens *intent.name* an und macht ihn zum aktuellen Plan.

    Args:
        intent: Anzeigename des neuen Plans und ob eine vorhandene Datei ersetzt werden darf.
        state: Aktueller AppState.
        ctx: Handler-Kontext (Repository, History, Plan-Verzeichnis).
    """
    try:
        plans_dir = resolve_plans_dir(state.settings.plans_dir, ctx.default_plans_dir)
        plan_path, plan = ctx.plan_repository.create_new_plan(plans_dir, intent.name, overwrite=intent.overwrite, kind=intent.kind)
    except RegisterError as error:
        return dataclasses.replace(state, status_message=str(error))
    except Exception:
        _log.exception("handle_create_plan: failed for name=%r", intent.name)
        return dataclasses.replace(state, status_message="Fehler beim Erstellen des Plans")

    ctx.history.reset(plan, plan_path)
    plan_list = _refresh_plan_list(state, ctx)
    return dataclasses.replace(
        state,
        current_plan=plan,
        current_plan_path=plan_path,
        active_course=_course_on_open(plan),
        plan_list=plan_list,
        selection=RectSelection(0, 0),
        interaction_mode=InteractionMode.GRID,
        can_undo=False,
        can_redo=False,
        status_message=f"Lerngruppe {plan.meta.name} angelegt. Mit „Neuer Kurs“ kommen Noten und Tagesdoku dazu.",
    )


def handle_rename_plan(intent: RenamePlanIntent, state: AppState, ctx: HandlerContext) -> AppState:
    """Benennt den Plan aus *intent* um; aktualisiert ``current_plan_path``, falls er gerade offen ist.

    Merkt sich die Umbenennung in ``ctx.list_history``, damit sie per Undo
    rückgängig gemacht werden kann. Gehört der umbenannte Plan zur aktuell
    im Speicher gehaltenen ``PlanHistory`` (z. B. weil der Kurs zuvor nur
    verlassen wurde), wandert deren getrackter Pfad mit — der Raster-Undo-
    Verlauf bleibt dabei erhalten (anders als beim Löschen).

    Args:
        intent: Pfad des umzubenennenden Plans, neuer Anzeigename und ob eine
            vorhandene Zieldatei überschrieben werden soll.
        state: Aktueller AppState.
        ctx: Handler-Kontext (Repository, History).
    """
    try:
        before_name = ctx.plan_repository.load_plan(intent.plan_path).meta.name
    except Exception:
        before_name = None

    try:
        new_path, plan = ctx.plan_repository.rename_plan(
            intent.plan_path, intent.new_name, overwrite=intent.overwrite
        )
    except RegisterError as error:
        return dataclasses.replace(state, status_message=str(error))
    except Exception:
        _log.exception("handle_rename_plan: failed")
        return dataclasses.replace(state, status_message="Fehler beim Umbenennen")

    if before_name is not None and new_path != intent.plan_path:
        ctx.list_history.record(
            RenamePlanAction(
                before_path=intent.plan_path,
                after_path=new_path,
                before_name=before_name,
                after_name=plan.meta.name,
            )
        )
    if ctx.history.plan_path == intent.plan_path:
        ctx.history.follow_rename(new_path)

    plan_list = _refresh_plan_list(state, ctx)
    new_current_path = new_path if state.current_plan_path == intent.plan_path else state.current_plan_path
    return dataclasses.replace(state, plan_list=plan_list, current_plan_path=new_current_path)


def handle_delete_plan(intent: DeletePlanIntent, state: AppState, ctx: HandlerContext) -> AppState:
    """Löscht den Plan aus *intent*; schließt ihn im Editor, falls er gerade offen ist.

    Merkt sich den gelöschten Plan in ``ctx.list_history``, damit ein
    nachfolgendes Undo (siehe ``handle_undo``) die Datei wiederherstellen kann.
    Gehört der gelöschte Plan zur aktuell im Speicher gehaltenen ``PlanHistory``
    (z. B. weil der Kurs zuvor nur verlassen, nicht neu geöffnet wurde), wird
    diese History verworfen — sonst würde ein später unter demselben Pfad neu
    angelegter Plan versehentlich ihren Verlauf erben.

    Args:
        intent: Pfad des zu löschenden Plans und ob seine Sicherungen mitgehen.
        state: Aktueller AppState.
        ctx: Handler-Kontext (Repository, History).
    """
    try:
        loaded_plan = ctx.plan_repository.load_plan(intent.plan_path)
        group = ctx.plan_repository.learning_group(intent.plan_path)
    except Exception:
        loaded_plan = group = None

    try:
        backups = ctx.retention.backups_of(intent.plan_path) if intent.with_backups else []
        ctx.plan_repository.delete_plan(intent.plan_path)
    except Exception:
        _log.exception("handle_delete_plan: failed for %s", intent.plan_path)
        return dataclasses.replace(state, status_message="Fehler beim Löschen")
    if backups:
        try:
            ctx.retention.delete_backups(backups)
        except Exception as error:
            _log.exception("handle_delete_plan: backups of %s", intent.plan_path)
            state = dataclasses.replace(state, status_message=f"Nicht alle Sicherungen gelöscht: {error}")

    if loaded_plan is not None:
        ctx.list_history.record(DeletePlanAction(path=intent.plan_path, plan=loaded_plan, group=group))
    if ctx.history.plan_path == intent.plan_path:
        ctx.history.discard()

    plan_list = _refresh_plan_list(state, ctx)
    was_open = state.current_plan_path == intent.plan_path
    if was_open:
        return dataclasses.replace(
            state,
            current_plan=None,
            current_plan_path=None,
            active_course=None,
            plan_list=plan_list,
            interaction_mode=InteractionMode.LIST,
            can_undo=False,
            can_redo=False,
        )
    return dataclasses.replace(state, plan_list=plan_list)


def handle_archive_plan(intent: ArchivePlanIntent, state: AppState, ctx: HandlerContext) -> AppState:
    """Verschiebt den Plan aus *intent* ins Archiv; schließt ihn im Editor, falls er gerade offen ist.

    Args:
        intent: Pfad des zu archivierenden Plans.
        state: Aktueller AppState.
        ctx: Handler-Kontext (Repository).
    """
    try:
        ctx.plan_repository.archive_plan(intent.plan_path)
    except Exception:
        _log.exception("handle_archive_plan: failed for %s", intent.plan_path)
        return dataclasses.replace(state, status_message="Fehler beim Archivieren")

    plan_list = _refresh_plan_list(state, ctx)
    was_open = state.current_plan_path == intent.plan_path
    if was_open:
        return dataclasses.replace(
            state,
            current_plan=None,
            current_plan_path=None,
            active_course=None,
            plan_list=plan_list,
            interaction_mode=InteractionMode.LIST,
            can_undo=False,
            can_redo=False,
            status_message="Plan archiviert",
        )
    return dataclasses.replace(state, plan_list=plan_list, status_message="Plan archiviert")


def handle_restore_plan(intent: RestorePlanIntent, state: AppState, ctx: HandlerContext) -> AppState:
    """Verschiebt den archivierten Plan aus *intent* zurück in den Plan-Ordner.

    Fasst den Editor-Zustand bewusst nicht an: ein archivierter Plan kann
    strukturell nicht gerade im Editor offen sein, da ``handle_archive_plan``
    ihn beim Archivieren bereits schließt — dieser Handler ist deshalb kein
    symmetrisches Gegenstück zu ``handle_archive_plan``.

    Args:
        intent: Pfad des wiederherzustellenden Plans (im Archiv-Unterordner).
        state: Aktueller AppState.
        ctx: Handler-Kontext (Repository).
    """
    try:
        ctx.plan_repository.restore_plan(intent.plan_path)
    except Exception:
        _log.exception("handle_restore_plan: failed for %s", intent.plan_path)
        return dataclasses.replace(state, status_message="Fehler beim Wiederherstellen")

    plan_list = _refresh_plan_list(state, ctx)
    return dataclasses.replace(state, plan_list=plan_list, status_message="Plan wiederhergestellt")


def handle_duplicate_plan(intent: DuplicatePlanIntent, state: AppState, ctx: HandlerContext) -> AppState:
    """Dupliziert den Plan aus *intent* unter dem neuen Namen; öffnet das Duplikat nicht automatisch.

    Merkt sich das Duplikat in ``ctx.list_history``, damit es per Undo wieder
    entfernt (und per Redo mit demselben Snapshot erneut angelegt) werden kann.

    Args:
        intent: Quellpfad, neuer Anzeigename und ob eine vorhandene Zieldatei überschrieben werden soll.
        state: Aktueller AppState.
        ctx: Handler-Kontext (Repository, History).
    """
    try:
        new_path, plan = ctx.plan_repository.duplicate_plan(
            intent.plan_path, intent.new_name, overwrite=intent.overwrite
        )
        group = ctx.plan_repository.learning_group(new_path)
    except RegisterError as error:
        return dataclasses.replace(state, status_message=str(error))
    except Exception:
        _log.exception("handle_duplicate_plan: failed for %s", intent.plan_path)
        return dataclasses.replace(state, status_message="Fehler beim Duplizieren")

    ctx.list_history.record(DuplicatePlanAction(path=new_path, plan=plan, group=group))
    plan_list = _refresh_plan_list(state, ctx)
    return dataclasses.replace(state, plan_list=plan_list, status_message=f"Plan dupliziert: {intent.new_name}")
