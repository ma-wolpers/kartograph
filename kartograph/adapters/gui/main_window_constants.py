"""Modulkonstanten und -funktionen des Kartograph-Hauptfensters.

Enthält alle unveränderlichen Konfigurationswerte, Paletten, Intent-Mengen
sowie die Hilfsfunktionen zur Prozessidentität und zum Fenster-Icon, die
vor der Klassendefinition benötigt werden.
"""

from __future__ import annotations

import logging
import sys
from typing import Literal

from bw_gui.files import AssetRoot, FileServiceError

from kartograph.adapters.gui.docs_column_actions import ColumnAction
from kartograph.adapters.gui.ui_intents import UiIntent
from kartograph.core.domain.data_view_areas import DataArea
from kartograph.core.domain.custom_symbol_validation import SPACE_SHORTCUT  # noqa: F401 -- re-export für GUI-Mixins

MIN_WINDOW_WIDTH = 600
MIN_WINDOW_HEIGHT = 400
DEFAULT_CELL_SIZE = 92
DEFAULT_PERIODIC_BACKUP_INTERVAL_MS = 5 * 60 * 1000
DEFAULT_UI_WATCHDOG_INTERVAL_MS = 1000
UI_WATCHDOG_WARN_DRIFT_SECONDS = 2.5
MIN_SITZPLAN_POPUP_DELAY = 1
MAX_SITZPLAN_POPUP_DELAY = 30
# Nur eine Empfehlung im Einstellungsdialog, kein Hard-Cap (die harten Grenzen
# stehen in ``core/domain/settings.py``): laenger bedeutet ein groesseres
# Zeitfenster, in dem bei einem harten Absturz noch nicht gespeicherte
# Aenderungen verloren gehen koennten.
RECOMMENDED_MAX_SAVE_DELAY = 10.0
# Details-Panel: unten angedockt hoechstens dieser Anteil der Editorhoehe (mindestens
# DETAILS_BOTTOM_MIN_HEIGHT px), darueber scrollt es; Legenden brechen bei der
# Inhaltsbreite minus DETAILS_LEGEND_MARGIN um, nie schmaler als DETAILS_LEGEND_MIN_WRAP.
DETAILS_BOTTOM_MAX_SHARE = 0.4
DETAILS_BOTTOM_MIN_HEIGHT = 120
DETAILS_LEGEND_MARGIN = 32
DETAILS_LEGEND_MIN_WRAP = 200
# Abstand zwischen zwei Symbolen in der Symbol-Legende (px) -- "Leerzeile" zwischen
# den Eintraegen (Entscheidung der Nutzerin 2026-11-18); die Farblegende bleibt dicht.
DETAILS_SYMBOL_LEGEND_GAP = 8
LIST_ACTIVE = "list_active"
GRID_SELECTED = "grid_selected"
NAME_EDITING = "name_editing"
# SPACE_SHORTCUT: siehe Import oben -- welches Katalogsymbol (falls ueberhaupt
# eines) die Leertaste bedient, wird zur Laufzeit ueber
# SymbolView.symbol_for_shortcut(SPACE_SHORTCUT) aufgeloest (_mixin_edit.py), keine
# Hardcodierung eines konkreten Symbolnamens.

DeskDetailMode = Literal["desk_detail_revealed", "desk_detail_editing"]
DESK_DETAIL_REVEALED: DeskDetailMode = "desk_detail_revealed"
DESK_DETAIL_EDITING: DeskDetailMode = "desk_detail_editing"

COLOR_MARKER_PALETTE: list[tuple[str, str, str, str]] = [
    ("1", "gelb", "Gelb", "#f4d35e"),
    ("2", "orange", "Orange", "#ee964b"),
    ("3", "rot", "Rot", "#f95738"),
    ("4", "magenta", "Magenta", "#d81159"),
    ("5", "lila", "Lila", "#7b2cbf"),
    ("6", "marine", "Marine", "#1d3557"),
    ("7", "cyan", "Cyan", "#4cc9f0"),
    ("8", "tuerkis", "Türkis", "#2a9d8f"),
    ("9", "gruen", "Grün", "#6a994e"),
]

APP_USER_MODEL_ID = "Kartograph.Desktop"
"""Windows-Taskleisten-Kennung; neutral ohne persönliche Ordner- oder Cloud-Namen (Repo-Regel).

Eine Änderung trennt alte Taskleisten-Anheftungen vom Programm; sie müssen dann einmal neu angeheftet werden.
"""
ASSETS = AssetRoot(__file__, "../../../assets")
WINDOW_ICON_NAME = "kartograph.ico"
LOGGER = logging.getLogger("kartograph.ui")

GRID_ONLY_INTENTS = {
    UiIntent.DELETE_DESK,
    UiIntent.SET_TEACHER_DESK,
    UiIntent.ADD_SYMBOL,
    UiIntent.OPEN_TABLEGROUP_SETTINGS,
    UiIntent.GRID_SYMBOL_FILTER,
    UiIntent.MOVE_UP,
    UiIntent.MOVE_DOWN,
    UiIntent.MOVE_LEFT,
    UiIntent.MOVE_RIGHT,
    UiIntent.EXPAND_UP,
    UiIntent.EXPAND_DOWN,
    UiIntent.EXPAND_LEFT,
    UiIntent.EXPAND_RIGHT,
    UiIntent.ZOOM_IN,
    UiIntent.ZOOM_OUT,
    UiIntent.RESET_VIEW,
}

# Zwischenablage: wirkt im Raster (Schüler) und in der Datenansicht (Zelle), nie bei
# fokussiertem Textfeld -- dort kopiert das Feld selbst (_handle_intent). Wohin geleitet
# wird, entscheiden copy_selection/cut_selection/paste_selection.
CLIPBOARD_INTENTS = {
    UiIntent.COPY,
    UiIntent.CUT,
    UiIntent.PASTE,
}

# Einzige Zuordnung Datenansicht-Intent -> Bereich, in dem er wirkt: nur in der Datenansicht
# erlaubt und nur, solange sein Bereich eingeblendet ist (_handle_intent); die Toolbar liest
# die Bereiche ihrer Knöpfe ebenfalls hier ab. ``None`` = Bereich der ausgewählten Zelle
# (liegt immer in einem sichtbaren Bereich).
DOCS_INTENT_AREAS: dict[str, DataArea | None] = {
    UiIntent.DOCS_TODAY: DataArea.DOKU,
    UiIntent.DOCS_WEIGHTING: DataArea.NOTEN,
    UiIntent.DOCS_EDIT_CELL: None,
    UiIntent.DOCS_COLUMN_ADD: None,
    UiIntent.DOCS_COLUMN_RENAME: None,
    UiIntent.DOCS_COLUMN_DELETE: None,
    UiIntent.DOCS_COLUMN_GROUPS: None,
    UiIntent.DOCS_COLUMN_CSV: None,
}

# Einzige Zuordnung Spaltenaktions-Intent -> Aktion (Aktionsregister und Toolbar lesen hier).
DOCS_COLUMN_ACTIONS: dict[str, ColumnAction] = {
    UiIntent.DOCS_COLUMN_ADD: "add",
    UiIntent.DOCS_COLUMN_RENAME: "rename",
    UiIntent.DOCS_COLUMN_DELETE: "delete",
    UiIntent.DOCS_COLUMN_GROUPS: "groups",
    UiIntent.DOCS_COLUMN_CSV: "csv",
}


def _known_ui_intents() -> tuple[str, ...]:
    """Gibt alle deklarierten UiIntent-Stringwerte zurück."""
    values: list[str] = []
    for key, value in UiIntent.__dict__.items():
        if key.startswith("_"):
            continue
        if isinstance(value, str):
            values.append(value)
    return tuple(sorted(set(values)))


def configure_windows_process_identity() -> None:
    """Setzt die Windows AppUserModelID für korrekte Taskleisten-Zuordnung."""
    if not sys.platform.startswith("win"):
        return
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_USER_MODEL_ID)
    except Exception:
        return


def apply_window_icon(window) -> None:
    """Setzt das Fenster-Icon, sofern die Plattform und Datei vorhanden sind.

    Args:
        window: Das Tk-Root-Fenster.
    """
    if not sys.platform.startswith("win"):
        return
    try:
        icon_path = ASSETS.path_for_library(WINDOW_ICON_NAME)
    except FileServiceError:
        return
    try:
        window.iconbitmap(default=str(icon_path))
    except Exception:
        return
