"""Typisiertes Intent-System für Kartograph.

Alle UI-Aktionen werden als unveränderliche Dataclasses modelliert und
via ``KartographAppController.dispatch(intent)`` verarbeitet.
"""

from kartograph.core.intents.base import Intent

from kartograph.core.intents.note_intents import (
    AddNoteColumnIntent,
    DeleteNoteColumnIntent,
    RenameNoteColumnIntent,
    SetNotesIntent,
    SetNoteValueIntent,
)
from kartograph.core.intents.snapshot_intents import (
    CreateSnapshotIntent,
    DeleteSnapshotIntent,
    RenameSnapshotIntent,
    RestoreSnapshotIntent,
)
from kartograph.core.intents.plan_intents import (
    OpenPlanIntent,
    CreatePlanIntent,
    RenamePlanIntent,
    DeletePlanIntent,
    DuplicatePlanIntent,
    ArchivePlanIntent,
    RestorePlanIntent,
)
from kartograph.core.intents.student_intents import (
    CreateStudentIntent,
    MoveStudentIntent,
    RenameStudentIntent,
    DeleteStudentsIntent,
    SetPermanentlyAbsentIntent,
    SetTeacherSeatIntent,
)
from kartograph.core.intents.symbol_intents import (
    ToggleDiagnosticSymbolIntent,
    RecordDocumentationSymbolIntent,
)
from kartograph.core.intents.participation_intents import SetParticipationRatingIntent
from kartograph.core.intents.color_intents import AddFlagColumnIntent, DeleteFlagColumnIntent, SetPaletteMeaningIntent, ToggleColorIntent
from kartograph.core.intents.tablegroup_intents import ApplyTablegroupSettingsIntent
from kartograph.core.intents.catalog_intents import (
    AddCatalogSymbolIntent,
    AddCompetenceIntent,
    UpdateCatalogSymbolIntent,
    UpdateCompetenceIntent,
)
from kartograph.core.intents.custom_symbol_intents import (
    AddCustomSymbolIntent,
    DeleteCustomSymbolIntent,
    SetSymbolOverrideIntent,
    UpdateCustomSymbolIntent,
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
from kartograph.core.intents.session_intents import (
    AddSessionIntent,
    DeleteSessionIntent,
    RenameSessionIntent,
    NavigateSessionIntent,
    GoToTodayIntent,
    ClearDocEntryIntent,
    SetDocEntryIntent,
)
from kartograph.core.intents.navigation_intents import (
    SelectCellIntent,
    MoveSelectionIntent,
    ClearSelectionIntent,
)
from kartograph.core.intents.edit_intents import (
    UndoIntent,
    RedoIntent,
    CopySelectionIntent,
    CutSelectionIntent,
    PasteSelectionIntent,
)
from kartograph.core.intents.view_intents import (
    SetEditorSurfaceIntent,
    ToggleEditorSurfaceIntent,
    ZoomInIntent,
    ZoomOutIntent,
    ResetViewIntent,
    ExportCompletedIntent,
    OpenSettingsIntent,
    OpenTablegroupSettingsIntent,
    UpdateSettingsIntent,
)

__all__ = [
    "Intent",
    # Notizen
    "SetNotesIntent",
    "AddNoteColumnIntent",
    "DeleteNoteColumnIntent",
    "RenameNoteColumnIntent",
    "SetNoteValueIntent",
    # Snapshot
    "CreateSnapshotIntent",
    "DeleteSnapshotIntent",
    "RenameSnapshotIntent",
    "RestoreSnapshotIntent",
    # Plan
    "OpenPlanIntent",
    "CreatePlanIntent",
    "RenamePlanIntent",
    "DeletePlanIntent",
    "DuplicatePlanIntent",
    "ArchivePlanIntent",
    "RestorePlanIntent",
    # Student
    "CreateStudentIntent",
    "MoveStudentIntent",
    "RenameStudentIntent",
    "DeleteStudentsIntent",
    "SetPermanentlyAbsentIntent",
    "SetTeacherSeatIntent",
    # Symbol
    "ToggleDiagnosticSymbolIntent",
    "RecordDocumentationSymbolIntent",
    # Participation
    "SetParticipationRatingIntent",
    # Color
    "ToggleColorIntent",
    "AddFlagColumnIntent",
    "DeleteFlagColumnIntent",
    "SetPaletteMeaningIntent",
    "ApplyTablegroupSettingsIntent",
    "AddCustomSymbolIntent",
    "UpdateCustomSymbolIntent",
    "DeleteCustomSymbolIntent",
    "SetSymbolOverrideIntent",
    # Programmweiter Katalog
    "UpdateCatalogSymbolIntent",
    "AddCatalogSymbolIntent",
    "UpdateCompetenceIntent",
    "AddCompetenceIntent",
    # Grade
    "AddGradeColumnIntent",
    "DeleteGradeColumnIntent",
    "RenameGradeColumnIntent",
    "RecordGradeIntent",
    "ResolveGradeConflictsIntent",
    "SetGradeScaleIntent",
    "UpdateGradeWeightingIntent",
    # Abgaben
    "ApplyMissingSubmissionsIntent",
    "SetSubmissionStatusIntent",
    # Session
    "AddSessionIntent",
    "DeleteSessionIntent",
    "RenameSessionIntent",
    "NavigateSessionIntent",
    "GoToTodayIntent",
    "ClearDocEntryIntent",
    "SetDocEntryIntent",
    # Navigation
    "SelectCellIntent",
    "MoveSelectionIntent",
    "ClearSelectionIntent",
    # Edit
    "UndoIntent",
    "RedoIntent",
    "CopySelectionIntent",
    "CutSelectionIntent",
    "PasteSelectionIntent",
    # View
    "SetEditorSurfaceIntent",
    "ToggleEditorSurfaceIntent",
    "ZoomInIntent",
    "ZoomOutIntent",
    "ResetViewIntent",
    "ExportCompletedIntent",
    "OpenSettingsIntent",
    "OpenTablegroupSettingsIntent",
    "UpdateSettingsIntent",
]
