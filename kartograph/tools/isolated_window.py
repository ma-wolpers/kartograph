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

from bw_gui.files import FileServiceError, atomic_write_json, ensure_dir
from bw_gui.testing.tk_root import create_tk_root

from kartograph.adapters.bootstrap.wiring import build_gui_dependencies
from kartograph.adapters.gui.main_window import KartographMainWindow
from kartograph.infrastructure.repositories.plan_backup import PlanBackupWriter
from kartograph.infrastructure.repositories.v4.json_plan_repository_v4 import JsonSeatingPlanRepositoryV4

def _raise(error: FileServiceError) -> None:
    """Fehlerweg für Tests und Benchmarks: ein Sicherungsfehler bricht laut ab."""
    raise error


def isolated_plan_repository(workspace: Path) -> JsonSeatingPlanRepositoryV4:
    """Plan-Repository, dessen Sicherungen in *workspace* bleiben (nie im echten Datenordner).

    Args:
        workspace: Isolierter Workspace (Sicherungen unter ``appdata/Kartograph/backups``).

    Returns:
        Repository, das Sicherungsfehler als Ausnahme weiterreicht.
    """
    return JsonSeatingPlanRepositoryV4(
        PlanBackupWriter(workspace / "appdata" / "Kartograph" / "backups"), on_backup_error=_raise
    )


def open_isolated_window(workspace: Path, plan) -> tuple[KartographMainWindow, Callable[[], None]]:
    """Baut ein echtes Hauptfenster in *workspace* und öffnet *plan*.

    Args:
        workspace: Leeres, existierendes Verzeichnis.
        plan: Synthetischer Plan (erfundene Namen).

    Returns:
        ``(Hauptfenster, close)``; ``close()`` zerstört die Tk-Wurzel und stellt
        die vorige ``APPDATA``-Umgebungsvariable wieder her.
    """
    previous_appdata = os.environ.get("APPDATA")
    os.environ["APPDATA"] = str(workspace / "appdata")
    plans_dir = ensure_dir(workspace / "plans")
    atomic_write_json(workspace / "config" / "kartograph_settings.json", {"plans_dir": str(plans_dir)})
    plan_path = plans_dir / "synthetisch.json"
    isolated_plan_repository(workspace).save_plan(plan, plan_path)

    app = _create_window_with_retry(workspace)
    app.tk_root.update()
    app.open_plan(plan_path)
    app.tk_root.update()

    def close() -> None:
        app.tk_root.destroy()
        if previous_appdata is None:
            os.environ.pop("APPDATA", None)
        else:
            os.environ["APPDATA"] = previous_appdata

    return app, close


def _create_window_with_retry(workspace: Path, attempts: int = 3) -> KartographMainWindow:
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
    """

    def build() -> KartographMainWindow:
        """Ein Versuch: frische Abhängigkeiten, Fenster, Fehler-Relais gebunden."""
        deps = build_gui_dependencies(workspace)
        window = KartographMainWindow(controller=deps.controller, shell_config=deps.shell_config)
        deps.settings_save_errors.bind(window.report_settings_save_error)
        deps.backup_errors.bind(window.report_backup_error)
        return window

    return create_tk_root(build, attempts=attempts)
