"""Public, Tk-free entry point of Kartograph for other programs (Schulpilot).

Schulpilot (the hub that shows several apps in one window) imports exactly two
things from Kartograph: this package (domain data, no Tk) and ``kartograph.gui_module``
(the GUI entry for bw-gui's ``ModuleHost``, ``docs/MODULE_HOST_CONTRACT.md`` there).
Everything else in ``kartograph`` is internal and may change without notice.

Rules, enforced by ``tests/test_public_api.py``:

* importing ``kartograph.api`` never loads ``tkinter``;
* nothing in Kartograph imports ``schulpilot``: the hub depends on the apps,
  never the other way round, so Kartograph keeps running on its own;
* a name is added here only when a Schulpilot bridge needs it (Stufe 3: learning
  groups and people, who counts, writing a grade), each with a docstring
  stating its contract.
"""

from __future__ import annotations

from kartograph.app_info import APP_INFO, AppInfo

__all__ = ["APP_INFO", "AppInfo"]
