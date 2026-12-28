"""B6 — Tests für Handler-Isolation und Controller-Integration.

Abdeckung:
  - Handler-Funktionen direkt aufgerufen (kein GUI, kein Tkinter)
  - KartographAppController: dispatch → state-Update → Callback
"""

from __future__ import annotations

import dataclasses
import tempfile
from copy import deepcopy
from datetime import date
from pathlib import Path


from kartograph.application.app_controller import KartographAppController
from kartograph.infrastructure.repositories.symbol_catalog_repository import JsonSymbolCatalogRepository
from kartograph.application.app_state import AppState, EditorSurface, InteractionMode
from kartograph.application.handler_context import HandlerContext
from kartograph.application.handlers.note_handlers import handle_set_notes
from kartograph.application.handlers.snapshot_handlers import (
    handle_create_snapshot,
    handle_delete_snapshot,
    handle_rename_snapshot,
    handle_restore_snapshot,
)
from kartograph.application.handlers.edit_handlers import (
    handle_copy_selection,
    handle_cut_selection,
    handle_paste_selection,
    handle_redo,
    handle_undo,
)
from kartograph.application.handlers.custom_symbol_handlers import (
    handle_add_custom_symbol,
    handle_delete_custom_symbol,
    handle_update_custom_symbol,
)
from kartograph.application.handlers.grade_handlers import (
    handle_add_grade_column,
    handle_delete_grade_column,
    handle_record_grade,
    handle_set_grade_scale,
)
from kartograph.application.handlers.participation_handlers import handle_set_participation_rating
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
from kartograph.application.handlers.session_handlers import (
    handle_add_session,
    handle_go_to_today,
    handle_navigate_session,
)
from kartograph.application.handlers.student_handlers import (
    handle_create_student,
    handle_delete_students,
    handle_rename_student,
    handle_set_nickname,
)
from kartograph.application.handlers.view_handlers import (
    handle_open_settings,
    handle_reset_view,
    handle_update_settings,
    handle_zoom_in,
    handle_zoom_out,
)
from kartograph.core.domain.models_v4 import CourseBook, Seat, Session, SessionEntry
from kartograph.core.domain.plan_history import PlanHistory
from kartograph.core.domain.plan_selection import RectSelection
from kartograph.core.domain.settings import KartographSettings
from kartograph.core.domain.student_id import StudentId
from kartograph.core.intents.note_intents import SetNotesIntent
from kartograph.core.intents.snapshot_intents import (
    CreateSnapshotIntent,
    DeleteSnapshotIntent,
    RenameSnapshotIntent,
    RestoreSnapshotIntent,
)
from kartograph.core.intents.edit_intents import (
    CopySelectionIntent,
    CutSelectionIntent,
    PasteSelectionIntent,
    RedoIntent,
    UndoIntent,
)
from kartograph.core.intents.custom_symbol_intents import (
    AddCustomSymbolIntent,
    DeleteCustomSymbolIntent,
    UpdateCustomSymbolIntent,
)
from kartograph.core.domain.grade_scale import SCALE_POINTS_0_15, SCALE_SCHOOL_1_6
from kartograph.core.intents.grade_intents import (
    AddGradeColumnIntent,
    DeleteGradeColumnIntent,
    RecordGradeIntent,
    SetGradeScaleIntent,
)
from kartograph.core.intents.participation_intents import SetParticipationRatingIntent
from kartograph.core.intents.navigation_intents import (
    ClearSelectionIntent,
    MoveSelectionIntent,
    SelectCellIntent,
)
from kartograph.core.intents.plan_intents import (
    ArchivePlanIntent,
    CreatePlanIntent,
    DeletePlanIntent,
    DuplicatePlanIntent,
    OpenPlanIntent,
    RenamePlanIntent,
    RestorePlanIntent,
)
from kartograph.core.intents.session_intents import AddSessionIntent, GoToTodayIntent, NavigateSessionIntent
from kartograph.core.intents.student_intents import (
    CreateStudentIntent,
    DeleteStudentsIntent,
    MoveStudentIntent,
    RenameStudentIntent,
    SetNicknameIntent,
)
from kartograph.core.intents.view_intents import (
    OpenSettingsIntent,
    ResetViewIntent,
    SetEditorSurfaceIntent,
    UpdateSettingsIntent,
    ZoomInIntent,
    ZoomOutIntent,
)
from tests.conftest import COURSE, make_plan, make_snapshot, make_student


# ---------------------------------------------------------------------------
# Fake-Infrastruktur (kein I/O, kein Tkinter)
# ---------------------------------------------------------------------------

class FakePlanRepository:
    """In-Memory-Repository für Tests."""

    ARCHIVE_DIRNAME = "ALT"

    def __init__(self, plans: dict[Path, object] | None = None) -> None:
        from kartograph.core.domain.models_v4 import Classroom, PlanMeta, SeatingPlan, TeacherSeat
        self._plans: dict[Path, object] = plans or {}
        self._SeatingPlan = SeatingPlan
        self._PlanMeta = PlanMeta
        self._Classroom = Classroom
        self._TeacherSeat = TeacherSeat

    def _archive_dir(self, plans_dir: Path) -> Path:
        return plans_dir / self.ARCHIVE_DIRNAME

    def list_plans(self, plans_dir: Path) -> list[tuple[Path, object]]:
        return [(p, plan) for p, plan in self._plans.items() if p.parent == plans_dir]

    def list_archived_plans(self, plans_dir: Path) -> list[tuple[Path, object]]:
        archive_dir = self._archive_dir(plans_dir)
        return [(p, plan) for p, plan in self._plans.items() if p.parent == archive_dir]

    def archive_plan(self, plan_path: Path) -> Path:
        if plan_path.parent.name == self.ARCHIVE_DIRNAME:
            raise ValueError(f"Plan liegt bereits im Archiv: {plan_path.name}")
        if plan_path not in self._plans:
            raise FileNotFoundError(f"Plandatei nicht gefunden: {plan_path.name}")
        target_path = self._archive_dir(plan_path.parent) / plan_path.name
        if target_path in self._plans:
            raise FileExistsError(f"Im Archiv liegt bereits eine Datei mit diesem Namen: {target_path.name}")
        self._plans[target_path] = self._plans.pop(plan_path)
        return target_path

    def restore_plan(self, plan_path: Path) -> Path:
        plans_dir = plan_path.parent.parent
        if self._archive_dir(plans_dir) != plan_path.parent:
            raise ValueError(f"Plan liegt nicht im Archiv: {plan_path.name}")
        if plan_path not in self._plans:
            raise FileNotFoundError(f"Plandatei nicht gefunden: {plan_path.name}")
        target_path = plans_dir / plan_path.name
        if target_path in self._plans:
            raise FileExistsError(f"Es existiert bereits ein Plan mit diesem Namen: {target_path.name}")
        self._plans[target_path] = self._plans.pop(plan_path)
        return target_path

    def load_plan(self, plan_path: Path) -> object:
        if plan_path not in self._plans:
            raise FileNotFoundError(f"Plan nicht gefunden: {plan_path}")
        return self._plans[plan_path]

    open_plan = load_plan

    def save_plan(self, plan: object, plan_path: Path) -> None:
        self._plans[plan_path] = plan

    def create_new_plan(
        self, plans_dir: Path, plan_name: str, overwrite: bool = False, *, kind: object = None
    ) -> tuple[Path, object]:
        name = plan_name.strip() or "Neuer Sitzplan"
        path = plans_dir / f"{name}.json"
        plan = self._SeatingPlan(
            format_version=4,
            plan_id="fakeid",
            meta=self._PlanMeta(name=name),
            classroom=self._Classroom(teacher_seat=self._TeacherSeat(x=0, y=0)),
            course_books=[CourseBook(COURSE)],
        )
        self._plans[path] = plan
        return path, plan

    def rename_plan(
        self, source_path: Path, new_name: str, overwrite: bool = False
    ) -> tuple[Path, object]:
        new_path = source_path.with_name(f"{new_name}.json")
        if new_path != source_path and new_path in self._plans and not overwrite:
            raise FileExistsError(f"Plandatei existiert bereits: {new_path.name}")
        plan = self._plans.pop(source_path)
        plan.meta.name = new_name
        self._plans[new_path] = plan
        return new_path, plan

    def delete_plan(self, plan_path: Path) -> None:
        self._plans.pop(plan_path, None)

    def learning_group(self, plan_path: Path) -> None:
        return None

    def recreate_plan(self, plan: object, plan_path: Path, group: None) -> None:
        self.save_plan(plan, plan_path)

    def duplicate_plan(
        self, source_path: Path, target_name: str, overwrite: bool = False
    ) -> tuple[Path, object]:
        target_path = source_path.with_name(f"{target_name}.json")
        if target_path != source_path and target_path in self._plans and not overwrite:
            raise FileExistsError(f"Plandatei existiert bereits: {target_path.name}")
        clone = deepcopy(self._plans[source_path])
        clone.meta.name = target_name
        self._plans[target_path] = clone
        return target_path, clone

    def plan_name_taken(self, source_path: Path, name: str) -> bool:
        target_path = source_path.with_name(f"{name}.json")
        return target_path != source_path and target_path in self._plans


class FakeSettingsRepository:
    """In-Memory-Settings-Repository für Tests (persistiert tatsächlich)."""

    def __init__(self, initial: dict | None = None) -> None:
        self._payload: dict = dict(initial or {})

    def load_settings(self) -> dict:
        return dict(self._payload)

    def save_settings(self, payload: dict) -> bool:
        self._payload = dict(payload)
        return True


PLANS_DIR = Path("/fake/plans")
# Echtes temporäres Verzeichnis (nicht "/fake/..."), da load_catalog()
# beim Controller-Start tatsächlich Dateien liest/anlegt.
_CATALOG_DIR = Path(tempfile.mkdtemp())
SYMBOLS_PATH = _CATALOG_DIR / "symbols.json"
COMPETENCES_PATH = _CATALOG_DIR / "competences.json"


def make_ctx(plans: dict | None = None) -> HandlerContext:
    return HandlerContext(
        plan_repository=FakePlanRepository(plans),
        settings_repository=FakeSettingsRepository(),
        history=PlanHistory(),
        default_plans_dir=PLANS_DIR,
    )


def make_state_with_plan(plan=None, path: Path | None = None) -> AppState:
    p = plan or make_plan()
    pt = path or PLANS_DIR / "test.json"
    return AppState(
        current_plan=p,
        current_plan_path=pt,
        active_course=COURSE,
        interaction_mode=InteractionMode.GRID,
    )


# ---------------------------------------------------------------------------
# Handler-Isolation: Plan-Handler
# ---------------------------------------------------------------------------

class TestHandlePlanHandlers:
    def test_open_plan_sets_current_plan(self):
        plan = make_plan(name="Klasse 5a")
        path = PLANS_DIR / "klasse5a.json"
        ctx = make_ctx({path: plan})
        state = AppState()

        result = handle_open_plan(OpenPlanIntent(plan_path=path), state, ctx)

        assert result.current_plan is plan
        assert result.current_plan_path == path

    def test_open_plan_sets_interaction_mode_to_grid(self):
        plan = make_plan()
        path = PLANS_DIR / "test.json"
        ctx = make_ctx({path: plan})

        result = handle_open_plan(OpenPlanIntent(plan_path=path), AppState(), ctx)

        assert result.interaction_mode == InteractionMode.GRID

    def test_open_plan_resets_undo_redo(self):
        plan = make_plan()
        path = PLANS_DIR / "test.json"
        ctx = make_ctx({path: plan})

        result = handle_open_plan(OpenPlanIntent(plan_path=path), AppState(), ctx)

        assert result.can_undo is False
        assert result.can_redo is False

    def test_open_plan_with_missing_file_returns_error_status(self):
        ctx = make_ctx()
        missing = PLANS_DIR / "missing.json"

        result = handle_open_plan(OpenPlanIntent(plan_path=missing), AppState(), ctx)

        assert result.current_plan is None
        assert "missing" in result.status_message.lower() or result.status_message != ""

    def test_create_plan_returns_new_plan(self):
        ctx = make_ctx()

        result = handle_create_plan(CreatePlanIntent(name="Neue Klasse"), AppState(), ctx)

        assert result.current_plan is not None
        assert result.current_plan.meta.name == "Neue Klasse"

    def test_create_plan_sets_grid_mode(self):
        ctx = make_ctx()

        result = handle_create_plan(CreatePlanIntent(name="X"), AppState(), ctx)

        assert result.interaction_mode == InteractionMode.GRID

    def test_delete_open_plan_clears_current_plan(self):
        plan = make_plan()
        path = PLANS_DIR / "test.json"
        ctx = make_ctx({path: plan})
        state = make_state_with_plan(plan, path)

        result = handle_delete_plan(DeletePlanIntent(plan_path=path), state, ctx)

        assert result.current_plan is None
        assert result.current_plan_path is None
        assert result.interaction_mode == InteractionMode.LIST

    def test_delete_other_plan_keeps_current_plan(self):
        plan = make_plan()
        current_path = PLANS_DIR / "current.json"
        other_path = PLANS_DIR / "other.json"
        ctx = make_ctx({current_path: plan, other_path: make_plan()})
        state = make_state_with_plan(plan, current_path)

        result = handle_delete_plan(DeletePlanIntent(plan_path=other_path), state, ctx)

        assert result.current_plan is plan

    def test_duplicate_plan_creates_copy_with_chosen_name(self):
        plan = make_plan(name="Klasse 5a")
        path = PLANS_DIR / "klasse5a.json"
        ctx = make_ctx({path: plan})

        result = handle_duplicate_plan(
            DuplicatePlanIntent(plan_path=path, new_name="Klasse 5a Kopie"), AppState(), ctx
        )

        new_path = PLANS_DIR / "Klasse 5a Kopie.json"
        assert ctx.plan_repository._plans[new_path].meta.name == "Klasse 5a Kopie"
        assert any(entry.path == new_path for entry in result.plan_list)

    def test_duplicate_plan_with_name_conflict_returns_error_status(self):
        plan = make_plan()
        path = PLANS_DIR / "klasse5a.json"
        conflict_path = PLANS_DIR / "Kopie.json"
        ctx = make_ctx({path: plan, conflict_path: make_plan(name="Kopie")})

        result = handle_duplicate_plan(
            DuplicatePlanIntent(plan_path=path, new_name="Kopie"), AppState(), ctx
        )

        assert result.status_message != ""
        assert "fehler" in result.status_message.lower()

    def test_duplicate_plan_with_overwrite_replaces_conflicting_file(self):
        plan = make_plan(name="Original")
        path = PLANS_DIR / "klasse5a.json"
        conflict_path = PLANS_DIR / "Kopie.json"
        ctx = make_ctx({path: plan, conflict_path: make_plan(name="Kopie")})

        result = handle_duplicate_plan(
            DuplicatePlanIntent(plan_path=path, new_name="Kopie", overwrite=True), AppState(), ctx
        )

        assert ctx.plan_repository._plans[conflict_path].meta.name == "Kopie"
        assert result.status_message == "Plan dupliziert: Kopie"

    def test_rename_plan_with_name_conflict_returns_error_status(self):
        plan = make_plan(name="Original")
        path = PLANS_DIR / "klasse5a.json"
        conflict_path = PLANS_DIR / "Klasse 5b.json"
        ctx = make_ctx({path: plan, conflict_path: make_plan(name="Klasse 5b")})

        result = handle_rename_plan(
            RenamePlanIntent(plan_path=path, new_name="Klasse 5b"), AppState(), ctx
        )

        assert result.status_message != ""
        assert "fehler" in result.status_message.lower()
        assert path in ctx.plan_repository._plans
        assert ctx.plan_repository._plans[conflict_path].meta.name == "Klasse 5b"

    def test_rename_plan_with_overwrite_replaces_conflicting_file(self):
        plan = make_plan(name="Original")
        path = PLANS_DIR / "klasse5a.json"
        conflict_path = PLANS_DIR / "Klasse 5b.json"
        ctx = make_ctx({path: plan, conflict_path: make_plan(name="Klasse 5b")})

        handle_rename_plan(
            RenamePlanIntent(plan_path=path, new_name="Klasse 5b", overwrite=True), AppState(), ctx
        )

        assert ctx.plan_repository._plans[conflict_path].meta.name == "Klasse 5b"
        assert path not in ctx.plan_repository._plans

    def test_archive_open_plan_clears_current_plan(self):
        plan = make_plan()
        path = PLANS_DIR / "test.json"
        ctx = make_ctx({path: plan})
        state = make_state_with_plan(plan, path)

        result = handle_archive_plan(ArchivePlanIntent(plan_path=path), state, ctx)

        assert result.current_plan is None
        assert result.current_plan_path is None
        assert result.interaction_mode == InteractionMode.LIST

    def test_archive_other_plan_keeps_current_plan(self):
        plan = make_plan()
        current_path = PLANS_DIR / "current.json"
        other_path = PLANS_DIR / "other.json"
        ctx = make_ctx({current_path: plan, other_path: make_plan()})
        state = make_state_with_plan(plan, current_path)

        result = handle_archive_plan(ArchivePlanIntent(plan_path=other_path), state, ctx)

        assert result.current_plan is plan
        assert result.current_plan_path == current_path

    def test_archive_plan_moves_file_out_of_normal_listing(self):
        plan = make_plan()
        path = PLANS_DIR / "test.json"
        ctx = make_ctx({path: plan})

        result = handle_archive_plan(ArchivePlanIntent(plan_path=path), AppState(), ctx)

        assert not any(entry.path == path for entry in result.plan_list)

    def test_archive_plan_visible_as_archived_when_setting_enabled(self):
        plan = make_plan(name="Klasse 5a")
        path = PLANS_DIR / "test.json"
        ctx = make_ctx({path: plan})
        state = AppState(settings=KartographSettings(show_archived_plans=True))

        result = handle_archive_plan(ArchivePlanIntent(plan_path=path), state, ctx)

        archived_entry = next(e for e in result.plan_list if e.name == "Klasse 5a")
        assert archived_entry.is_archived is True

    def test_archive_plan_with_existing_archive_entry_returns_error_status(self):
        plan = make_plan()
        path = PLANS_DIR / "test.json"
        archive_path = PLANS_DIR / "ALT" / "test.json"
        ctx = make_ctx({path: plan, archive_path: make_plan()})

        result = handle_archive_plan(ArchivePlanIntent(plan_path=path), AppState(), ctx)

        assert result.status_message == "Fehler beim Archivieren"

    def test_restore_plan_does_not_touch_editor_state(self):
        open_plan = make_plan(name="Offener Plan")
        open_path = PLANS_DIR / "offen.json"
        archived_path = PLANS_DIR / "ALT" / "archiviert.json"
        ctx = make_ctx({open_path: open_plan, archived_path: make_plan(name="Archiviert")})
        state = make_state_with_plan(open_plan, open_path)

        result = handle_restore_plan(RestorePlanIntent(plan_path=archived_path), state, ctx)

        assert result.current_plan is open_plan
        assert result.current_plan_path == open_path
        assert result.interaction_mode == state.interaction_mode

    def test_restore_plan_moves_file_back_into_normal_listing(self):
        archived_path = PLANS_DIR / "ALT" / "test.json"
        ctx = make_ctx({archived_path: make_plan(name="Klasse 5a")})

        result = handle_restore_plan(RestorePlanIntent(plan_path=archived_path), AppState(), ctx)

        restored_entry = next(e for e in result.plan_list if e.name == "Klasse 5a")
        assert restored_entry.is_archived is False
        assert restored_entry.path == PLANS_DIR / "test.json"

    def test_restore_plan_with_existing_target_returns_error_status(self):
        archived_path = PLANS_DIR / "ALT" / "test.json"
        target_path = PLANS_DIR / "test.json"
        ctx = make_ctx({archived_path: make_plan(), target_path: make_plan()})

        result = handle_restore_plan(RestorePlanIntent(plan_path=archived_path), AppState(), ctx)

        assert result.status_message == "Fehler beim Wiederherstellen"


# ---------------------------------------------------------------------------
# Regressionstests: History bleibt beim Wiederbetreten desselben Kurses erhalten
# ---------------------------------------------------------------------------

class TestPlanHistoryPersistsAcrossReopen:
    def test_reopening_same_plan_preserves_undo_history(self):
        plan = make_plan()
        path = PLANS_DIR / "test.json"
        ctx = make_ctx({path: plan})
        opened = handle_open_plan(OpenPlanIntent(plan_path=path), AppState(), ctx)
        edited = handle_create_student(CreateStudentIntent(x=1, y=0), opened, ctx)
        assert edited.can_undo is True

        left = handle_clear_selection(ClearSelectionIntent(), edited, ctx)
        reopened = handle_open_plan(OpenPlanIntent(plan_path=path), left, ctx)

        assert reopened.can_undo is True

    def test_opening_different_plan_resets_undo_history(self):
        plan_a = make_plan()
        path_a = PLANS_DIR / "a.json"
        plan_b = make_plan()
        path_b = PLANS_DIR / "b.json"
        ctx = make_ctx({path_a: plan_a, path_b: plan_b})
        opened_a = handle_open_plan(OpenPlanIntent(plan_path=path_a), AppState(), ctx)
        edited_a = handle_create_student(CreateStudentIntent(x=1, y=0), opened_a, ctx)
        assert edited_a.can_undo is True

        opened_b = handle_open_plan(OpenPlanIntent(plan_path=path_b), edited_a, ctx)

        assert opened_b.can_undo is False
        assert ctx.history.plan_path == path_b

    def test_undo_after_reopening_same_plan_restores_previous_state(self):
        plan = make_plan()
        path = PLANS_DIR / "test.json"
        ctx = make_ctx({path: plan})
        opened = handle_open_plan(OpenPlanIntent(plan_path=path), AppState(), ctx)
        edited = handle_create_student(CreateStudentIntent(x=1, y=0), opened, ctx)
        left = handle_clear_selection(ClearSelectionIntent(), edited, ctx)
        reopened = handle_open_plan(OpenPlanIntent(plan_path=path), left, ctx)

        result = handle_undo(UndoIntent(), reopened, ctx)

        assert result.current_plan.student_at(1, 0) is None


# ---------------------------------------------------------------------------
# Regressionstests: Sitzplan-Löschen ist rückgängig machbar
# ---------------------------------------------------------------------------

class TestDeletePlanUndo:
    def test_undo_after_delete_restores_file(self):
        plan = make_plan(name="Klasse 5a")
        path = PLANS_DIR / "klasse5a.json"
        ctx = make_ctx({path: plan})
        state = make_state_with_plan(plan, path)

        deleted = handle_delete_plan(DeletePlanIntent(plan_path=path), state, ctx)
        result = handle_undo(UndoIntent(), deleted, ctx)

        assert path in ctx.plan_repository._plans
        assert ctx.list_history.peek_undo() is None
        assert any(e.path == path for e in result.plan_list)
        assert result.status_message == "Löschen rückgängig gemacht"

    def test_undo_after_delete_only_restores_most_recent(self):
        plan_a = make_plan(name="A")
        plan_b = make_plan(name="B")
        path_a = PLANS_DIR / "a.json"
        path_b = PLANS_DIR / "b.json"
        ctx = make_ctx({path_a: plan_a, path_b: plan_b})

        handle_delete_plan(DeletePlanIntent(plan_path=path_a), AppState(), ctx)
        handle_delete_plan(DeletePlanIntent(plan_path=path_b), AppState(), ctx)
        handle_undo(UndoIntent(), AppState(), ctx)

        assert path_b in ctx.plan_repository._plans
        assert path_a not in ctx.plan_repository._plans

    def test_second_undo_after_delete_restore_does_nothing(self):
        plan = make_plan()
        path = PLANS_DIR / "test.json"
        ctx = make_ctx({path: plan})

        handle_delete_plan(DeletePlanIntent(plan_path=path), AppState(), ctx)
        handle_undo(UndoIntent(), AppState(), ctx)
        result = handle_undo(UndoIntent(), AppState(), ctx)

        assert result.status_message == "Nichts rückgängig zu machen"

    def test_undo_after_delete_does_not_overwrite_recreated_plan(self):
        plan = make_plan(name="Klasse 5a")
        path = PLANS_DIR / "Klasse 5a.json"
        ctx = make_ctx({path: plan})

        handle_delete_plan(DeletePlanIntent(plan_path=path), AppState(), ctx)
        handle_create_plan(CreatePlanIntent(name="Klasse 5a"), AppState(), ctx)
        new_plan = ctx.plan_repository._plans[path]

        result = handle_undo(UndoIntent(), AppState(), ctx)

        assert ctx.plan_repository._plans[path] is new_plan
        assert ctx.list_history.peek_undo() is not None
        assert "existiert bereits" in result.status_message

    def test_failed_delete_does_not_set_undo_slot(self):
        class FailingDeleteRepository(FakePlanRepository):
            def delete_plan(self, plan_path: Path) -> None:
                raise OSError("Zugriff verweigert")

        plan = make_plan()
        path = PLANS_DIR / "test.json"
        ctx = make_ctx()
        ctx.plan_repository = FailingDeleteRepository({path: plan})

        result = handle_delete_plan(DeletePlanIntent(plan_path=path), AppState(), ctx)

        assert result.status_message == "Fehler beim Löschen"
        assert ctx.list_history.peek_undo() is None

    def test_deleting_open_plans_own_history_invalidates_it(self):
        plan = make_plan()
        path = PLANS_DIR / "test.json"
        ctx = make_ctx({path: plan})
        opened = handle_open_plan(OpenPlanIntent(plan_path=path), AppState(), ctx)
        left = handle_clear_selection(ClearSelectionIntent(), opened, ctx)
        assert ctx.history.plan_path == path

        handle_delete_plan(DeletePlanIntent(plan_path=path), left, ctx)

        assert ctx.history.plan_path is None


# ---------------------------------------------------------------------------
# Regressionstests: Sitzplan-Umbenennen ist rückgängig machbar (voller Stack)
# ---------------------------------------------------------------------------

class TestRenamePlanUndo:
    def test_undo_after_rename_restores_old_name_and_path(self):
        plan = make_plan(name="Klasse 5a")
        path = PLANS_DIR / "Klasse 5a.json"
        ctx = make_ctx({path: plan})

        handle_rename_plan(RenamePlanIntent(plan_path=path, new_name="Klasse 5b"), AppState(), ctx)
        new_path = PLANS_DIR / "Klasse 5b.json"
        assert new_path in ctx.plan_repository._plans
        assert path not in ctx.plan_repository._plans

        result = handle_undo(UndoIntent(), AppState(), ctx)

        assert path in ctx.plan_repository._plans
        assert new_path not in ctx.plan_repository._plans
        assert ctx.plan_repository._plans[path].meta.name == "Klasse 5a"
        assert result.status_message == "Umbenennen rückgängig gemacht"

    def test_redo_after_rename_undo_reapplies_rename(self):
        plan = make_plan(name="Klasse 5a")
        path = PLANS_DIR / "Klasse 5a.json"
        ctx = make_ctx({path: plan})
        new_path = PLANS_DIR / "Klasse 5b.json"

        handle_rename_plan(RenamePlanIntent(plan_path=path, new_name="Klasse 5b"), AppState(), ctx)
        handle_undo(UndoIntent(), AppState(), ctx)
        result = handle_redo(RedoIntent(), AppState(), ctx)

        assert new_path in ctx.plan_repository._plans
        assert path not in ctx.plan_repository._plans
        assert result.status_message == "Umbenennen wiederholt"

    def test_undo_after_rename_collision_is_rejected_and_stack_preserved(self):
        plan = make_plan(name="Klasse 5a")
        path = PLANS_DIR / "Klasse 5a.json"
        ctx = make_ctx({path: plan})
        new_path = PLANS_DIR / "Klasse 5b.json"

        handle_rename_plan(RenamePlanIntent(plan_path=path, new_name="Klasse 5b"), AppState(), ctx)
        # ein anderer Plan belegt inzwischen den freigewordenen alten Namen
        ctx.plan_repository._plans[path] = make_plan(name="Andere Klasse")

        result = handle_undo(UndoIntent(), AppState(), ctx)

        assert "existiert bereits" in result.status_message
        assert ctx.list_history.peek_undo() is not None
        assert new_path in ctx.plan_repository._plans

    def test_renaming_history_tracked_plan_updates_path_and_keeps_history(self):
        plan = make_plan(name="Klasse 5a")
        path = PLANS_DIR / "Klasse 5a.json"
        ctx = make_ctx({path: plan})
        opened = handle_open_plan(OpenPlanIntent(plan_path=path), AppState(), ctx)
        edited = handle_create_student(CreateStudentIntent(x=1, y=0), opened, ctx)
        assert edited.can_undo is True
        left = handle_clear_selection(ClearSelectionIntent(), edited, ctx)
        assert ctx.history.plan_path == path

        handle_rename_plan(RenamePlanIntent(plan_path=path, new_name="Klasse 5b"), left, ctx)

        new_path = PLANS_DIR / "Klasse 5b.json"
        assert ctx.history.plan_path == new_path
        reopened = handle_open_plan(OpenPlanIntent(plan_path=new_path), left, ctx)
        assert reopened.can_undo is True


# ---------------------------------------------------------------------------
# Regressionstests: Sitzplan-Duplizieren ist rückgängig machbar (voller Stack)
# ---------------------------------------------------------------------------

class TestDuplicatePlanUndo:
    def test_undo_after_duplicate_removes_copy_but_keeps_original(self):
        plan = make_plan(name="Klasse 5a")
        path = PLANS_DIR / "Klasse 5a.json"
        ctx = make_ctx({path: plan})

        handle_duplicate_plan(
            DuplicatePlanIntent(plan_path=path, new_name="Klasse 5a Kopie", overwrite=False), AppState(), ctx
        )
        copy_path = PLANS_DIR / "Klasse 5a Kopie.json"
        assert copy_path in ctx.plan_repository._plans

        result = handle_undo(UndoIntent(), AppState(), ctx)

        assert copy_path not in ctx.plan_repository._plans
        assert path in ctx.plan_repository._plans
        assert result.status_message == "Duplizieren rückgängig gemacht"

    def test_redo_after_duplicate_undo_recreates_identical_snapshot(self):
        """Redo muss den urspruenglich erzeugten Snapshot (gleiche plan_id) liefern,
        nicht bloss eine neue, erneut generierte Kopie."""
        plan = make_plan(name="Klasse 5a")
        path = PLANS_DIR / "Klasse 5a.json"
        ctx = make_ctx({path: plan})

        handle_duplicate_plan(
            DuplicatePlanIntent(plan_path=path, new_name="Klasse 5a Kopie", overwrite=False), AppState(), ctx
        )
        copy_path = PLANS_DIR / "Klasse 5a Kopie.json"
        original_plan_id = ctx.plan_repository._plans[copy_path].plan_id

        handle_undo(UndoIntent(), AppState(), ctx)
        result = handle_redo(RedoIntent(), AppState(), ctx)

        assert copy_path in ctx.plan_repository._plans
        assert ctx.plan_repository._plans[copy_path].plan_id == original_plan_id
        assert result.status_message == "Duplizieren wiederholt"

    def test_undo_after_duplicate_collision_is_rejected_and_stack_preserved(self):
        plan = make_plan(name="Klasse 5a")
        path = PLANS_DIR / "Klasse 5a.json"
        ctx = make_ctx({path: plan})

        handle_duplicate_plan(
            DuplicatePlanIntent(plan_path=path, new_name="Klasse 5a Kopie", overwrite=False), AppState(), ctx
        )
        handle_undo(UndoIntent(), AppState(), ctx)
        # zwischenzeitlich belegt ein anderer Plan denselben Namen erneut
        copy_path = PLANS_DIR / "Klasse 5a Kopie.json"
        ctx.plan_repository._plans[copy_path] = make_plan(name="Klasse 5a Kopie")

        result = handle_redo(RedoIntent(), AppState(), ctx)

        assert "existiert bereits" in result.status_message
        assert ctx.list_history.peek_redo() is not None

    def test_undoing_duplicate_of_history_tracked_plan_discards_that_history(self):
        plan = make_plan(name="Klasse 5a")
        path = PLANS_DIR / "Klasse 5a.json"
        ctx = make_ctx({path: plan})
        handle_duplicate_plan(
            DuplicatePlanIntent(plan_path=path, new_name="Klasse 5a Kopie", overwrite=False), AppState(), ctx
        )
        copy_path = PLANS_DIR / "Klasse 5a Kopie.json"
        opened_copy = handle_open_plan(OpenPlanIntent(plan_path=copy_path), AppState(), ctx)
        handle_clear_selection(ClearSelectionIntent(), opened_copy, ctx)
        assert ctx.history.plan_path == copy_path

        handle_undo(UndoIntent(), AppState(), ctx)

        assert ctx.history.plan_path is None


# ---------------------------------------------------------------------------
# Regressionstest: gemeinsamer LIFO-Stack ueber Rename/Delete/Duplicate hinweg
# ---------------------------------------------------------------------------

class TestMixedListActionStack:
    def _perform_rename_duplicate_delete(self, ctx):
        path_a = PLANS_DIR / "A.json"
        path_b = PLANS_DIR / "B.json"
        handle_rename_plan(RenamePlanIntent(plan_path=path_a, new_name="A2"), AppState(), ctx)
        path_a2 = PLANS_DIR / "A2.json"
        handle_duplicate_plan(
            DuplicatePlanIntent(plan_path=path_a2, new_name="A2 Kopie", overwrite=False), AppState(), ctx
        )
        path_a2_copy = PLANS_DIR / "A2 Kopie.json"
        handle_delete_plan(DeletePlanIntent(plan_path=path_b), AppState(), ctx)
        return path_a, path_a2, path_a2_copy, path_b

    def test_mixed_kind_undo_order_is_lifo(self):
        ctx = make_ctx({PLANS_DIR / "A.json": make_plan(name="A"), PLANS_DIR / "B.json": make_plan(name="B")})
        path_a, path_a2, path_a2_copy, path_b = self._perform_rename_duplicate_delete(ctx)

        first = handle_undo(UndoIntent(), AppState(), ctx)
        assert first.status_message == "Löschen rückgängig gemacht"
        assert path_b in ctx.plan_repository._plans

        second = handle_undo(UndoIntent(), AppState(), ctx)
        assert second.status_message == "Duplizieren rückgängig gemacht"
        assert path_a2_copy not in ctx.plan_repository._plans

        third = handle_undo(UndoIntent(), AppState(), ctx)
        assert third.status_message == "Umbenennen rückgängig gemacht"
        assert path_a in ctx.plan_repository._plans
        assert path_a2 not in ctx.plan_repository._plans

        assert ctx.list_history.peek_undo() is None

    def test_mixed_kind_redo_restores_identical_end_state(self):
        ctx = make_ctx({PLANS_DIR / "A.json": make_plan(name="A"), PLANS_DIR / "B.json": make_plan(name="B")})
        path_a, path_a2, path_a2_copy, path_b = self._perform_rename_duplicate_delete(ctx)
        original_copy_plan_id = ctx.plan_repository._plans[path_a2_copy].plan_id

        for _ in range(3):
            handle_undo(UndoIntent(), AppState(), ctx)
        for _ in range(3):
            handle_redo(RedoIntent(), AppState(), ctx)

        assert path_b not in ctx.plan_repository._plans
        assert path_a not in ctx.plan_repository._plans
        assert path_a2 in ctx.plan_repository._plans
        assert path_a2_copy in ctx.plan_repository._plans
        assert ctx.plan_repository._plans[path_a2_copy].plan_id == original_copy_plan_id
        assert ctx.list_history.peek_redo() is None


# ---------------------------------------------------------------------------
# Regressionstest: List-History und Raster-History bleiben getrennte Systeme
# ---------------------------------------------------------------------------

class TestListVsGridHistorySeparation:
    def test_undo_with_open_plan_uses_grid_history_not_list_history(self):
        plan = make_plan()
        path = PLANS_DIR / "test.json"
        ctx = make_ctx({path: plan})
        opened = handle_open_plan(OpenPlanIntent(plan_path=path), AppState(), ctx)
        edited = handle_create_student(CreateStudentIntent(x=1, y=0), opened, ctx)

        other_path = PLANS_DIR / "other.json"
        ctx.plan_repository._plans[other_path] = make_plan(name="Other")
        handle_delete_plan(DeletePlanIntent(plan_path=other_path), AppState(), ctx)
        assert ctx.list_history.peek_undo() is not None

        result = handle_undo(UndoIntent(), edited, ctx)

        assert result.current_plan.student_at(1, 0) is None
        assert ctx.list_history.peek_undo() is not None
        assert other_path not in ctx.plan_repository._plans

    def test_undo_without_open_plan_uses_list_history_not_grid_history(self):
        plan = make_plan()
        path = PLANS_DIR / "test.json"
        ctx = make_ctx({path: plan})
        opened = handle_open_plan(OpenPlanIntent(plan_path=path), AppState(), ctx)
        edited = handle_create_student(CreateStudentIntent(x=1, y=0), opened, ctx)
        left = handle_clear_selection(ClearSelectionIntent(), edited, ctx)
        assert ctx.history.plan_path == path

        other_path = PLANS_DIR / "other.json"
        ctx.plan_repository._plans[other_path] = make_plan(name="Other")
        handle_delete_plan(DeletePlanIntent(plan_path=other_path), left, ctx)

        result = handle_undo(UndoIntent(), left, ctx)

        assert other_path in ctx.plan_repository._plans
        assert result.status_message == "Löschen rückgängig gemacht"
        reopened = handle_open_plan(OpenPlanIntent(plan_path=path), left, ctx)
        assert reopened.can_undo is True

    def test_undo_in_list_mode_with_empty_list_history_is_clean_noop(self):
        ctx = make_ctx()
        state = AppState()

        result = handle_undo(UndoIntent(), state, ctx)

        assert result.status_message == "Nichts rückgängig zu machen"
        assert result.current_plan is None


# ---------------------------------------------------------------------------
# Handler-Isolation: Student-Handler
# ---------------------------------------------------------------------------

class TestHandleStudentHandlers:
    def test_create_student_adds_student_to_plan(self):
        plan = make_plan()
        path = PLANS_DIR / "test.json"
        ctx = make_ctx({path: plan})
        state = make_state_with_plan(plan, path)

        result = handle_create_student(CreateStudentIntent(x=2, y=1), state, ctx)

        assert result.current_plan.student_at(2, 1) is not None

    def test_create_student_sets_name_edit_mode(self):
        plan = make_plan()
        path = PLANS_DIR / "test.json"
        ctx = make_ctx({path: plan})
        state = make_state_with_plan(plan, path)

        result = handle_create_student(CreateStudentIntent(x=2, y=1), state, ctx)

        assert result.interaction_mode == InteractionMode.NAME_EDIT

    def test_create_student_no_effect_without_plan(self):
        ctx = make_ctx()
        state = AppState()

        result = handle_create_student(CreateStudentIntent(x=1, y=0), state, ctx)

        assert result is state

    def test_delete_student_removes_from_plan(self):
        student = make_student(x=1, y=0)
        plan = make_plan(students=[student])
        path = PLANS_DIR / "test.json"
        ctx = make_ctx({path: plan})
        state = make_state_with_plan(plan, path)

        result = handle_delete_students(DeleteStudentsIntent(student_ids=(student.student_id,)), state, ctx)

        assert result.current_plan.student_by_id(student.student_id) is None

    def test_rename_student_updates_names(self):
        student = make_student(first_name="", last_name="")
        plan = make_plan(students=[student])
        path = PLANS_DIR / "test.json"
        ctx = make_ctx({path: plan})
        state = make_state_with_plan(plan, path)

        result = handle_rename_student(
            RenameStudentIntent(student_id=student.student_id, first_name="Max", last_name="Muster"),
            state,
            ctx,
        )

        s = result.current_plan.student_by_id(student.student_id)
        assert s.first_name == "Max"
        assert s.last_name == "Muster"

    def test_rename_student_sets_grid_mode(self):
        student = make_student()
        plan = make_plan(students=[student])
        path = PLANS_DIR / "test.json"
        ctx = make_ctx({path: plan})
        state = AppState(
            current_plan=plan,
            active_course=COURSE,
            current_plan_path=path,
            interaction_mode=InteractionMode.NAME_EDIT,
        )

        result = handle_rename_student(
            RenameStudentIntent(student_id=student.student_id, first_name="X", last_name="Y"),
            state,
            ctx,
        )

        assert result.interaction_mode == InteractionMode.GRID


# ---------------------------------------------------------------------------
# Handler-Isolation: Nickname-Handler
# ---------------------------------------------------------------------------

class TestHandleNicknameHandler:
    def test_set_nickname_updates_student(self):
        student = make_student(first_name="Alexander")
        plan = make_plan(students=[student])
        path = PLANS_DIR / "test.json"
        ctx = make_ctx({path: plan})
        state = make_state_with_plan(plan, path)

        result = handle_set_nickname(
            SetNicknameIntent(student_id=student.student_id, nickname="Alex"),
            state,
            ctx,
        )

        s = result.current_plan.student_by_id(student.student_id)
        assert s.nickname == "Alex"
        assert s.first_name == "Alex"

    def test_set_nickname_without_plan_is_noop(self):
        ctx = make_ctx()
        state = AppState()

        result = handle_set_nickname(
            SetNicknameIntent(student_id=StudentId.new(), nickname="X"),
            state,
            ctx,
        )

        assert result is state


# ---------------------------------------------------------------------------
# Handler-Isolation: Clipboard-Handler (T4 — Copy/Cut/Paste)
# ---------------------------------------------------------------------------

class TestHandleClipboardHandlers:
    def test_copy_selection_fills_clipboard_without_changing_plan(self):
        student = make_student(x=1, y=0)
        plan = make_plan(students=[student])
        path = PLANS_DIR / "test.json"
        ctx = make_ctx({path: plan})
        state = make_state_with_plan(plan, path)

        result = handle_copy_selection(CopySelectionIntent(cells=((1, 0),)), state, ctx)

        assert result.current_plan is plan
        assert ctx.clipboard.has_content() is True
        assert "1" in result.status_message

    def test_copy_selection_without_plan_is_noop(self):
        ctx = make_ctx()
        state = AppState()

        result = handle_copy_selection(CopySelectionIntent(cells=((1, 0),)), state, ctx)

        assert result is state
        assert ctx.clipboard.has_content() is False

    def test_cut_selection_does_not_remove_student_yet(self):
        student = make_student(x=1, y=0)
        plan = make_plan(students=[student])
        path = PLANS_DIR / "test.json"
        ctx = make_ctx({path: plan})
        state = make_state_with_plan(plan, path)

        result = handle_cut_selection(CutSelectionIntent(cells=((1, 0),)), state, ctx)

        assert result.current_plan.student_by_id(student.student_id) is not None
        assert ctx.clipboard.has_content() is True

    def test_paste_after_cut_moves_student_and_saves(self):
        student = make_student(x=1, y=0)
        plan = make_plan(students=[student])
        path = PLANS_DIR / "test.json"
        ctx = make_ctx({path: plan})
        state = make_state_with_plan(plan, path)
        state = handle_cut_selection(CutSelectionIntent(cells=((1, 0),)), state, ctx)

        result = handle_paste_selection(PasteSelectionIntent(target_x=3, target_y=0), state, ctx)

        assert result.current_plan.student_at(1, 0) is None
        moved = result.current_plan.student_at(3, 0)
        assert moved is not None
        assert moved.student_id == student.student_id
        assert ctx.plan_repository.load_plan(path).student_at(3, 0) is not None

    def test_paste_after_copy_creates_new_id(self):
        student = make_student(x=1, y=0)
        plan = make_plan(students=[student])
        path = PLANS_DIR / "test.json"
        ctx = make_ctx({path: plan})
        state = make_state_with_plan(plan, path)
        state = handle_copy_selection(CopySelectionIntent(cells=((1, 0),)), state, ctx)

        result = handle_paste_selection(PasteSelectionIntent(target_x=3, target_y=0), state, ctx)

        clone = result.current_plan.student_at(3, 0)
        assert clone is not None
        assert clone.student_id != student.student_id
        assert result.current_plan.student_at(1, 0) is not None

    def test_paste_with_empty_clipboard_returns_status_message(self):
        plan = make_plan()
        path = PLANS_DIR / "test.json"
        ctx = make_ctx({path: plan})
        state = make_state_with_plan(plan, path)

        result = handle_paste_selection(PasteSelectionIntent(target_x=1, target_y=0), state, ctx)

        assert result.current_plan is plan
        assert result.status_message != ""

    def test_paste_blocked_by_teacher_seat_reports_status_without_saving(self):
        student = make_student(x=1, y=0)
        plan = make_plan(students=[student])
        path = PLANS_DIR / "test.json"
        ctx = make_ctx({path: plan})
        state = make_state_with_plan(plan, path)
        state = handle_copy_selection(CopySelectionIntent(cells=((1, 0),)), state, ctx)

        result = handle_paste_selection(PasteSelectionIntent(target_x=0, target_y=0), state, ctx)

        assert result.current_plan is plan
        assert "Lehrertisch" in result.status_message


# ---------------------------------------------------------------------------
# Handler-Isolation: Noten-Handler (T6 — Notenspalte löschen)
# ---------------------------------------------------------------------------

class TestHandleGradeColumnHandlers:
    def test_add_grade_column_appends_column(self):
        plan = make_plan()
        path = PLANS_DIR / "test.json"
        ctx = make_ctx({path: plan})
        state = make_state_with_plan(plan, path)

        result = handle_add_grade_column(
            AddGradeColumnIntent(category="schriftlich", title="Mathearbeit 1"), state, ctx
        )

        assert len(result.current_plan.documentation_of(COURSE).grade_columns) == 1
        assert result.current_plan.documentation_of(COURSE).grade_columns[0].title == "Mathearbeit 1"

    def test_delete_grade_column_removes_column(self):
        plan = make_plan()
        path = PLANS_DIR / "test.json"
        ctx = make_ctx({path: plan})
        state = make_state_with_plan(plan, path)
        state = handle_add_grade_column(
            AddGradeColumnIntent(category="schriftlich", title="Mathearbeit 1"), state, ctx
        )
        column_id = state.current_plan.documentation_of(COURSE).grade_columns[0].column_id

        result = handle_delete_grade_column(DeleteGradeColumnIntent(column_id=column_id), state, ctx)

        assert result.current_plan.documentation_of(COURSE).grade_columns == []

    def test_delete_grade_column_purges_recorded_grades_from_sessions(self):
        student = make_student(x=1, y=0)
        plan = make_plan(students=[student])
        path = PLANS_DIR / "test.json"
        ctx = make_ctx({path: plan})
        state = make_state_with_plan(plan, path)
        state = handle_add_grade_column(
            AddGradeColumnIntent(category="schriftlich", title="Mathearbeit 1"), state, ctx
        )
        column_id = state.current_plan.documentation_of(COURSE).grade_columns[0].column_id
        state.current_plan.documentation_of(COURSE).set_grade(student.student_id, column_id, 2.0)

        result = handle_delete_grade_column(DeleteGradeColumnIntent(column_id=column_id), state, ctx)

        assert result.current_plan.documentation_of(COURSE).grade_of(student.student_id, column_id) is None

    def test_delete_grade_column_clears_selected_column_in_state(self):
        plan = make_plan()
        path = PLANS_DIR / "test.json"
        ctx = make_ctx({path: plan})
        state = make_state_with_plan(plan, path)
        state = handle_add_grade_column(
            AddGradeColumnIntent(category="schriftlich", title="Mathearbeit 1"), state, ctx
        )
        column_id = state.current_plan.documentation_of(COURSE).grade_columns[0].column_id
        state = dataclasses.replace(state, doc_selected_column_id=column_id)

        result = handle_delete_grade_column(DeleteGradeColumnIntent(column_id=column_id), state, ctx)

        assert result.doc_selected_column_id is None

    def test_delete_grade_column_without_plan_is_noop(self):
        ctx = make_ctx()
        state = AppState()

        result = handle_delete_grade_column(DeleteGradeColumnIntent(column_id="missing"), state, ctx)

        assert result is state


class TestHandleGradeScale:
    def _state_with_grade(self, grade):
        student = make_student(x=1, y=0)
        plan = make_plan(students=[student])
        path = PLANS_DIR / "test.json"
        ctx = make_ctx({path: plan})
        state = handle_open_plan(OpenPlanIntent(plan_path=path, course=COURSE), AppState(), ctx)
        state = handle_add_grade_column(
            AddGradeColumnIntent(category="schriftlich", title="Arbeit 1"), state, ctx
        )
        column_id = state.current_plan.documentation_of(COURSE).grade_columns[0].column_id
        state = handle_record_grade(
            RecordGradeIntent(student_id=student.student_id, column_id=column_id, grade=grade),
            state,
            ctx,
        )
        return state, ctx, student.student_id, column_id

    @staticmethod
    def _grade(state, sid, column_id):
        return state.current_plan.documentation_of(COURSE).grade_of(sid, column_id)

    def test_set_grade_scale_converts_and_is_undoable(self):
        state, ctx, sid, col = self._state_with_grade(3.15)

        switched = handle_set_grade_scale(SetGradeScaleIntent(scale_id=SCALE_POINTS_0_15), state, ctx)
        assert switched.current_plan.documentation_of(COURSE).grade_scale == SCALE_POINTS_0_15
        assert self._grade(switched, sid, col) == 7.5

        undone = handle_undo(UndoIntent(), switched, ctx)
        assert undone.current_plan.documentation_of(COURSE).grade_scale == SCALE_SCHOOL_1_6
        assert self._grade(undone, sid, col) == 3.15

    def test_zero_points_is_stored_and_none_deletes(self):
        state, ctx, sid, col = self._state_with_grade(6.0)
        state = handle_set_grade_scale(SetGradeScaleIntent(scale_id=SCALE_POINTS_0_15), state, ctx)
        assert self._grade(state, sid, col) == 0.0

        deleted = handle_record_grade(
            RecordGradeIntent(student_id=sid, column_id=col, grade=None), state, ctx
        )
        assert self._grade(deleted, sid, col) is None


# ---------------------------------------------------------------------------
# Handler-Isolation: Custom-Symbol-Handler
# ---------------------------------------------------------------------------

class TestHandleCustomSymbolHandlers:
    def test_add_custom_symbol_appends_entry(self):
        plan = make_plan()
        path = PLANS_DIR / "test.json"
        ctx = make_ctx({path: plan})
        state = make_state_with_plan(plan, path)

        result = handle_add_custom_symbol(
            AddCustomSymbolIntent(glyph="☕", meaning="Kaffee vergessen", shortcut="K"), state, ctx
        )

        assert len(result.current_plan.custom_symbols) == 1
        symbol = next(iter(result.current_plan.custom_symbols.values()))
        assert symbol.meaning == "Kaffee vergessen"
        assert symbol.shortcut == "K"

    def test_add_custom_symbol_without_plan_is_noop(self):
        ctx = make_ctx()
        state = AppState()

        result = handle_add_custom_symbol(
            AddCustomSymbolIntent(glyph="☕", meaning="X", shortcut="K"), state, ctx
        )

        assert result is state

    def test_update_custom_symbol_changes_fields(self):
        plan = make_plan()
        path = PLANS_DIR / "test.json"
        ctx = make_ctx({path: plan})
        state = make_state_with_plan(plan, path)
        state = handle_add_custom_symbol(
            AddCustomSymbolIntent(glyph="☕", meaning="Kaffee vergessen", shortcut="K"), state, ctx
        )
        symbol_id = next(iter(state.current_plan.custom_symbols))

        result = handle_update_custom_symbol(
            UpdateCustomSymbolIntent(symbol_id=symbol_id, glyph="🍪", meaning="Keks vergessen", shortcut="L"),
            state,
            ctx,
        )

        symbol = result.current_plan.custom_symbols[symbol_id]
        assert symbol.glyph == "🍪"
        assert symbol.meaning == "Keks vergessen"
        assert symbol.shortcut == "L"

    def test_update_custom_symbol_without_plan_is_noop(self):
        ctx = make_ctx()
        state = AppState()

        result = handle_update_custom_symbol(
            UpdateCustomSymbolIntent(symbol_id="missing", glyph="☕", meaning="X", shortcut="K"),
            state,
            ctx,
        )

        assert result is state

    def test_delete_custom_symbol_removes_entry_but_keeps_history(self):
        student = make_student(x=1, y=0)
        plan = make_plan(students=[student])
        path = PLANS_DIR / "test.json"
        ctx = make_ctx({path: plan})
        state = make_state_with_plan(plan, path)
        state = handle_add_custom_symbol(
            AddCustomSymbolIntent(glyph="☕", meaning="Kaffee vergessen", shortcut="K"), state, ctx
        )
        symbol_id = next(iter(state.current_plan.custom_symbols))
        state.current_plan.documentation_of(COURSE).sessions.append(
            Session(date="2025-09-01", entries={student.student_id: SessionEntry(symbols={symbol_id: 1})})
        )

        result = handle_delete_custom_symbol(DeleteCustomSymbolIntent(symbol_id=symbol_id), state, ctx)

        assert symbol_id not in result.current_plan.custom_symbols
        session = result.current_plan.documentation_of(COURSE).session_for_date("2025-09-01")
        assert session.entry_for(student.student_id).symbols[symbol_id] == 1

    def test_delete_custom_symbol_without_plan_is_noop(self):
        ctx = make_ctx()
        state = AppState()

        result = handle_delete_custom_symbol(DeleteCustomSymbolIntent(symbol_id="missing"), state, ctx)

        assert result is state


# ---------------------------------------------------------------------------
# Handler-Isolation: Notiz-Handler
# ---------------------------------------------------------------------------

class TestHandleNoteHandlers:
    def test_set_notes_updates_student(self):
        student = make_student()
        plan = make_plan(students=[student])
        path = PLANS_DIR / "test.json"
        ctx = make_ctx({path: plan})
        state = make_state_with_plan(plan, path)

        result = handle_set_notes(
            SetNotesIntent(student_id=student.student_id, notes=["Zeitzuschlag 25 %"]),
            state,
            ctx,
        )

        s = result.current_plan.student_by_id(student.student_id)
        assert s.diagnostic.notes == ["Zeitzuschlag 25 %"]

    def test_set_notes_without_plan_is_noop(self):
        ctx = make_ctx()
        state = AppState()

        result = handle_set_notes(
            SetNotesIntent(student_id=StudentId.new(), notes=["X"]),
            state,
            ctx,
        )

        assert result is state


# ---------------------------------------------------------------------------
# Handler-Isolation: Snapshot-Handler
# ---------------------------------------------------------------------------

class TestHandleSnapshotHandlers:
    def test_create_snapshot_adds_to_plan_and_saves(self):
        student = make_student()
        plan = make_plan(students=[student])
        path = PLANS_DIR / "test.json"
        ctx = make_ctx({path: plan})
        state = make_state_with_plan(plan, path)

        result = handle_create_snapshot(CreateSnapshotIntent(name="Montag"), state, ctx)

        assert len(result.current_plan.snapshots) == 1
        assert result.current_plan.snapshots[0].name == "Montag"

    def test_create_snapshot_blocked_on_full_match_sets_status_no_save(self):
        student = make_student()
        plan = make_plan(students=[student])
        existing = make_snapshot(seats={student.student_id: student.seat})
        plan.snapshots = [existing]
        path = PLANS_DIR / "test.json"
        ctx = make_ctx({path: plan})
        state = make_state_with_plan(plan, path)

        result = handle_create_snapshot(CreateSnapshotIntent(name="Duplikat"), state, ctx)

        assert len(result.current_plan.snapshots) == 1
        assert result.status_message != ""
        assert result.can_undo is False

    def test_restore_snapshot_moves_students_and_saves(self):
        student = make_student(x=1, y=0)
        moved_seat = Seat(x=5, y=5)
        snapshot = make_snapshot(seats={student.student_id: moved_seat})
        plan = make_plan(students=[student])
        plan.snapshots = [snapshot]
        path = PLANS_DIR / "test.json"
        ctx = make_ctx({path: plan})
        state = make_state_with_plan(plan, path)

        result = handle_restore_snapshot(RestoreSnapshotIntent(snapshot_id=snapshot.snapshot_id), state, ctx)

        assert result.current_plan.student_by_id(student.student_id).seat == moved_seat

    def test_restore_snapshot_unknown_id_is_noop(self):
        student = make_student()
        plan = make_plan(students=[student])
        path = PLANS_DIR / "test.json"
        ctx = make_ctx({path: plan})
        state = make_state_with_plan(plan, path)

        result = handle_restore_snapshot(RestoreSnapshotIntent(snapshot_id="unknown"), state, ctx)

        assert result is state

    def test_delete_snapshot_removes_from_plan(self):
        student = make_student()
        plan = make_plan(students=[student])
        snapshot = make_snapshot()
        plan.snapshots = [snapshot]
        path = PLANS_DIR / "test.json"
        ctx = make_ctx({path: plan})
        state = make_state_with_plan(plan, path)

        result = handle_delete_snapshot(DeleteSnapshotIntent(snapshot_id=snapshot.snapshot_id), state, ctx)

        assert result.current_plan.snapshots == []

    def test_rename_snapshot_updates_name(self):
        student = make_student()
        plan = make_plan(students=[student])
        snapshot = make_snapshot(name="Alt")
        plan.snapshots = [snapshot]
        path = PLANS_DIR / "test.json"
        ctx = make_ctx({path: plan})
        state = make_state_with_plan(plan, path)

        result = handle_rename_snapshot(RenameSnapshotIntent(snapshot_id=snapshot.snapshot_id, new_name="Neu"), state, ctx)

        assert result.current_plan.snapshot_by_id(snapshot.snapshot_id).name == "Neu"


# ---------------------------------------------------------------------------
# Handler-Isolation: Participation-Handler
# ---------------------------------------------------------------------------

class TestHandleParticipationHandlers:
    def test_set_participation_rating_updates_plan(self):
        student = make_student()
        plan = make_plan(students=[student])
        path = PLANS_DIR / "test.json"
        ctx = make_ctx({path: plan})
        state = make_state_with_plan(plan, path)

        result = handle_set_participation_rating(
            SetParticipationRatingIntent(student_id=student.student_id, date="2025-09-01", rating="+"),
            state,
            ctx,
        )

        entry = result.current_plan.documentation_of(COURSE).session_for_date("2025-09-01").entries[student.student_id]
        assert entry.participation == "+"

    def test_without_plan_is_noop(self):
        ctx = make_ctx()
        state = AppState()

        result = handle_set_participation_rating(
            SetParticipationRatingIntent(student_id=StudentId.new(), date="2025-09-01", rating="+"),
            state,
            ctx,
        )

        assert result is state

    def test_single_dispatch_creates_exactly_one_history_entry(self):
        """Ein Dispatch (ein Tastendruck) muss genau einen History-Eintrag erzeugen --
        die Atomaritaet kommt aus der Intent/Handler-Kette (ein _record_and_save()-
        Aufruf pro Dispatch), nicht aus der Feldmodellierung allein. Weisst direkt
        auf den internen History-Zustand nach (white-box), da PlanHistory keine
        oeffentliche Laengen-API bietet."""
        student = make_student()
        plan = make_plan(students=[student])
        path = PLANS_DIR / "test.json"
        ctx = make_ctx({path: plan})
        ctx.history.reset(plan, path)
        state = make_state_with_plan(plan, path)

        before = len(ctx.history._states)
        result = handle_set_participation_rating(
            SetParticipationRatingIntent(student_id=student.student_id, date="2025-09-01", rating="+"),
            state,
            ctx,
        )
        assert len(ctx.history._states) == before + 1

        entry = result.current_plan.documentation_of(COURSE).session_for_date("2025-09-01").entries[student.student_id]
        assert entry.participation == "+"

    def test_rating_change_from_plus_to_minus_is_one_dispatch_one_entry(self):
        """Ein Wechsel + -> - ist EIN fachlicher Vorgang (ein Tastendruck auf '-',
        waehrend '+' bereits aktiv ist) -- kein "erst loeschen, dann setzen" mit
        zwei sichtbaren Zwischenzustaenden. Der Usecase erledigt den Wechsel
        innerhalb eines einzigen Aufrufs, entsprechend genau ein Dispatch/ein
        History-Eintrag fuer den gesamten Wechsel."""
        student = make_student()
        plan = make_plan(students=[student])
        # Ausgangslage direkt gesetzt (nicht ueber einen vorherigen Dispatch),
        # damit dieser Test ausschliesslich den EINEN "+ -> -"-Dispatch misst.
        plan.documentation_of(COURSE).sessions.append(
            Session(date="2025-09-01", entries={student.student_id: SessionEntry(participation="+")})
        )
        path = PLANS_DIR / "test.json"
        ctx = make_ctx({path: plan})
        ctx.history.reset(plan, path)
        state = make_state_with_plan(plan, path)

        before = len(ctx.history._states)
        result = handle_set_participation_rating(
            SetParticipationRatingIntent(student_id=student.student_id, date="2025-09-01", rating="-"),
            state,
            ctx,
        )

        assert len(ctx.history._states) == before + 1
        entry = result.current_plan.documentation_of(COURSE).session_for_date("2025-09-01").entries[student.student_id]
        assert entry.participation == "-"


# ---------------------------------------------------------------------------
# Handler-Isolation: View/Settings-Handler
# ---------------------------------------------------------------------------

class TestHandleViewHandlers:
    def test_open_settings_loads_from_repository(self):
        ctx = make_ctx()
        ctx.settings_repository = FakeSettingsRepository({"canvas_radius": 12, "theme": "porcelain"})

        result = handle_open_settings(OpenSettingsIntent(), AppState(), ctx)

        assert result.settings.canvas_radius == 12
        assert result.settings.theme == "porcelain"

    def test_update_settings_persists_and_updates_state(self):
        ctx = make_ctx()
        new_settings = KartographSettings(canvas_radius=7)

        result = handle_update_settings(UpdateSettingsIntent(settings=new_settings), AppState(), ctx)

        assert result.settings.canvas_radius == 7
        assert ctx.settings_repository.load_settings()["canvas_radius"] == 7


# ---------------------------------------------------------------------------
# Handler-Isolation: Viewport-Handler (Zoom/Reset)
# ---------------------------------------------------------------------------

class TestHandleViewportHandlers:
    def test_zoom_in_increases_cell_size(self):
        ctx = make_ctx()
        state = AppState(cell_size=92)

        result = handle_zoom_in(ZoomInIntent(), state, ctx)

        assert result.cell_size == 100

    def test_zoom_in_clamps_at_max(self):
        ctx = make_ctx()
        state = AppState(cell_size=160)

        result = handle_zoom_in(ZoomInIntent(), state, ctx)

        assert result.cell_size == 160

    def test_zoom_out_decreases_cell_size(self):
        ctx = make_ctx()
        state = AppState(cell_size=92)

        result = handle_zoom_out(ZoomOutIntent(), state, ctx)

        assert result.cell_size == 84

    def test_zoom_out_clamps_at_min(self):
        ctx = make_ctx()
        state = AppState(cell_size=44)

        result = handle_zoom_out(ZoomOutIntent(), state, ctx)

        assert result.cell_size == 44

    def test_reset_view_restores_default_cell_size(self):
        ctx = make_ctx()
        state = AppState(cell_size=160)

        result = handle_reset_view(ResetViewIntent(), state, ctx)

        assert result.cell_size == 92


# ---------------------------------------------------------------------------
# Handler-Isolation: Session-Handler (Datum anlegen/navigieren)
# ---------------------------------------------------------------------------

class TestHandleSessionHandlers:
    def test_add_session_creates_session_for_date(self):
        plan = make_plan()
        path = PLANS_DIR / "test.json"
        ctx = make_ctx({path: plan})
        state = make_state_with_plan(plan, path)

        result = handle_add_session(AddSessionIntent(date="2025-09-01"), state, ctx)

        assert result.current_plan.documentation_of(COURSE).session_for_date("2025-09-01") is not None
        assert result.doc_selected_date == "2025-09-01"

    def test_add_session_without_plan_is_noop(self):
        ctx = make_ctx()
        state = AppState()

        result = handle_add_session(AddSessionIntent(date="2025-09-01"), state, ctx)

        assert result is state

    def test_navigate_session_next_moves_to_later_date(self):
        plan = make_plan()
        plan.documentation_of(COURSE).sessions = [Session(date="2025-09-01"), Session(date="2025-09-03")]
        ctx = make_ctx()
        state = make_state_with_plan(plan)
        state = dataclasses.replace(state, doc_selected_date="2025-09-01")

        result = handle_navigate_session(NavigateSessionIntent(direction="next"), state, ctx)

        assert result.doc_selected_date == "2025-09-03"

    def test_navigate_session_prev_moves_to_earlier_date(self):
        plan = make_plan()
        plan.documentation_of(COURSE).sessions = [Session(date="2025-09-01"), Session(date="2025-09-03")]
        ctx = make_ctx()
        state = make_state_with_plan(plan)
        state = dataclasses.replace(state, doc_selected_date="2025-09-03")

        result = handle_navigate_session(NavigateSessionIntent(direction="prev"), state, ctx)

        assert result.doc_selected_date == "2025-09-01"

    def test_navigate_session_includes_virtual_today_date(self):
        """Heute ist immer navigierbar, auch ohne gespeicherte Session (s. GUI-_doc_dates)."""
        plan = make_plan()
        plan.documentation_of(COURSE).sessions = [Session(date="2025-09-01"), Session(date="2025-09-03")]
        ctx = make_ctx()
        state = make_state_with_plan(plan)
        state = dataclasses.replace(state, doc_selected_date="2025-09-03")

        result = handle_navigate_session(NavigateSessionIntent(direction="next"), state, ctx)

        today = date.today().isoformat()
        expected = "2025-09-03" if today <= "2025-09-03" else today
        assert result.doc_selected_date == expected

    def test_navigate_session_without_plan_is_noop(self):
        ctx = make_ctx()
        state = AppState()

        result = handle_navigate_session(NavigateSessionIntent(direction="next"), state, ctx)

        assert result is state

    def test_go_to_today_sets_todays_date(self):
        plan = make_plan()
        ctx = make_ctx()
        state = make_state_with_plan(plan)

        result = handle_go_to_today(GoToTodayIntent(), state, ctx)

        assert result.doc_selected_date == date.today().isoformat()


# ---------------------------------------------------------------------------
# Handler-Isolation: Navigation-Handler
# ---------------------------------------------------------------------------

class TestHandleNavigationHandlers:
    def test_select_cell_updates_selection(self):
        ctx = make_ctx()
        state = AppState()

        result = handle_select_cell(SelectCellIntent(x=3, y=2), state, ctx)

        assert result.selection.anchor_x == 3
        assert result.selection.anchor_y == 2

    def test_select_cell_sets_grid_mode(self):
        ctx = make_ctx()
        result = handle_select_cell(SelectCellIntent(x=1, y=1), AppState(), ctx)
        assert result.interaction_mode == InteractionMode.GRID

    def test_move_selection_shifts_focus(self):
        ctx = make_ctx()
        state = AppState(selection=RectSelection(2, 3))

        result = handle_move_selection(MoveSelectionIntent(dx=1, dy=-1), state, ctx)

        assert result.selection.focus_x == 3
        assert result.selection.focus_y == 2

    def test_clear_selection_sets_list_mode(self):
        ctx = make_ctx()
        state = AppState(interaction_mode=InteractionMode.GRID)

        result = handle_clear_selection(ClearSelectionIntent(), state, ctx)

        assert result.interaction_mode == InteractionMode.LIST


# ---------------------------------------------------------------------------
# Handler-Isolation: Undo/Redo
# ---------------------------------------------------------------------------

class TestHandleUndoRedo:
    def _state_after_change(self, ctx: HandlerContext) -> AppState:
        """Hilfsmethode: Erzeugt State mit einem Plan und einem History-Eintrag."""
        plan = make_plan()
        path = PLANS_DIR / "test.json"
        ctx.plan_repository.save_plan(plan, path)
        ctx.history.reset(plan, path)
        student = make_student(x=1, y=0)
        plan_v2 = make_plan(students=[student])
        ctx.history.record(plan_v2)
        return AppState(current_plan=plan_v2, current_plan_path=path, active_course=COURSE)

    def test_undo_restores_previous_plan(self):
        ctx = make_ctx()
        state = self._state_after_change(ctx)

        result = handle_undo(UndoIntent(), state, ctx)

        assert result.current_plan.student_at(1, 0) is None

    def test_undo_updates_can_undo_flag(self):
        ctx = make_ctx()
        state = self._state_after_change(ctx)

        result = handle_undo(UndoIntent(), state, ctx)

        assert result.can_undo is False

    def test_undo_enables_redo(self):
        ctx = make_ctx()
        state = self._state_after_change(ctx)

        result = handle_undo(UndoIntent(), state, ctx)

        assert result.can_redo is True

    def test_redo_reapplies_undone_change(self):
        ctx = make_ctx()
        state = self._state_after_change(ctx)
        after_undo = handle_undo(UndoIntent(), state, ctx)

        result = handle_redo(RedoIntent(), after_undo, ctx)

        assert result.current_plan.student_at(1, 0) is not None

    def test_undo_without_history_returns_message(self):
        ctx = make_ctx()
        plan = make_plan()
        path = PLANS_DIR / "test.json"
        ctx.history.reset(plan, path)
        ctx.plan_repository.save_plan(plan, path)
        state = AppState(current_plan=plan, current_plan_path=path, active_course=COURSE)

        result = handle_undo(UndoIntent(), state, ctx)

        assert result.status_message != ""

    def test_undo_without_plan_and_without_deleted_plan_reports_nothing_to_undo(self):
        """Ohne offenen Plan und ohne zuvor gelöschten Plan liefert Undo eine
        Statusmeldung statt (wie vor dem Lösch-Undo-Fix) den State stillschweigend
        unveraendert zurueckzugeben -- die Listenansicht kann so Feedback zeigen."""
        ctx = make_ctx()
        state = AppState()

        result = handle_undo(UndoIntent(), state, ctx)

        assert result.status_message == "Nichts rückgängig zu machen"
        assert result.current_plan is None


# ---------------------------------------------------------------------------
# Controller-Integration
# ---------------------------------------------------------------------------

class TestKartographAppController:
    def _make_controller(
        self,
        plans: dict | None = None,
    ) -> tuple[KartographAppController, list[AppState]]:
        received: list[AppState] = []
        ctrl = KartographAppController(
            plan_repository=FakePlanRepository(plans),
            settings_repository=FakeSettingsRepository(),
            default_plans_dir=PLANS_DIR,
            symbol_catalog_repository=JsonSymbolCatalogRepository(SYMBOLS_PATH, COMPETENCES_PATH),
            on_state_changed=received.append,
        )
        return ctrl, received

    # --- Initialzustand -------------------------------------------------------

    def test_initial_state_has_no_plan(self):
        ctrl, _ = self._make_controller()
        assert ctrl.state.current_plan is None

    def test_initial_interaction_mode_is_list(self):
        ctrl, _ = self._make_controller()
        assert ctrl.state.interaction_mode == InteractionMode.LIST

    # --- Alle Intent-Typen registriert ----------------------------------------

    def test_all_intents_from_package_are_registered(self):
        import kartograph.core.intents as pkg

        ctrl, _ = self._make_controller()
        registered = set(ctrl._registry.registered_types())

        for name in pkg.__all__:
            cls = getattr(pkg, name)
            if isinstance(cls, type) and issubclass(cls, pkg.Intent) and cls is not pkg.Intent:
                assert cls in registered, f"{name} ist nicht im Controller registriert"

    # --- dispatch → state + Callback ------------------------------------------

    def test_dispatch_open_plan_sets_current_plan(self):
        plan = make_plan(name="Klasse 6b")
        path = PLANS_DIR / "klasse6b.json"
        ctrl, _ = self._make_controller({path: plan})

        ctrl.dispatch(OpenPlanIntent(plan_path=path))

        assert ctrl.state.current_plan is plan

    def test_dispatch_open_plan_triggers_callback(self):
        plan = make_plan()
        path = PLANS_DIR / "test.json"
        ctrl, received = self._make_controller({path: plan})

        ctrl.dispatch(OpenPlanIntent(plan_path=path))

        assert len(received) == 1
        assert received[0].current_plan is plan

    def test_dispatch_unknown_intent_does_not_call_callback(self):
        from kartograph.core.intents.base import Intent
        from dataclasses import dataclass

        @dataclass(frozen=True)
        class UnknownIntent(Intent):
            pass

        ctrl, received = self._make_controller()

        ctrl.dispatch(UnknownIntent())

        assert received == []

    def test_dispatch_create_plan_sets_plan_in_state(self):
        ctrl, _ = self._make_controller()

        ctrl.dispatch(CreatePlanIntent(name="Neue Klasse"))

        assert ctrl.state.current_plan is not None
        assert ctrl.state.current_plan.meta.name == "Neue Klasse"

    def test_dispatch_create_student_after_open(self):
        plan = make_plan()
        path = PLANS_DIR / "test.json"
        ctrl, _ = self._make_controller({path: plan})
        ctrl.dispatch(OpenPlanIntent(plan_path=path))

        ctrl.dispatch(CreateStudentIntent(x=2, y=1))

        assert ctrl.state.current_plan.student_at(2, 1) is not None

    def test_dispatch_create_and_restore_snapshot_roundtrip(self):
        student = make_student(x=1, y=0)
        plan = make_plan(students=[student])
        path = PLANS_DIR / "test.json"
        ctrl, _ = self._make_controller({path: plan})
        ctrl.dispatch(OpenPlanIntent(plan_path=path))

        ctrl.dispatch(CreateSnapshotIntent(name="Montag"))
        assert len(ctrl.state.current_plan.snapshots) == 1
        snapshot_id = ctrl.state.current_plan.snapshots[0].snapshot_id

        ctrl.dispatch(MoveStudentIntent(student_id=student.student_id, new_x=7, new_y=7))
        assert ctrl.state.current_plan.student_by_id(student.student_id).seat.x == 7

        ctrl.dispatch(RestoreSnapshotIntent(snapshot_id=snapshot_id))
        assert ctrl.state.current_plan.student_by_id(student.student_id).seat.x == 1

    def test_dispatch_select_cell_updates_state(self):
        ctrl, _ = self._make_controller()

        ctrl.dispatch(SelectCellIntent(x=4, y=2))

        assert ctrl.state.selection.anchor_x == 4
        assert ctrl.state.selection.anchor_y == 2

    def test_dispatch_set_editor_surface_to_documentation(self):
        ctrl, _ = self._make_controller()

        ctrl.dispatch(SetEditorSurfaceIntent(surface="documentation"))

        assert ctrl.state.editor_surface == EditorSurface.DOCUMENTATION

    # --- Undo/Redo via Controller ---------------------------------------------

    def test_undo_redo_roundtrip_via_controller(self):
        plan = make_plan()
        path = PLANS_DIR / "test.json"
        ctrl, _ = self._make_controller({path: plan})
        ctrl.dispatch(OpenPlanIntent(plan_path=path))

        ctrl.dispatch(CreateStudentIntent(x=1, y=0))
        assert ctrl.state.current_plan.student_at(1, 0) is not None
        assert ctrl.state.can_undo is True

        ctrl.dispatch(UndoIntent())
        assert ctrl.state.current_plan.student_at(1, 0) is None
        assert ctrl.state.can_redo is True

        ctrl.dispatch(RedoIntent())
        assert ctrl.state.current_plan.student_at(1, 0) is not None

    # --- Callback-Fehlertoleranz ----------------------------------------------

    def test_callback_exception_does_not_crash_controller(self):
        plan = make_plan()
        path = PLANS_DIR / "test.json"

        def bad_callback(s: AppState) -> None:
            raise RuntimeError("GUI crashed")

        ctrl = KartographAppController(
            plan_repository=FakePlanRepository({path: plan}),
            settings_repository=FakeSettingsRepository(),
            default_plans_dir=PLANS_DIR,
            symbol_catalog_repository=JsonSymbolCatalogRepository(SYMBOLS_PATH, COMPETENCES_PATH),
            on_state_changed=bad_callback,
        )

        ctrl.dispatch(OpenPlanIntent(plan_path=path))  # darf nicht werfen

        assert ctrl.state.current_plan is plan
