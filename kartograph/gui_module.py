"""GUI entry of Kartograph for a module window (Schulpilot; bw-gui ``docs/MODULE_HOST_CONTRACT.md``).

Schulpilot shows several programs in one window (``bw_gui.hosting.ModuleHost``) and
imports exactly two things from Kartograph: ``kartograph.api`` (Tk-free) and this
module. ``build_window`` is the one composition root of Kartograph's main window: the
standalone start (``kartograph.app.main``) calls it after its process-wide setup
(logging, hang traces, Windows AppUserModelID) and then runs the event loop; the hub
calls it as the factory of its Kartograph module, inside the host's "slot being
built", so the same window builds into the host window.

Contract:

* ``build_window`` wires the dependencies (which also configures bw-gui's file layer
  for Kartograph; inside a host that context follows the active module) and builds
  the main window with its error relays. No event loop.
* It sets up nothing process-wide (logging, ``faulthandler``, ``atexit``, AppUserModelID):
  that is the entry's or the host's job (invariant 4). Embedded, the window leaves the
  window icon, its first placement and storing the theme to the host
  (``BwBaseWindow.is_embedded``).
* ``workspace_root`` is Kartograph's program folder (``config/``, ``plans/``), handed in
  by an entry script, never derived here (Prinzip F), so the hub and the standalone
  start see the same data.
"""

from __future__ import annotations

from pathlib import Path

from stammbuch.course_key import CourseKey

from kartograph.adapters.bootstrap.wiring import build_gui_dependencies
from kartograph.adapters.gui.main_window import KartographMainWindow
from kartograph.core.ports.course_planner import CoursePlannerLink

__all__ = ["CoursePlannerLink", "build_window", "open_course"]


def build_window(workspace_root: Path, *, course_planner: CoursePlannerLink | None = None) -> KartographMainWindow:
    """Wire Kartograph and build its main window; the caller runs (or hosts) it.

    Args:
        workspace_root: Kartograph's program folder (see the module docstring).
        course_planner: Jump to the course planner (Schulpilot only, ``core/ports/course_planner.py``);
            ``None`` standalone: then there is no "Kursplan" button.

    Returns:
        The main window with the settings-save, backup and register-conflict relays bound.
    """
    dependencies = build_gui_dependencies(workspace_root)
    window = KartographMainWindow(
        controller=dependencies.controller, shell_config=dependencies.shell_config, course_planner=course_planner
    )
    dependencies.settings_save_errors.bind(window.report_settings_save_error)
    dependencies.backup_errors.bind(window.report_backup_error)
    dependencies.register_conflicts.bind(window.report_names_not_transferred)
    return window


def open_course(window: KartographMainWindow, key: CourseKey) -> None:
    """Jump target "course" (Schulpilot, ``schulpilot/docs/DATENMODELL.md``): show the seating plan of ``key``'s group with its grade book.

    Searches only the plan list the window has loaded, never reads files for it. A group
    without that course opens its seating plan with a hint; an unknown group gives a
    message, never a similar match. Never raises. The caller has shown this module first.

    Args:
        window: The window ``build_window`` returned.
        key: The course, e.g. ``Mat gr6 26-2``.
    """
    window.show_course(key)
