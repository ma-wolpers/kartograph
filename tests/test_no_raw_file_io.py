"""Prinzip F, stages A and B: app code reaches the file system only through ``bw_gui.files``.

Stage A bound since the bw-gui plan step 4.2 (Kartograph block, part 3), stage B (queries:
``files.query.exists``/``find_files``/``real_path``) since 4.3. ``kartograph/core`` never
imports ``bw_gui`` (``core_import``); it reaches files through the repository ports.
The entry script ``kartograph.py`` lies outside ``kartograph/`` (bootstrap, exception class 2):
it locates the workspace root and writes the bootstrap failure log without ``bw_gui``.
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

from bw_gui.testing.filesystem_guard import BINDING, RULE, find_offenders, opt_outs

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_app_has_no_raw_file_access():
    assert find_offenders(REPO_ROOT / "kartograph", BINDING, core_dirs=("core",)) == {}, RULE


def test_app_has_no_opt_outs():
    assert opt_outs(REPO_ROOT / "kartograph") == {}


def test_window_icon_is_found_through_asset_root():
    from kartograph.adapters.gui.main_window_constants import ASSETS, WINDOW_ICON_NAME

    assert ASSETS.path_for_library(WINDOW_ICON_NAME) == REPO_ROOT / "assets" / "kartograph.ico"


def test_every_toolbar_icon_is_a_bundled_png():
    from kartograph.adapters.gui.toolbar_icon_styler import _ICON_FILE_BY_KEY, _TOOLBAR_ICONS

    assert _TOOLBAR_ICONS.root == REPO_ROOT / "assets" / "toolbar"
    for filename in set(_ICON_FILE_BY_KEY.values()):
        assert _TOOLBAR_ICONS.read_bytes(filename).startswith(b"\x89PNG"), filename


def test_startup_log_is_created_under_workspace_temp_logs(tmp_path, monkeypatch):
    import kartograph.app as app_module

    root_logger = logging.getLogger()
    monkeypatch.setattr(root_logger, "handlers", list(root_logger.handlers))
    monkeypatch.setattr(root_logger, "level", root_logger.level)
    monkeypatch.setattr(sys, "excepthook", sys.excepthook)

    log_path = app_module._configure_startup_logging(tmp_path)
    try:
        assert log_path == tmp_path / "Temp" / "logs" / "kartograph_startup.log"
        logging.getLogger("kartograph.test").info("hello")
        for handler in root_logger.handlers:
            handler.flush()
        assert "hello" in log_path.read_text(encoding="utf-8")
    finally:
        for handler in root_logger.handlers:
            handler.close()


class _FakeFaulthandler:
    """Records calls instead of touching the interpreter's real fault handler."""

    def __init__(self) -> None:
        self.calls: list[str] = []
        self.file = None

    def enable(self, *, file, all_threads):
        self.calls.append("enable")
        self.file = file

    def dump_traceback_later(self, timeout, *, repeat, file, exit):
        self.calls.append("dump_later")

    def cancel_dump_traceback_later(self):
        self.calls.append("cancel")


def test_hang_trace_stream_stays_open_until_atexit_cleanup(tmp_path, monkeypatch):
    import kartograph.app as app_module

    fake = _FakeFaulthandler()
    hooks = []
    monkeypatch.setattr(app_module, "faulthandler", fake)
    monkeypatch.setattr(app_module.atexit, "register", hooks.append)

    trace_path = app_module._configure_hang_trace_logging(tmp_path)

    assert trace_path == tmp_path / "Temp" / "logs" / "kartograph_hang_traces.log"
    assert fake.calls == ["enable", "dump_later"]
    assert not fake.file.closed
    (cleanup,) = hooks
    cleanup()
    assert fake.calls[-1] == "cancel"
    assert fake.file.closed


def test_hang_trace_is_skipped_when_faulthandler_refuses(tmp_path, monkeypatch):
    import kartograph.app as app_module

    fake = _FakeFaulthandler()

    def refuse(**_kwargs):
        fake.calls.append("enable")
        fake.file = _kwargs["file"]
        raise RuntimeError("no fault handler")

    fake.enable = refuse
    hooks = []
    monkeypatch.setattr(app_module, "faulthandler", fake)
    monkeypatch.setattr(app_module.atexit, "register", hooks.append)

    assert app_module._configure_hang_trace_logging(tmp_path) is None
    assert fake.file.closed
    assert hooks == []
