"""KartographAppController — zentraler Application-Service-Layer.

Einziger Ort, der:
  - den ``IntentRegistry`` hält und alle Handler registriert,
  - den unveränderlichen ``AppState`` aktuell hält,
  - nach jeder Zustandsänderung den ``on_state_changed``-Callback aufruft.

Die GUI sendet ausschließlich ``dispatch(intent)``; sie liest ausschließlich
aus ``state``. Kein GUI-Code importiert dieses Modul direkt — der Controller
wird beim Start via ``wiring.py`` verdrahtet.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Callable

from kartograph.application.app_state import AppState, content_changed
from kartograph.application.plan_derived_data import PlanDerivedData
from kartograph.application.handler_context import HandlerContext
from kartograph.application.intent_registry import IntentRegistry
from kartograph.core.domain.models_v4 import SeatingPlan
from kartograph.core.domain.plan_history import PlanHistory
from kartograph.core.domain.settings import KartographSettings
from kartograph.core.intents.base import Intent

# --- Handler-Imports --------------------------------------------------------
from kartograph.application.handlers.note_handlers import (
    handle_add_note_column,
    handle_delete_note_column,
    handle_rename_note_column,
    handle_set_note_value,
    handle_set_notes,
)
from kartograph.application.handlers.color_handlers import (
    handle_add_flag_column,
    handle_delete_flag_column,
    handle_set_palette_meaning,
    handle_toggle_color,
)
from kartograph.application.handlers.tablegroup_handlers import handle_apply_tablegroup_settings
from kartograph.application.handlers.catalog_handlers import (
    handle_add_catalog_symbol,
    handle_add_competence,
    handle_update_catalog_symbol,
    handle_update_competence,
)
from kartograph.application.handlers.course_handlers import (
    handle_add_course,
    handle_add_members,
    handle_remove_course,
    handle_remove_unseated_members,
    handle_seat_members,
    handle_select_course,
)
from kartograph.application.handlers.retention_handlers import handle_apply_seating_template, handle_run_retention
from kartograph.application.handlers.takeover_handlers import handle_take_over_plan
from kartograph.application.handlers.custom_symbol_handlers import (
    handle_add_custom_symbol,
    handle_delete_custom_symbol,
    handle_set_symbol_override,
    handle_update_custom_symbol,
)
from kartograph.application.handlers.edit_handlers import (
    handle_copy_selection,
    handle_cut_selection,
    handle_paste_selection,
    handle_redo,
    handle_undo,
)
from kartograph.application.handlers.submission_handlers import (
    handle_apply_missing_submissions,
    handle_set_submission_status,
)
from kartograph.application.handlers.grade_handlers import (
    handle_add_grade_column,
    handle_delete_grade_column,
    handle_rename_grade_column,
    handle_record_grade,
    handle_resolve_grade_conflicts,
    handle_set_grade_scale,
    handle_update_grade_weighting,
)
from kartograph.application.handlers.navigation_handlers import (
    handle_clear_selection,
    handle_move_selection,
    handle_select_cell,
)
from kartograph.application.handlers.plan_handlers import (
    handle_archive_plan,
    handle_create_plan,
    handle_delete_plan,
    handle_duplicate_plan,
    handle_open_plan,
    handle_rename_plan,
    handle_restore_plan,
)
from kartograph.application.handlers.snapshot_handlers import (
    handle_create_snapshot,
    handle_delete_snapshot,
    handle_rename_snapshot,
    handle_restore_snapshot,
)
from kartograph.application.handlers.session_handlers import (
    handle_add_session,
    handle_clear_doc_entry,
    handle_delete_session,
    handle_rename_session,
    handle_go_to_today,
    handle_navigate_session,
    handle_set_doc_entry,
)
from kartograph.application.handlers.student_handlers import (
    handle_create_student,
    handle_delete_students,
    handle_move_student,
    handle_rename_student,
    handle_set_nickname,
    handle_set_permanently_absent,
    handle_set_teacher_seat,
)
from kartograph.application.handlers.participation_handlers import handle_set_participation_rating
from kartograph.application.handlers.symbol_handlers import (
    handle_record_documentation_symbol,
    handle_toggle_diagnostic_symbol,
)
from kartograph.application.handlers.view_handlers import (
    handle_export_completed,
    handle_open_settings,
    handle_open_tablegroup_settings,
    handle_reset_view,
    handle_set_editor_surface,
    handle_toggle_editor_surface,
    handle_update_settings,
    handle_zoom_in,
    handle_zoom_out,
)

# --- Intent-Imports ---------------------------------------------------------
from kartograph.core.intents.note_intents import (
    AddNoteColumnIntent,
    DeleteNoteColumnIntent,
    RenameNoteColumnIntent,
    SetNotesIntent,
    SetNoteValueIntent,
)
from kartograph.core.intents.color_intents import AddFlagColumnIntent, DeleteFlagColumnIntent, SetPaletteMeaningIntent, ToggleColorIntent
from kartograph.core.intents.tablegroup_intents import ApplyTablegroupSettingsIntent
from kartograph.core.intents.catalog_intents import (
    AddCatalogSymbolIntent,
    AddCompetenceIntent,
    UpdateCatalogSymbolIntent,
    UpdateCompetenceIntent,
)
from kartograph.core.intents.course_intents import (
    AddCourseIntent,
    AddMembersIntent,
    RemoveCourseIntent,
    RemoveUnseatedMembersIntent,
    SeatMembersIntent,
    SelectCourseIntent,
)
from kartograph.core.intents.retention_intents import ApplySeatingTemplateIntent, RunRetentionIntent
from kartograph.core.intents.takeover_intents import TakeOverPlanIntent
from kartograph.core.intents.custom_symbol_intents import (
    AddCustomSymbolIntent,
    DeleteCustomSymbolIntent,
    SetSymbolOverrideIntent,
    UpdateCustomSymbolIntent,
)
from kartograph.core.intents.edit_intents import (
    CopySelectionIntent,
    CutSelectionIntent,
    PasteSelectionIntent,
    RedoIntent,
    UndoIntent,
)
from kartograph.core.intents.submission_intents import ApplyMissingSubmissionsIntent, SetSubmissionStatusIntent
from kartograph.core.intents.grade_intents import (
    AddGradeColumnIntent,
    DeleteGradeColumnIntent,
    RenameGradeColumnIntent,
    RecordGradeIntent,
    ResolveGradeConflictsIntent,
    SetGradeScaleIntent,
    UpdateGradeWeightingIntent,
)
from kartograph.core.intents.navigation_intents import (
    ClearSelectionIntent,
    MoveSelectionIntent,
    SelectCellIntent,
)
from kartograph.core.intents.participation_intents import SetParticipationRatingIntent
from kartograph.core.intents.plan_intents import (
    ArchivePlanIntent,
    CreatePlanIntent,
    DeletePlanIntent,
    DuplicatePlanIntent,
    OpenPlanIntent,
    RenamePlanIntent,
    RestorePlanIntent,
)
from kartograph.core.intents.snapshot_intents import (
    CreateSnapshotIntent,
    DeleteSnapshotIntent,
    RenameSnapshotIntent,
    RestoreSnapshotIntent,
)
from kartograph.core.intents.session_intents import (
    AddSessionIntent,
    ClearDocEntryIntent,
    DeleteSessionIntent,
    RenameSessionIntent,
    GoToTodayIntent,
    NavigateSessionIntent,
    SetDocEntryIntent,
)
from kartograph.core.intents.student_intents import (
    CreateStudentIntent,
    DeleteStudentsIntent,
    MoveStudentIntent,
    RenameStudentIntent,
    SetNicknameIntent,
    SetPermanentlyAbsentIntent,
    SetTeacherSeatIntent,
)
from kartograph.core.intents.symbol_intents import (
    RecordDocumentationSymbolIntent,
    ToggleDiagnosticSymbolIntent,
)
from kartograph.core.intents.view_intents import (
    ExportCompletedIntent,
    OpenSettingsIntent,
    OpenTablegroupSettingsIntent,
    ResetViewIntent,
    SetEditorSurfaceIntent,
    ToggleEditorSurfaceIntent,
    UpdateSettingsIntent,
    ZoomInIntent,
    ZoomOutIntent,
)

_log = logging.getLogger("kartograph.app_controller")


class KartographAppController:
    """Zentraler Application-Service-Controller für Kartograph.

    Args:
        plan_repository:     v4-kompatibles ``SeatingPlanRepository``.
        settings_repository: ``SettingsRepository``-Implementierung.
        default_plans_dir:   Fallback-Verzeichnis für Plandateien, falls in
                             den Einstellungen kein Ordner konfiguriert ist.
        symbol_catalog_repository: ``SymbolCatalogRepository`` (Symbole + Kompetenzen;
                             einmalig beim Start geladen, s. ``AppState.symbol_catalog``
                             und ``competence_catalog``; Katalog-Handler speichern darüber).
        on_state_changed:    Callback der GUI; wird nach jeder Zustandsänderung
                             mit dem neuen ``AppState`` aufgerufen.
        retention:           ``PlanRetention`` (Löschfristen); ``None`` nur in Tests
                             ohne Löschlauf.
    """

    def __init__(
        self,
        plan_repository: Any,
        settings_repository: Any,
        default_plans_dir: Path,
        symbol_catalog_repository: Any,
        on_state_changed: Callable[[AppState], None],
        retention: Any = None,
    ) -> None:
        self._ctx = HandlerContext(
            plan_repository=plan_repository,
            settings_repository=settings_repository,
            history=PlanHistory(),
            default_plans_dir=default_plans_dir,
            symbol_catalog_repository=symbol_catalog_repository,
            retention=retention,
        )
        initial_settings = KartographSettings.from_dict(settings_repository.load_settings())
        catalog = symbol_catalog_repository.load()
        self.symbol_catalog_warning = catalog.warning
        self._state: AppState = AppState(
            settings=initial_settings, symbol_catalog=catalog.symbols, competence_catalog=catalog.competences
        )
        self._state_version = 0
        self._content_version = 0
        self._derived: tuple[int, PlanDerivedData] | None = None
        self._on_state_changed = on_state_changed
        self._registry = IntentRegistry()
        self._register_handlers()

    # ------------------------------------------------------------------
    # Öffentliche Schnittstelle
    # ------------------------------------------------------------------

    @property
    def state(self) -> AppState:
        """Aktueller, unveränderlicher Anwendungszustand."""
        return self._state

    @property
    def state_version(self) -> int:
        """Monoton steigender Zähler, hochgezählt bei jeder tatsächlichen Zustandsänderung.

        Dient GUI-seitigen Caches (z. B. Redraw-/Tabellen-Memoization) als billiger
        Invalidierungs-Schlüssel, da die Domänenobjekte in ``current_plan`` selbst
        mutierbar sind (``@dataclass(slots=True)`` ohne ``frozen=True``) und ihre
        ``id()`` deshalb kein verlässlicher Cache-Schlüssel wäre. Bewusst grobgranular:
        unterscheidet nicht nach Art der Änderung, invalidiert also auch Caches, die
        von einer konkreten Änderung gar nicht betroffen wären. Eine feinere,
        fachlich differenzierte Invalidierung ist eine mögliche spätere Optimierung,
        aber kein Bestandteil dieses einfachen Zählers.
        """
        return self._state_version

    @property
    def content_version(self) -> int:
        """Wie ``state_version``, zählt aber nur, wenn sich darstellungsrelevanter Inhalt ändert.

        Reine Auswahl-/Statusänderungen (``app_state.PRESENTATION_ONLY_FIELDS``)
        lassen ihn unverändert. Schlüssel für alle Caches und Render-
        Entscheidungen, die nur vom *Inhalt* abhängen (abgeleitete Plandaten,
        Raster-Tische, Doku-Tabellenmodell, Details-Panel) — eine
        Cursorbewegung verwirft sie damit nicht mehr.
        """
        return self._content_version

    def derived(self) -> PlanDerivedData | None:
        """Abgeleitete Anzeigedaten des aktuellen Plans für den aktuellen Inhaltsstand.

        Genau ein Objekt pro ``content_version`` (lazy, s. ``PlanDerivedData``);
        ``None`` ohne geöffneten Plan.
        """
        plan = self._state.current_plan
        if plan is None:
            return None
        if self._derived is None or self._derived[0] != self._content_version or self._derived[1].plan is not plan:
            self._derived = (self._content_version, PlanDerivedData(plan, self._state.active_course))
        return self._derived[1]

    @property
    def plan_repository(self) -> Any:
        """Das verwendete ``SeatingPlanRepository`` (für GUI-Mixins, die noch nicht migriert sind)."""
        return self._ctx.plan_repository

    @property
    def retention(self) -> Any:
        """Löschfristen zum Lesen des Stands (gelöscht wird nur über Intents)."""
        return self._ctx.retention

    @property
    def settings_repository(self) -> Any:
        """Das verwendete ``SettingsRepository`` (für GUI-Mixins, die noch nicht migriert sind)."""
        return self._ctx.settings_repository

    def set_plan_save_scheduler(self, scheduler: Callable[[SeatingPlan, Path], None] | None) -> None:
        """Setzt (oder entfernt) den GUI-seitigen Hook für debounced Speichern.

        Wird von der GUI einmalig nach dem Aufbau des Hauptfensters aufgerufen
        (analog zu ``self._controller._on_state_changed = self.apply_state``
        in ``main_window.py``), damit ``_record_and_save()`` in den Handlern
        Schreibvorgänge an einen Tk-``after()``-basierten Debouncer delegieren
        kann, statt bei jedem Edit sofort synchron zu speichern. Ohne Aufruf
        (z. B. in Tests) bleibt ``ctx.plan_save_scheduler`` ``None`` und das
        Verhalten unverändert synchron.

        Args:
            scheduler: Callable ``(plan, path) -> None``, das den eigentlichen
                Schreibvorgang verzögert auslöst; ``None`` deaktiviert das
                Debouncing wieder.
        """
        self._ctx.plan_save_scheduler = scheduler

    @property
    def default_plans_dir(self) -> Path:
        """Fallback-Verzeichnis für Plandateien, falls nichts konfiguriert ist."""
        return self._ctx.default_plans_dir

    def replace_plan_in_state(self, plan) -> None:
        """Ersetzt den Plan im aktuellen State ohne History-Eintrag.

        Nur für GUI-seitige Vor-Mutations-Anpassungen (z. B. Farbpaletten-Bedeutung
        vor einem Toggle). Löst keinen on_state_changed-Callback aus.

        Bumpt trotzdem ``state_version``: ``current_plan`` ändert sich hier auf
        demselben Weg wie bei einem Dispatch, nur ohne Callback — jeder Cache, der
        zwischen diesem Aufruf und dem folgenden Dispatch anhand von
        ``state_version`` gelesen wird, muss den neuen Plan sehen, nicht den alten.

        Args:
            plan: Plan, der den aktuellen ``current_plan`` im State ersetzt.
        """
        import dataclasses
        self._state = dataclasses.replace(self._state, current_plan=plan)
        self._state_version += 1
        self._content_version += 1

    def dispatch(self, intent: Intent) -> None:
        """Dispatcht *intent*, aktualisiert ``state`` und ruft den Callback.

        Gibt den alten State unverändert zurück, wenn kein Handler registriert
        ist oder der Handler einen Fehler wirft (wird vom Registry geloggt).
        Der Callback wird nur bei einer tatsächlichen Zustandsänderung aufgerufen.

        Args:
            intent: Auszuführender Intent.
        """
        new_state = self._registry.dispatch(intent, self._state)
        if new_state is not self._state:
            if content_changed(self._state, new_state):
                self._content_version += 1
            self._state = new_state
            self._state_version += 1
            try:
                self._on_state_changed(new_state)
            except Exception:
                _log.exception("on_state_changed-Callback hat eine Exception geworfen")

    # ------------------------------------------------------------------
    # Handler-Registrierung
    # ------------------------------------------------------------------

    def _register_handlers(self) -> None:
        """Registriert alle bekannten Intent-Typen mit ihrem jeweiligen Handler in der Registry.

        Jeder Handler wird als Lambda mit ``ctx`` (per Closure gebunden)
        eingetragen, damit die im ``IntentRegistry``-Aufruf erwartete
        2-stellige Signatur ``(intent, state)`` erhalten bleibt.
        """
        ctx = self._ctx
        r = self._registry

        # Plan
        r.register(OpenPlanIntent,       lambda i, s: handle_open_plan(i, s, ctx))
        r.register(CreatePlanIntent,     lambda i, s: handle_create_plan(i, s, ctx))
        r.register(RenamePlanIntent,     lambda i, s: handle_rename_plan(i, s, ctx))
        r.register(DeletePlanIntent,     lambda i, s: handle_delete_plan(i, s, ctx))
        r.register(DuplicatePlanIntent,  lambda i, s: handle_duplicate_plan(i, s, ctx))
        r.register(ArchivePlanIntent,    lambda i, s: handle_archive_plan(i, s, ctx))
        r.register(TakeOverPlanIntent,   lambda i, s: handle_take_over_plan(i, s, ctx))
        r.register(RunRetentionIntent, lambda i, s: handle_run_retention(i, s, ctx))
        r.register(ApplySeatingTemplateIntent, lambda i, s: handle_apply_seating_template(i, s, ctx))
        r.register(RestorePlanIntent,    lambda i, s: handle_restore_plan(i, s, ctx))

        # Kurse und Mitglieder
        r.register(SelectCourseIntent, lambda i, s: handle_select_course(i, s, ctx))
        r.register(AddCourseIntent, lambda i, s: handle_add_course(i, s, ctx))
        r.register(RemoveCourseIntent, lambda i, s: handle_remove_course(i, s, ctx))
        r.register(AddMembersIntent, lambda i, s: handle_add_members(i, s, ctx))
        r.register(RemoveUnseatedMembersIntent, lambda i, s: handle_remove_unseated_members(i, s, ctx))
        r.register(SeatMembersIntent, lambda i, s: handle_seat_members(i, s, ctx))

        # Student
        r.register(CreateStudentIntent,  lambda i, s: handle_create_student(i, s, ctx))
        r.register(MoveStudentIntent,    lambda i, s: handle_move_student(i, s, ctx))
        r.register(RenameStudentIntent,  lambda i, s: handle_rename_student(i, s, ctx))
        r.register(SetNicknameIntent,    lambda i, s: handle_set_nickname(i, s, ctx))
        r.register(DeleteStudentsIntent, lambda i, s: handle_delete_students(i, s, ctx))
        r.register(SetTeacherSeatIntent, lambda i, s: handle_set_teacher_seat(i, s, ctx))
        r.register(SetPermanentlyAbsentIntent, lambda i, s: handle_set_permanently_absent(i, s, ctx))

        # Symbol
        r.register(ToggleDiagnosticSymbolIntent,    lambda i, s: handle_toggle_diagnostic_symbol(i, s, ctx))
        r.register(RecordDocumentationSymbolIntent, lambda i, s: handle_record_documentation_symbol(i, s, ctx))

        # Participation
        r.register(SetParticipationRatingIntent, lambda i, s: handle_set_participation_rating(i, s, ctx))

        # Color
        r.register(ToggleColorIntent, lambda i, s: handle_toggle_color(i, s, ctx))
        r.register(AddFlagColumnIntent, lambda i, s: handle_add_flag_column(i, s, ctx))
        r.register(DeleteFlagColumnIntent, lambda i, s: handle_delete_flag_column(i, s, ctx))
        r.register(SetPaletteMeaningIntent, lambda i, s: handle_set_palette_meaning(i, s, ctx))
        r.register(ApplyTablegroupSettingsIntent, lambda i, s: handle_apply_tablegroup_settings(i, s, ctx))

        # Custom Symbol
        r.register(AddCustomSymbolIntent, lambda i, s: handle_add_custom_symbol(i, s, ctx))
        r.register(UpdateCustomSymbolIntent, lambda i, s: handle_update_custom_symbol(i, s, ctx))
        r.register(DeleteCustomSymbolIntent, lambda i, s: handle_delete_custom_symbol(i, s, ctx))
        r.register(SetSymbolOverrideIntent, lambda i, s: handle_set_symbol_override(i, s, ctx))
        # Programmweiter Katalog (keine Plan-History)
        r.register(UpdateCatalogSymbolIntent, lambda i, s: handle_update_catalog_symbol(i, s, ctx))
        r.register(AddCatalogSymbolIntent, lambda i, s: handle_add_catalog_symbol(i, s, ctx))
        r.register(UpdateCompetenceIntent, lambda i, s: handle_update_competence(i, s, ctx))
        r.register(AddCompetenceIntent, lambda i, s: handle_add_competence(i, s, ctx))

        # Notizen
        r.register(SetNotesIntent, lambda i, s: handle_set_notes(i, s, ctx))
        r.register(AddNoteColumnIntent, lambda i, s: handle_add_note_column(i, s, ctx))
        r.register(DeleteNoteColumnIntent, lambda i, s: handle_delete_note_column(i, s, ctx))
        r.register(RenameNoteColumnIntent, lambda i, s: handle_rename_note_column(i, s, ctx))
        r.register(SetNoteValueIntent, lambda i, s: handle_set_note_value(i, s, ctx))

        # Snapshot
        r.register(CreateSnapshotIntent,  lambda i, s: handle_create_snapshot(i, s, ctx))
        r.register(DeleteSnapshotIntent,  lambda i, s: handle_delete_snapshot(i, s, ctx))
        r.register(RenameSnapshotIntent,  lambda i, s: handle_rename_snapshot(i, s, ctx))
        r.register(RestoreSnapshotIntent, lambda i, s: handle_restore_snapshot(i, s, ctx))

        # Grade
        r.register(AddGradeColumnIntent,       lambda i, s: handle_add_grade_column(i, s, ctx))
        r.register(DeleteGradeColumnIntent,    lambda i, s: handle_delete_grade_column(i, s, ctx))
        r.register(RenameGradeColumnIntent,    lambda i, s: handle_rename_grade_column(i, s, ctx))
        r.register(RecordGradeIntent,          lambda i, s: handle_record_grade(i, s, ctx))
        r.register(ResolveGradeConflictsIntent, lambda i, s: handle_resolve_grade_conflicts(i, s, ctx))
        r.register(UpdateGradeWeightingIntent, lambda i, s: handle_update_grade_weighting(i, s, ctx))
        r.register(SetGradeScaleIntent,        lambda i, s: handle_set_grade_scale(i, s, ctx))

        # Abgaben
        r.register(ApplyMissingSubmissionsIntent, lambda i, s: handle_apply_missing_submissions(i, s, ctx))
        r.register(SetSubmissionStatusIntent,     lambda i, s: handle_set_submission_status(i, s, ctx))

        # Session
        r.register(AddSessionIntent,         lambda i, s: handle_add_session(i, s, ctx))
        r.register(DeleteSessionIntent,      lambda i, s: handle_delete_session(i, s, ctx))
        r.register(RenameSessionIntent,      lambda i, s: handle_rename_session(i, s, ctx))
        r.register(NavigateSessionIntent,    lambda i, s: handle_navigate_session(i, s, ctx))
        r.register(GoToTodayIntent,          lambda i, s: handle_go_to_today(i, s, ctx))
        r.register(ClearDocEntryIntent,      lambda i, s: handle_clear_doc_entry(i, s, ctx))
        r.register(SetDocEntryIntent,        lambda i, s: handle_set_doc_entry(i, s, ctx))

        # Navigation
        r.register(SelectCellIntent,     lambda i, s: handle_select_cell(i, s, ctx))
        r.register(MoveSelectionIntent,  lambda i, s: handle_move_selection(i, s, ctx))
        r.register(ClearSelectionIntent, lambda i, s: handle_clear_selection(i, s, ctx))

        # Edit
        r.register(UndoIntent,           lambda i, s: handle_undo(i, s, ctx))
        r.register(RedoIntent,           lambda i, s: handle_redo(i, s, ctx))
        r.register(CopySelectionIntent,  lambda i, s: handle_copy_selection(i, s, ctx))
        r.register(CutSelectionIntent,   lambda i, s: handle_cut_selection(i, s, ctx))
        r.register(PasteSelectionIntent, lambda i, s: handle_paste_selection(i, s, ctx))

        # View
        r.register(SetEditorSurfaceIntent,       lambda i, s: handle_set_editor_surface(i, s, ctx))
        r.register(ToggleEditorSurfaceIntent,    lambda i, s: handle_toggle_editor_surface(i, s, ctx))
        r.register(ZoomInIntent,                 lambda i, s: handle_zoom_in(i, s, ctx))
        r.register(ZoomOutIntent,                lambda i, s: handle_zoom_out(i, s, ctx))
        r.register(ResetViewIntent,              lambda i, s: handle_reset_view(i, s, ctx))
        r.register(ExportCompletedIntent,      lambda i, s: handle_export_completed(i, s, ctx))
        r.register(OpenSettingsIntent,           lambda i, s: handle_open_settings(i, s, ctx))
        r.register(UpdateSettingsIntent,         lambda i, s: handle_update_settings(i, s, ctx))
        r.register(OpenTablegroupSettingsIntent, lambda i, s: handle_open_tablegroup_settings(i, s, ctx))
