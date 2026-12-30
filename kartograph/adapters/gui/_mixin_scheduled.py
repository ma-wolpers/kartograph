"""Wiederkehrende Rückrufe des Hauptfensters: Sicherung, UI-Wächter und ihr Abmelden (Mixin).

Jeder wiederkehrende ``after``-Rückruf läuft über ``_schedule_recurring``, damit
``_cancel_scheduled_callbacks`` beim Zerstören des Fensters alle abmelden kann:
Kein Rückruf feuert in einen zerstörten Interpreter (``tests/test_window_lifecycle_tk.py``).
"""

from __future__ import annotations

import time

from bw_gui.runtime import on_destroy

from kartograph.adapters.gui.main_window_constants import (
    DEFAULT_PERIODIC_BACKUP_INTERVAL_MS,
    DEFAULT_UI_WATCHDOG_INTERVAL_MS,
    LOGGER,
    UI_WATCHDOG_WARN_DRIFT_SECONDS,
)


class ScheduledCallbacksMixin:
    """Plant Sicherung und UI-Wächter und meldet beim Zerstören alles ab."""

    def _start_scheduled_callbacks(self) -> None:
        """Startet Sicherung und UI-Wächter und meldet beide beim Zerstören der Wurzel wieder ab.

        Läuft einmal am Ende des Fensteraufbaus, nach ``_build_layout``.
        """
        self._ui_watchdog_last_tick = time.perf_counter()
        self._ui_watchdog_tick_count = 0
        self._schedule_recurring("backup", DEFAULT_PERIODIC_BACKUP_INTERVAL_MS, self._periodic_backup_tick)
        self._schedule_recurring("watchdog", DEFAULT_UI_WATCHDOG_INTERVAL_MS, self._ui_watchdog_tick)
        on_destroy(self.tk_root, lambda _root: self._cancel_scheduled_callbacks())

    def _ui_watchdog_tick(self) -> None:
        """Erkennt und loggt UI-Thread-Blockierungen durch Vergleich des Timer-Drifts."""
        now = time.perf_counter()
        expected_interval = DEFAULT_UI_WATCHDOG_INTERVAL_MS / 1000.0
        drift = max(0.0, now - self._ui_watchdog_last_tick - expected_interval)
        if drift > UI_WATCHDOG_WARN_DRIFT_SECONDS:
            LOGGER.warning(
                "UI watchdog detected delayed mainloop tick: drift=%.3fs mode=%s surface=%s plan=%s",
                drift, self.interaction_mode, self._editor_surface, self.current_plan_path,
            )
        self._ui_watchdog_last_tick = now
        self._ui_watchdog_tick_count += 1
        if self._ui_watchdog_tick_count % 60 == 0:
            LOGGER.info("UI watchdog heartbeat ok: mode=%s surface=%s plan=%s", self.interaction_mode, self._editor_surface, self.current_plan_path)
        self._schedule_recurring("watchdog", DEFAULT_UI_WATCHDOG_INTERVAL_MS, self._ui_watchdog_tick)

    def _schedule_recurring(self, name: str, delay_ms: int, callback) -> None:
        """Plant einen wiederkehrenden Rückruf und merkt sich seine ID (abmeldbar beim Zerstören).

        Args:
            name: Schlüssel des Timers (z. B. ``"watchdog"``); ein neuer Plan ersetzt den alten.
            delay_ms: Verzögerung in Millisekunden.
            callback: Rückruf; plant sich bei Bedarf selbst über diese Methode neu.
        """
        self._recurring_after_ids[name] = self.after(delay_ms, callback)

    def _cancel_scheduled_callbacks(self) -> None:
        """Meldet beim Zerstören des Fensters alle geplanten Rückrufe ab (nichts überlebt das Fenster).

        Gespeichert wurde vorher im regulären Schließweg (``_on_shell_close``);
        hier wird nur abgemeldet, damit kein ``after`` mehr in einen zerstörten
        Interpreter feuert.
        """
        after_ids = [*self._recurring_after_ids.values(), self._plan_save_after_id, getattr(self, "_sitzplan_popup_after_id", None)]
        for after_id in after_ids:
            if after_id is not None:
                try:
                    self.after_cancel(after_id)
                except Exception:
                    pass
        self._recurring_after_ids.clear()
        self._plan_save_after_id = None
        for pending in self._pending_edits:
            pending.cancel()
