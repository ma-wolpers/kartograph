"""Echtes Kartograph-Hauptfenster in einem isolierten Workspace (Tests und Benchmarks).

Einzige Stelle, die ein vollständiges Hauptfenster ohne Zugriff auf echte
Nutzerdaten aufbaut: eigener ``APPDATA``-Ordner, nur die Standardsymbole,
leerer Plan-Ordner, ein vom Aufrufer übergebener (synthetischer) Plan. Tk-
Integrationstests und ``perf_bench_gui_nav`` nutzen dieselbe Funktion, damit
gemessen wird, was auch getestet wird.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Callable

from bw_gui.files import atomic_write_json, ensure_dir
from bw_gui.testing.tk_root import create_tk_root

from kartograph.adapters.gui.main_window import KartographMainWindow
from kartograph.core.domain.models_v4 import SeatingPlan
from kartograph.core.domain.register import GroupKind, LearningGroup
from kartograph.gui_module import build_window
from kartograph.infrastructure.repositories.plan_repository_factory import build_plan_repository
from kartograph.infrastructure.repositories.v4.json_plan_repository_v4 import JsonSeatingPlanRepositoryV4

def _raise(error: Exception) -> None:
    """Meldeweg für Tests und Benchmarks: jeder gemeldete Fehler bricht laut ab."""
    raise error


def isolated_plan_repository(workspace: Path) -> JsonSeatingPlanRepositoryV4:
    """Plan-Repository, dessen Sicherungen in *workspace* bleiben (nie im echten Datenordner).

    Args:
        workspace: Isolierter Workspace (Sicherungen unter ``appdata/Kartograph/backups``).

    Returns:
        Repository, das Sicherungsfehler als Ausnahme weiterreicht.
    """
    return build_plan_repository(
        workspace / "appdata" / "Kartograph" / "backups", on_backup_error=_raise, on_names_not_transferred=_raise
    )


def store_plan(workspace: Path, plan: SeatingPlan, plan_path: Path) -> None:
    """Speichert *plan* samt seiner Lerngruppe, die wie die Datei heißt.

    Args:
        workspace: Isolierter Workspace.
        plan: Synthetischer Plan; ohne Lerngruppe entsteht eine Datei im alten Format.
        plan_path: Zieldatei im Planordner des Workspace.
    """
    group = LearningGroup(plan.group_id, plan_path.stem, GroupKind.CLASS) if plan.group_id else None
    isolated_plan_repository(workspace).recreate_plan(plan, plan_path, group)


def open_isolated_window(workspace: Path, plan, *, course_planner=None) -> tuple[KartographMainWindow, Callable[[], None]]:
    """Baut ein echtes Hauptfenster in *workspace* und öffnet *plan* mit seinem ersten Kurs.


    Args:
        workspace: Leeres, existierendes Verzeichnis.
        plan: Synthetischer Plan (erfundene Namen).
        course_planner: Andockstelle zum Kursplaner wie im Schulpilot (``CoursePlannerLink``), sonst keine.

    Returns:
        ``(Hauptfenster, close)``; ``close()`` zerstört die Tk-Wurzel und stellt
        die vorige ``APPDATA``-Umgebungsvariable wieder her.
    """
    previous_appdata = os.environ.get("APPDATA")
    os.environ["APPDATA"] = str(workspace / "appdata")
    plans_dir = ensure_dir(workspace / "plans")
    atomic_write_json(workspace / "config" / "kartograph_settings.json", {"plans_dir": str(plans_dir)})
    plan_path = plans_dir / "synthetisch.json"
    store_plan(workspace, plan, plan_path)

    app = _create_window_with_retry(workspace, course_planner=course_planner)
    app.tk_root.update()
    app.open_plan(plan_path, plan.course_books[0].course if plan.course_books else None)
    app.tk_root.update()

    def close() -> None:
        app.tk_root.destroy()
        if previous_appdata is None:
            os.environ.pop("APPDATA", None)
        else:
            os.environ["APPDATA"] = previous_appdata

    return app, close


def _create_window_with_retry(workspace: Path, attempts: int = 3, *, course_planner=None) -> KartographMainWindow:
    """Baut das Hauptfenster; wiederholt nur bei der bekannten Tcl-Init-Race unter Windows.

    Mehrere nacheinander erzeugte Tk-Interpreter in einem Prozess scheitern auf
    diesem Windows-Setup sporadisch beim Lesen der Tcl-Bibliotheksdateien -- kein
    Fehler im getesteten Code. Erkennen, Wiederholen und Überspringen regelt allein
    bw-guis ``testing.tk_root.create_tk_root`` (eine Markerliste für alle Apps);
    andere ``TclError`` werden sofort weitergereicht. Bleibt das Rennen bestehen
    oder fehlt ein Display, wird der Test übersprungen (``pytest.skip``; im
    Benchmark ``perf_bench_gui_nav`` bricht das den Lauf ab).

    Args:
        workspace: Workspace mit ``config/``.
        attempts: Höchstzahl der Versuche.
        course_planner: Wird an ``build_window`` durchgereicht.
    """

    # Ein Versuch = die Kompositionswurzel der App (frische Abhängigkeiten, Fenster, Fehler-Relais).
    return create_tk_root(lambda: build_window(workspace, course_planner=course_planner), attempts=attempts)
