"""Menüleisten-Mixin für das Kartograph-Hauptfenster.

Stellt die Methoden zum Aufbau der geteilten Menüleiste (Datei, Bearbeiten,
Ansicht) sowie die dazugehörigen Radiobutton-Callbacks für Theme- und
Overlay-Position-Wechsel bereit.
"""

from __future__ import annotations

import dataclasses

from kartograph.adapters.gui.dialog_services import messagebox
from kartograph.adapters.gui.ui_intents import UiIntent
from kartograph.core.domain.grade_scale import GRADE_SCALES, scale_for
from kartograph.core.domain.permanent_absence import (
    MARK_ABSENT_LABEL,
    PERMANENT_ABSENCE_LABEL,
    UNMARK_ABSENT_LABEL,
    is_permanently_absent,
)
from kartograph.core.intents.grade_intents import SetGradeScaleIntent
from kartograph.core.intents.view_intents import UpdateSettingsIntent
from kartograph.core.usecases.v4.grade_scale_usecases import count_grades
from bw_gui.menu import MenuItem as SharedMenuItem
from bw_gui.shortcuts import compose_menu_label


class MenuMixin:
    """Mixin: Menüleiste und deren Hilfsmethoden."""

    def _shared_menu_theme_key(self) -> str:
        """Gibt den für die bw_gui-Menükomponente passenden Theme-Schlüssel zurück."""
        if self.theme_key in {"mono_day", "porcelain", "mono_night", "charcoal"}:
            return self.theme_key
        if self.theme_key in {"graphite_core", "blackforge"}:
            return "charcoal"
        return "mono_day"

    def _menu_label(self, text: str, intent: str) -> str:
        """Menütext mit der Taste der Bindung von *intent* (Registry, dieselbe Quelle wie die Tooltips).

        Die Menüs werden beim Öffnen gebaut (``items_provider``), die Bindungen stehen dann fest.
        """
        return compose_menu_label(text, self._runtime_shortcuts.shortcut_for_intent(intent))

    def _set_theme_from_menu(self, key: str) -> None:
        """Setzt das Theme aus einem Menü-Radiobutton heraus.

        Args:
            key: Theme-Schlüssel.
        """
        self.theme_var.set(key)
        self._on_theme_changed()

    def _set_details_overlay_position(self, value: str) -> None:
        """Setzt die Tisch-Overlay-Position aus einem Menü-Radiobutton heraus.

        Args:
            value: Positionsstring (``"left"``, ``"right"`` oder ``"bottom"``).
        """
        self.details_overlay_position_var.set(value)
        self._on_details_overlay_position_changed()

    def _set_tablegroup_overlay_position(self, value: str) -> None:
        """Setzt die Tischgruppen-Overlay-Position aus einem Menü-Radiobutton heraus.

        Args:
            value: Positionsstring (``"left"``, ``"right"`` oder ``"bottom"``).
        """
        self.tablegroup_overlay_position_var.set(value)
        self._on_tablegroup_overlay_position_changed()

    def _set_show_archived_plans(self, value: bool) -> None:
        """Schaltet die Sichtbarkeit archivierter Sitzplaene um und persistiert die Einstellung.

        ``KartographAppController.dispatch()`` aktualisiert ``self._state``
        synchron, bevor es zurückkehrt — der anschließende
        ``refresh_plan_list()``-Aufruf liest also garantiert bereits den neuen
        Wert. ``handle_update_settings`` aktualisiert ``state.plan_list`` selbst
        nicht; die Planliste wird deshalb hier explizit neu geladen (analog zum
        Refresh nach dem Settings-Dialog).

        Args:
            value: Neuer Sichtbarkeits-Zustand fuer archivierte Sitzplaene.
        """
        self._controller.dispatch(UpdateSettingsIntent(
            settings=dataclasses.replace(self._controller.state.settings, show_archived_plans=value)
        ))
        self.refresh_plan_list()

    def _menu_items_file(self):
        """Liefert die Menüeinträge für das Datei-Menü."""
        return (
            SharedMenuItem(type="command", label=self._menu_label("Neue Lerngruppe", UiIntent.NEW_PLAN), command=lambda: self._handle_intent(UiIntent.NEW_PLAN)),
            SharedMenuItem(type="command", label=self._menu_label("Lerngruppe umbenennen", UiIntent.RENAME_SELECTED_PLAN), command=lambda: self._handle_intent(UiIntent.RENAME_SELECTED_PLAN)),
            SharedMenuItem(type="command", label=self._menu_label("Lerngruppe löschen", UiIntent.GLOBAL_DELETE), command=lambda: self._handle_intent(UiIntent.DELETE_SELECTED_PLAN)),
            SharedMenuItem(type="command", label=self._menu_label("Lerngruppe duplizieren", UiIntent.DUPLICATE_SELECTED_PLAN), command=lambda: self._handle_intent(UiIntent.DUPLICATE_SELECTED_PLAN)),
            SharedMenuItem(type="separator"),
            SharedMenuItem(type="command", label="In Lerngruppe übernehmen …", command=lambda: self._handle_intent(UiIntent.TAKE_OVER_PLAN)),
            SharedMenuItem(type="command", label="Neuer Kurs …", command=lambda: self._handle_intent(UiIntent.NEW_COURSE)),
            SharedMenuItem(type="command", label="Kurs entfernen …", command=lambda: self._handle_intent(UiIntent.REMOVE_COURSE)),
            *self._course_jump_menu_items(),
            self._grade_scale_menu_item(),
            SharedMenuItem(type="command", label="Tischanordnung übernehmen …", command=lambda: self._handle_intent(UiIntent.SEATING_TEMPLATE)),
            SharedMenuItem(type="command", label="Löschfristen …", command=lambda: self._handle_intent(UiIntent.RETENTION)),
            SharedMenuItem(type="separator"),
            SharedMenuItem(type="command", label=self._menu_label("Export PDF", UiIntent.EXPORT_PDF), command=lambda: self._handle_intent(UiIntent.EXPORT_PDF)),
            SharedMenuItem(type="command", label="Für Namenfit exportieren (CSV)", command=lambda: self._handle_intent(UiIntent.EXPORT_NAMENFIT_CSV)),
            SharedMenuItem(type="command", label="Sitzkärtchen exportieren (ZIP)", command=lambda: self._handle_intent(UiIntent.EXPORT_STUDENT_PNGS_ZIP)),
            SharedMenuItem(type="separator"),
            SharedMenuItem(type="command", label="Zur Planliste", command=lambda: self._handle_intent(UiIntent.GO_TO_LIST)),
            # "Einstellungen" und "Beenden" hängt BwBaseWindow an.
        )

    def _grade_scale_menu_item(self):
        """Liefert das Untermenü "Notenskala" mit je einem Radio pro Skala der Registry.

        Wird bei jedem Öffnen des Datei-Menüs neu gebaut (``items_provider``),
        der Radio-Zustand folgt daher automatisch Planwechseln und Undo.
        Ohne gewählten Kurs erscheint nur ein deaktivierter Hinweis.
        """
        if not self.current_plan or self.active_course is None:
            return SharedMenuItem(type="disabled", label="Notenskala (kein Kurs gewählt)")
        current = self.active_documentation.grade_scale
        return SharedMenuItem(
            type="submenu",
            label="Notenskala",
            items=tuple(
                SharedMenuItem(
                    type="radio",
                    label=scale.label,
                    checked=(scale.scale_id == current),
                    command=lambda scale_id=scale.scale_id: self._set_grade_scale(scale_id),
                )
                for scale in GRADE_SCALES.values()
            ),
        )

    def _set_grade_scale(self, scale_id: str) -> None:
        """Stellt die Notenskala des gewählten Kurses um; warnt vorher, wenn schon Noten eingetragen sind.

        Ohne eingetragene Noten wird direkt umgeschaltet. Sonst erst nach
        Bestätigung — die Umrechnung selbst (``set_grade_scale``) ist
        verlustbehaftet für Zwischenwerte und deshalb nicht stillschweigend.
        Die GUI aktualisiert sich über ``apply_state`` nach dem Dispatch.

        Args:
            scale_id: ID der gewählten Zielskala.
        """
        if not self.current_plan or not self.current_plan_path:
            return
        target = scale_for(scale_id)
        if target.scale_id == scale_for(self.active_documentation.grade_scale).scale_id:
            return
        grade_count = count_grades(self.current_plan, self.active_course)
        if grade_count and not messagebox.askyesno(
            "Notenskala wechseln",
            f"In diesem Kurs sind bereits {grade_count} Noten eingetragen.\n\n"
            f"Beim Wechsel zu „{target.label}“ werden alle Werte umgerechnet "
            "(z. B. 3,2 → 7 Punkte, 3,15 → 7,5 Punkte).\n"
            "Mit Strg+Z lässt sich der Wechsel rückgängig machen.\n\nFortfahren?",
            parent=self,
        ):
            return
        self._dispatch_change(SetGradeScaleIntent(scale_id=target.scale_id), f"Notenskala: {target.label}")

    def _menu_items_edit(self):
        """Liefert die Menüeinträge für das Bearbeiten-Menü."""
        return (
            SharedMenuItem(type="command", label=self._menu_label("Rückgängig", UiIntent.UNDO), command=lambda: self._handle_intent(UiIntent.UNDO)),
            SharedMenuItem(type="command", label=self._menu_label("Wiederholen", UiIntent.REDO), command=lambda: self._handle_intent(UiIntent.REDO)),
            SharedMenuItem(type="command", label="Letzte 5 rückgängig", command=lambda: self._handle_intent(UiIntent.UNDO_LAST_FIVE)),
            SharedMenuItem(type="separator"),
            SharedMenuItem(type="command", label=self._menu_label("Ausschneiden", UiIntent.CUT), command=lambda: self._handle_intent(UiIntent.CUT)),
            SharedMenuItem(type="command", label=self._menu_label("Kopieren", UiIntent.COPY), command=lambda: self._handle_intent(UiIntent.COPY)),
            SharedMenuItem(type="command", label=self._menu_label("Einfügen", UiIntent.PASTE), command=lambda: self._handle_intent(UiIntent.PASTE)),
            SharedMenuItem(type="separator"),
            self._permanent_absence_menu_item(),
            SharedMenuItem(type="command", label="Personen ohne Platz …", command=lambda: self._handle_intent(UiIntent.UNSEATED_MEMBERS)),
        )

    def _permanent_absence_menu_item(self):
        """Menüeintrag "dauerhaft abwesend markieren/aufheben" für die ausgewählte Person.

        Beim Öffnen des Menüs gebaut (``items_provider``): Die Beschriftung zeigt,
        was ein Klick bewirkt; ohne passende Auswahl ist der Eintrag deaktiviert.
        Die Person ermittelt ``_selected_student`` (hier ohne Statusmeldung).
        """
        student = self._selected_student(PERMANENT_ABSENCE_LABEL, report=False)
        if student is None:
            return SharedMenuItem(type="disabled", label=MARK_ABSENT_LABEL)
        label = UNMARK_ABSENT_LABEL if is_permanently_absent(student) else MARK_ABSENT_LABEL
        return SharedMenuItem(type="command", label=label, command=lambda: self._handle_intent(UiIntent.TOGGLE_PERMANENT_ABSENCE))

    def _menu_items_view(self):
        """Liefert die Menüeinträge für das Ansicht-Menü (Overlays, Debug)."""
        details_position = self.details_overlay_position_var.get()
        tablegroup_position = self.tablegroup_overlay_position_var.get()
        show_archived = self._controller.state.settings.show_archived_plans

        return [
            SharedMenuItem(type="command", label="Sitzplan-Vorschau öffnen", command=self.open_sitzplan_popup),
            SharedMenuItem(type="command", label="Snapshots verwalten…", command=self.open_snapshots_popup),
            SharedMenuItem(type="command", label="Symbol-Verwaltung öffnen", command=lambda: self._handle_intent(UiIntent.MANAGE_SYMBOLS)),
            SharedMenuItem(type="command", label="Symbole und Kompetenzen (alle Plaene)…", command=lambda: self._handle_intent(UiIntent.MANAGE_CATALOG)),
            SharedMenuItem(type="separator"),
            SharedMenuItem(type="switch", label="Archivierte Sitzplaene anzeigen", checked=show_archived, on_toggle=self._set_show_archived_plans),
            SharedMenuItem(type="separator"),
            # Switches: the intents toggle themselves; the requested value is always "not checked".
            SharedMenuItem(type="switch", label=self._menu_label("Datenansicht", UiIntent.TOGGLE_DOCUMENTATION), checked=self._editor_surface == "docs", on_toggle=lambda _on: self._handle_intent(UiIntent.TOGGLE_DOCUMENTATION)),
            SharedMenuItem(type="command", label=self._menu_label("Shortcut-Runtime-Debug anzeigen", UiIntent.OPEN_SHORTCUT_RUNTIME_DEBUG), command=lambda: self._handle_intent(UiIntent.OPEN_SHORTCUT_RUNTIME_DEBUG)),
            SharedMenuItem(type="switch", label=self._menu_label("Offline-Simulation", UiIntent.TOGGLE_SHORTCUT_RUNTIME_OFFLINE), checked=bool(self._shortcut_runtime_offline), on_toggle=lambda _on: self._handle_intent(UiIntent.TOGGLE_SHORTCUT_RUNTIME_OFFLINE)),
            SharedMenuItem(type="separator"),
            SharedMenuItem(type="disabled", label="Tisch-Overlay (S:S)"),
            SharedMenuItem(type="radio", label="Links", checked=(details_position == "left"), command=lambda: self._set_details_overlay_position("left")),
            SharedMenuItem(type="radio", label="Rechts", checked=(details_position == "right"), command=lambda: self._set_details_overlay_position("right")),
            SharedMenuItem(type="radio", label="Unten", checked=(details_position == "bottom"), command=lambda: self._set_details_overlay_position("bottom")),
            SharedMenuItem(type="separator"),
            SharedMenuItem(type="disabled", label="Tischgruppen-Overlay"),
            SharedMenuItem(type="radio", label="Links (Tischgruppen)", checked=(tablegroup_position == "left"), command=lambda: self._set_tablegroup_overlay_position("left")),
            SharedMenuItem(type="radio", label="Rechts (Tischgruppen)", checked=(tablegroup_position == "right"), command=lambda: self._set_tablegroup_overlay_position("right")),
            SharedMenuItem(type="radio", label="Unten (Tischgruppen)", checked=(tablegroup_position == "bottom"), command=lambda: self._set_tablegroup_overlay_position("bottom")),
        ]
