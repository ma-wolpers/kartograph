"""Start of the Kartograph GUI: logging, hang traces, wiring, main window.

The entry script ``kartograph.py`` (bootstrap, exception class 2 of Prinzip F) locates
the workspace root from its own ``__file__`` and hands it to :func:`main`. From here on
every log file is opened through ``bw_gui.files`` (``rotating_handler``,
``open_append_stream``); only the bootstrap failure log in ``kartograph.py`` writes
without ``bw_gui``, because ``bw_gui`` may be what failed to import.
"""

from __future__ import annotations

import atexit
import faulthandler
import logging
import sys
from contextlib import ExitStack
from pathlib import Path

from kartograph.adapters.bootstrap.wiring import build_gui_dependencies
from kartograph.adapters.gui.main_window import KartographMainWindow
from bw_gui.files import FileServiceError, open_append_stream, rotating_handler

LOGS_SUBDIR = Path("Temp") / "logs"


def _logs_dir(workspace_root: Path) -> Path:
    """The folder of all runtime logs, ``<workspace>/Temp/logs``.

    Args:
        workspace_root: Repository/workspace root handed in by the entry script.
    """
    return workspace_root / LOGS_SUBDIR


def _configure_startup_logging(workspace_root: Path) -> Path:
    """Route the root logger into a size-rotating startup log and log uncaught errors.

    The log folder is created by ``rotating_handler``. A failure to create or open the
    log propagates (``FileServiceError``); ``kartograph.py`` then writes it to its
    bootstrap failure log, as before the switch to ``bw_gui.files``.

    Args:
        workspace_root: Repository/workspace root handed in by the entry script.

    Returns:
        Path of the startup log file.
    """
    log_path = _logs_dir(workspace_root) / "kartograph_startup.log"

    root_logger = logging.getLogger()
    root_logger.setLevel(logging.INFO)
    root_logger.handlers.clear()

    file_handler = rotating_handler(log_path, max_bytes=1_500_000, backup_count=5)
    formatter = logging.Formatter("%(asctime)s | %(levelname)s | %(name)s | %(message)s")
    file_handler.setFormatter(formatter)
    root_logger.addHandler(file_handler)

    def _log_uncaught_exception(exc_type, exc_value, exc_traceback) -> None:
        logging.getLogger("kartograph.startup").exception(
            "Uncaught exception",
            exc_info=(exc_type, exc_value, exc_traceback),
        )

    sys.excepthook = _log_uncaught_exception
    logging.getLogger("kartograph.startup").info("Startup logging initialized at %s", log_path)
    return log_path


def _configure_hang_trace_logging(workspace_root: Path) -> Path | None:
    """Dump the stacks of all threads every 15 s into an append-only hang-trace log.

    ``faulthandler`` writes into the file descriptor while the program runs, so the
    stream from ``open_append_stream`` stays open in an ``ExitStack`` that an
    ``atexit`` hook closes after cancelling the periodic dump. Hang traces are a
    diagnosis aid: if the file cannot be opened or ``faulthandler`` refuses, the
    failure is logged and the program starts without them.

    Args:
        workspace_root: Repository/workspace root handed in by the entry script.

    Returns:
        Path of the hang-trace log, or ``None`` if hang traces are off.
    """
    logger = logging.getLogger("kartograph.startup")
    trace_path = _logs_dir(workspace_root) / "kartograph_hang_traces.log"

    stack = ExitStack()
    try:
        trace_file = stack.enter_context(open_append_stream(trace_path))
    except FileServiceError:
        logger.exception("Could not open hang trace log file at %s", trace_path)
        return None

    try:
        faulthandler.enable(file=trace_file, all_threads=True)
        faulthandler.dump_traceback_later(15, repeat=True, file=trace_file, exit=False)
    except Exception:
        logger.exception("Could not enable faulthandler periodic trace dumps")
        stack.close()
        return None

    def _cleanup_hang_trace_logging() -> None:
        """Stop the periodic dump, then flush and close the trace stream."""
        try:
            faulthandler.cancel_dump_traceback_later()
        except Exception:
            logger.exception("Could not cancel periodic hang trace dumps")
        try:
            trace_file.flush()
            stack.close()
        except Exception:
            logger.exception("Could not close hang trace log file at %s", trace_path)

    atexit.register(_cleanup_hang_trace_logging)
    logger.info("Hang trace logging enabled at %s (periodic every 15s)", trace_path)
    return trace_path


def main(workspace_root: Path) -> None:
    """Configure logging, wire the dependencies and run the main window.

    Args:
        workspace_root: Repository/workspace root, located by ``kartograph.py``.
    """
    _configure_startup_logging(workspace_root)
    logger = logging.getLogger("kartograph.startup")
    logger.info("Application bootstrap started")
    _configure_hang_trace_logging(workspace_root)

    dependencies = build_gui_dependencies(workspace_root)

    logger.info("Creating main window")
    app = KartographMainWindow(
        controller=dependencies.controller,
        shell_config=dependencies.shell_config,
    )
    dependencies.settings_save_errors.bind(app.report_settings_save_error)
    dependencies.backup_errors.bind(app.report_backup_error)
    logger.info("Entering Tk mainloop")
    app.run()
    logger.info("Tk mainloop exited")
