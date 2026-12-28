"""Startet die Übernahme eines alten Plans in eine Lerngruppe (Mixin)."""

from __future__ import annotations

from pathlib import Path

from kartograph.adapters.gui.main_window_constants import LOGGER
from kartograph.adapters.gui.takeover_wizard import TakeoverWizard
from kartograph.application.takeover_draft import TakeoverDraft
from kartograph.core.intents.takeover_intents import TakeOverPlanIntent


class TakeoverMixin:
    """Mixin: Assistent „In Lerngruppe übernehmen“."""

    def take_over_plan_dialog(self) -> None:
        """Öffnet den Assistenten für den offenen oder in der Planliste markierten alten Plan."""
        path = self._old_plan_path()
        if path is None:
            return
        self._commit_pending_edits(final=True)
        self._flush_pending_plan_save()
        try:
            draft = TakeoverDraft(path, self.plan_repository, self.color_palette)
        except Exception as error:
            LOGGER.exception("take_over_plan_dialog failed for %s", path)
            self.status_var.set(f"Übernahme nicht möglich: {error}")
            return
        dialog = self._create_overlay_dialog("In Lerngruppe übernehmen", "640x640")
        TakeoverWizard(
            dialog, draft, close=lambda: self._destroy_tracked_dialog(dialog), take_over=self._take_over_plan
        )

    def _old_plan_path(self) -> Path | None:
        """Datei des alten Plans, um den es geht; sonst ``None`` und ein Hinweis in der Statuszeile."""
        if self.current_plan is not None:
            if not self.current_plan.group_id:
                return self.current_plan_path
            self.status_var.set("Dieser Plan gehört schon zu einer Lerngruppe")
            return None
        entry = self._selected_plan_list_entry()
        if entry is None or not entry.is_old_format:
            self.status_var.set("Bitte zuerst einen alten Plan auswählen")
        elif entry.is_archived:
            self.status_var.set("Der Plan liegt im Archiv. Stelle ihn zuerst wieder her.")
        else:
            return entry.path
        return None

    def _take_over_plan(self, intent: TakeOverPlanIntent) -> str:
        """Übernimmt den Plan und meldet danach alte Mehrfachnoten des neuen Kurses.

        Args:
            intent: Entscheidungen des Assistenten.

        Returns:
            Fehlermeldung oder leer.
        """
        self._controller.dispatch(intent)
        state = self._controller.state
        if state.current_plan is None or not state.current_plan.has_course(intent.course):
            return state.status_message
        self.after_idle(self._report_grade_conflicts)
        return ""
