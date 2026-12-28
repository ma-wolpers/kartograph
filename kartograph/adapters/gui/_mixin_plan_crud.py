"""Plan-CRUD-Mixin für das Kartograph-Hauptfenster (v4 intent-basiert).

Umbenennen, Löschen, Archivieren und Duplizieren wirken immer auf die Lerngruppe
samt Sitzplan, auch wenn eine ihrer Kurszeilen markiert ist. Ausnahme ist Löschen:
Auf einer Kurszeile entfernt es nur den Kurs.
"""

from __future__ import annotations

from pathlib import Path

from kartograph.adapters.gui.dialog_services import messagebox, simpledialog
from kartograph.adapters.gui.main_window_constants import LOGGER
from kartograph.core.intents.plan_intents import (
    ArchivePlanIntent,
    DeletePlanIntent,
    DuplicatePlanIntent,
    RenamePlanIntent,
    RestorePlanIntent,
)


class PlanCrudMixin:
    """Mixin: Sitzplan umbenennen, löschen, duplizieren (v4 intents)."""

    def _selected_plan_list_entry(self):
        """Gibt den aktuell in der Planliste ausgewählten PlanListEntry zurück oder None."""
        self._ensure_list_selection()
        return self._marked_plan_list_entry()

    def _delete_row_label(self) -> str:
        """Hover-Text des Löschknopfs: sagt, ob der Kurs oder die ganze Lerngruppe gemeint ist."""
        entry = self._marked_plan_list_entry()
        return "Ausgewählten Kurs entfernen" if entry is not None and entry.course else "Ausgewählte Lerngruppe löschen"

    def _default_duplicate_name(self, source_name: str) -> str:
        """Gibt den Standardnamen für eine Kopie zurück.

        Args:
            source_name: Name des Quellplans, von dem die Kopie abgeleitet wird.
        """
        return f"{source_name}-Kopie"

    def rename_selected_plan_dialog(self) -> None:
        """Öffnet einen Dialog zum Umbenennen des ausgewählten Sitzplans (v4: RenamePlanIntent).

        Kollisionsprüfung läuft VOR dem Dispatch über
        ``self.plan_repository.plan_name_taken()`` — nicht über ein
        ``try/except FileExistsError`` um ``self._controller.dispatch(...)``
        herum, das hier vorher stand: ``KartographAppController.dispatch()``/
        ``IntentRegistry.dispatch()`` fangen jede Handler-Exception global ab
        und verwerfen den State-Wechsel, eine Exception aus
        ``handle_rename_plan()`` hätte diesen Aufrufer also nie erreicht
        (zusätzlich fängt der Handler ``FileExistsError`` ohnehin schon
        selbst ab). Exaktes Vorbild: ``duplicate_selected_plan_dialog()``
        unten, das dasselbe Pre-Check-Muster bereits richtig macht.
        """
        entry = self._selected_plan_list_entry()
        if not entry:
            self.status_var.set("Keine Lerngruppe ausgewählt")
            return
        plan_path = entry.path
        while True:
            plan_name = simpledialog.askstring(
                "Lerngruppe umbenennen", "Neuer Name der Lerngruppe:", parent=self, initialvalue=entry.name
            )
            if plan_name is None:
                return
            if not plan_name.strip():
                messagebox.showerror("Fehler", "Bitte gib einen Namen ein.", parent=self)
                continue
            overwrite = False
            if self.plan_repository.plan_name_taken(plan_path, plan_name):
                choice = self._ask_overwrite_plan(self)
                if choice is None:
                    return
                if not choice:
                    continue
                overwrite = True
            self._controller.dispatch(RenamePlanIntent(plan_path=plan_path, new_name=plan_name, overwrite=overwrite))
            return

    def delete_selected_plan_dialog(self) -> None:
        """Löscht nach Rückfrage die markierte Lerngruppe, auf einer Kurszeile nur den Kurs."""
        entry = self._selected_plan_list_entry()
        if not entry:
            self.status_var.set("Keine Lerngruppe ausgewählt")
            return
        if entry.course is not None:
            self.remove_course_dialog()
            return
        plan_path = entry.path
        confirm = messagebox.askyesno(
            "Lerngruppe löschen",
            f"Möchtest du die Lerngruppe „{entry.name}“ mit Sitzplan, Noten und Tagesdoku wirklich löschen?",
            parent=self,
        )
        if not confirm:
            return
        self._controller.dispatch(DeletePlanIntent(plan_path=plan_path, with_backups=self._ask_delete_backups(plan_path)))

    def _ask_delete_backups(self, plan_path: Path) -> bool:
        """Fragt, ob die Sicherungen mit gelöscht werden; ohne vorhandene Sicherungen keine Frage.

        Args:
            plan_path: Plandatei, deren Löschen schon bestätigt ist.
        """
        try:
            count = len(self._controller.retention.backups_of(plan_path))
        except Exception:
            LOGGER.exception("_ask_delete_backups failed for %s", plan_path)
            return False
        return bool(count) and messagebox.askyesno(
            "Sicherungen löschen",
            f"Auch die {count} Sicherungen auf diesem Rechner löschen?\n\n"
            "Sie enthalten Noten und Tagesdoku. Die Lerngruppe holt Strg+Z zurück, die Sicherungen nicht.",
            parent=self,
        )

    def archive_or_restore_selected_plan_dialog(self) -> None:
        """Archiviert den ausgewaehlten Sitzplan oder stellt ihn wieder her.

        Ein archivierter Plan (``entry.is_archived``) wird sofort wiederhergestellt
        (unkritisch, kein Datenverlust). Ein normaler Plan wird nur nach expliziter
        Bestaetigung archiviert, analog zu ``delete_selected_plan_dialog``.
        """
        entry = self._selected_plan_list_entry()
        if not entry:
            self.status_var.set("Keine Lerngruppe ausgewählt")
            return
        if entry.is_archived:
            self._controller.dispatch(RestorePlanIntent(plan_path=entry.path))
            return
        confirm = messagebox.askyesno(
            "Lerngruppe archivieren", f"Möchtest du die Lerngruppe „{entry.name}“ mit Sitzplan und Kursen archivieren?", parent=self
        )
        if not confirm:
            return
        self._controller.dispatch(ArchivePlanIntent(plan_path=entry.path))

    def duplicate_selected_plan_dialog(self) -> None:
        """Öffnet einen Dialog zum Duplizieren des ausgewählten Sitzplans (v4: DuplicatePlanIntent)."""
        entry = self._selected_plan_list_entry()
        if not entry:
            self.status_var.set("Keine Lerngruppe ausgewählt")
            return
        plan_path = entry.path
        suggested_name = self._default_duplicate_name(entry.name)
        while True:
            plan_name = simpledialog.askstring(
                "Lerngruppe duplizieren", "Name der neuen Lerngruppe:", parent=self, initialvalue=suggested_name
            )
            if plan_name is None:
                return
            if not plan_name.strip():
                messagebox.showerror("Fehler", "Bitte gib einen Namen ein.", parent=self)
                continue
            overwrite = False
            if self.plan_repository.plan_name_taken(plan_path, plan_name):
                choice = self._ask_overwrite_plan(self)
                if choice is None:
                    return
                if not choice:
                    continue
                overwrite = True
            self._controller.dispatch(DuplicatePlanIntent(plan_path=plan_path, new_name=plan_name, overwrite=overwrite))
            return
