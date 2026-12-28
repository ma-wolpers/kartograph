"""Docs-Ansicht-Mixin für das Kartograph-Hauptfenster (v4-Modell).

Steuert den Wechsel zwischen Listenansicht, Raster- und Dokumentations-Oberfläche
sowie Hilfsmethoden für Dokumentations-Text, Spaltenköpfe, Sortierstatus und
heutige Datumsauswahl.
"""

from __future__ import annotations

from pathlib import Path
from typing import Mapping

from kartograph.adapters.gui.docs_cell_editing import CellEditTarget, cell_text
from kartograph.adapters.gui.docs_table_model import (
    CATEGORY_TOTAL_KEYS,
    NACHNAME_KEY,
    NOTES_KEY,
    OVERALL_KEY,
    SUMMARY_KEY,
    VORNAME_KEY,
    grade_column_id,
)
from kartograph.adapters.gui.docs_table_rules import next_sort_stack, prune_sort_stack
from kartograph.core.domain.grade_weighting import format_factor
from kartograph.core.domain.models_v4 import (
    DEFAULT_COLUMN_WEIGHT,
    GRADE_CATEGORY_LABELS,
    ParticipationRating,
    Student,
)
from kartograph.core.domain.student_notes import NOTES_LABEL
from kartograph.core.domain.submission_status import SubmissionStatus
from kartograph.core.domain.symbol_catalog import symbol_level
from kartograph.core.intents.navigation_intents import ClearSelectionIntent
from kartograph.core.intents.session_intents import GoToTodayIntent
from bw_gui.runtime import listbox_selection


def _resolve_doc_student_index_for_cell(
    doc_student_coords: list[tuple[int, int]], x: int, y: int
) -> int | None:
    """Findet den Dokutabellen-Index für Rasterzelle (x, y).

    Reine, Tk-freie Entscheidungslogik (separat testbar) -- liefert bewusst
    ``None`` statt eines Fallback-Index, wenn an der Zelle niemand sitzt.

    Args:
        doc_student_coords: Sitzkoordinaten in Dokutabellen-Reihenfolge.
        x: Raster-x-Koordinate.
        y: Raster-y-Koordinate.
    """
    try:
        return doc_student_coords.index((x, y))
    except ValueError:
        return None


def _resolve_grid_cell_for_doc_index(
    doc_student_coords: list[tuple[int, int]], doc_selected_student_index: int
) -> tuple[int, int] | None:
    """Liefert die Rasterzelle für den aktuell in der Dokutabelle ausgewählten Index.

    Reine, Tk-freie Entscheidungslogik (separat testbar) -- liefert bewusst
    ``None`` statt eines geklemmten Index (0 oder letzter gültiger Index) bei
    einem ungültigen oder fehlenden Index.

    Args:
        doc_student_coords: Sitzkoordinaten in Dokutabellen-Reihenfolge.
        doc_selected_student_index: Aktuell ausgewählter Dokutabellen-Index.
    """
    if not 0 <= doc_selected_student_index < len(doc_student_coords):
        return None
    return doc_student_coords[doc_selected_student_index]


class DocsViewMixin:
    """Mixin: Ansichtswechsel, Dokumentations-Text-Helfer und Dokumentations-Sortierung."""

    def _ensure_list_selection(self, preferred_path: Path | None = None) -> None:
        """Stellt sicher, dass in der Planliste eine Zeile ausgewählt ist.

        Args:
            preferred_path: Pfad, der bevorzugt ausgewählt werden soll. Wenn ``None``,
                wird die aktuelle Auswahl beibehalten oder auf Index 0 zurückgefallen.
        """
        if not self._plan_index:
            return

        desired_index = 0
        if preferred_path is not None:
            for idx, entry in enumerate(self._plan_index):
                if entry.path == preferred_path:
                    desired_index = idx
                    break
        elif self.plan_listbox.curselection():
            desired_index = int(self.plan_listbox.curselection()[0])

        desired_index = max(0, min(desired_index, len(self._plan_index) - 1))
        listbox_selection.set(self.plan_listbox, [desired_index])
        self.plan_listbox.activate(desired_index)
        self.plan_listbox.see(desired_index)

    def show_plan_list_view(self) -> None:
        """Wechselt zur Planlisten-Ansicht und gibt der Listbox den Fokus."""
        self._close_tablegroup_overlay()
        self.editor_view.pack_forget()
        self.list_view.pack(fill="both", expand=True)
        self._ensure_list_selection(preferred_path=self.current_plan_path)
        self.plan_listbox.focus_set()

    def _return_to_plan_list(self) -> None:
        """Verlässt den Editor zurück zur Planliste und schließt den offenen Plan im AppState.

        Einziger Ort, der beide Rückwege (Escape und der Button/Menüpunkt
        "Zur Planliste") zusammenführt — hält so ``AppState.current_plan``
        mit der sichtbaren Ansicht synchron, statt es (wie zuvor) offen zu
        lassen, obwohl der Editor gar nicht mehr zu sehen ist.

        Die Ansicht wechselt bewusst NICHT hier direkt, sondern über
        ``apply_state()`` (Übergang "Plan offen" -> "kein Plan" ruft
        ``show_plan_list_view()``): Sichtbarkeit folgt damit ausschließlich
        ``AppState``, derselben Quelle wie der Shortcut-Scope
        (``kartograph/application/shortcut_scope.py``) -- kein Zwischenzustand mit
        versteckter Editor-Ansicht bei noch offenem Plan.
        """
        self._commit_pending_edits(final=True)
        self._flush_pending_plan_save()
        self._hide_details()
        self._controller.dispatch(ClearSelectionIntent())

    def show_editor_view(self) -> None:
        """Wechselt zur Editor-Ansicht (Raster oder Doku, je nach letzter Oberfläche)."""
        self.list_view.pack_forget()
        self.editor_view.pack(fill="both", expand=True)
        if self._editor_surface == "docs":
            self.show_documentation_surface()
        else:
            self.show_grid_surface()
        self._position_tablegroup_overlay()

    def show_grid_surface(self) -> None:
        """Zeigt die Rasteroberfläche und blendet Doku-Container und Details aus.

        Reine Oberflächen-Umschaltung; ``self._editor_surface`` wird von
        ``apply_state`` aus ``AppState.editor_surface`` gespiegelt (v4: SetEditorSurfaceIntent).
        """
        self.docs_container.pack_forget()
        if not self.editor_topbar.winfo_ismapped():
            self.editor_topbar.pack(fill="x", padx=12, pady=(12, 8))
        self.grid_stack.pack_forget()
        self.details_container.pack_forget()
        self._apply_details_overlay_position()
        self._sync_grid_selection_from_doc()
        self.canvas.focus_set()

    def show_documentation_surface(self) -> None:
        """Zeigt die Dokumentations-Oberfläche, aktualisiert die Tabelle und setzt den Fokus.

        Reine Oberflächen-Umschaltung; ``self._editor_surface`` wird von
        ``apply_state`` aus ``AppState.editor_surface`` gespiegelt (v4: SetEditorSurfaceIntent).
        """
        if not self.current_plan:
            return
        self.editor_topbar.pack_forget()
        self.grid_stack.pack_forget()
        self.details_container.pack_forget()
        self.docs_container.pack(fill="both", expand=True)
        self._refresh_documentation_table()
        if self._doc_dates:
            self._select_doc_date_column(len(self._doc_dates) - 1)
        if self.selected_cell is not None:
            self._sync_doc_selection_from_grid(*self.selected_cell)
        self._sync_docs_cursor()
        self.docs_grid.focus(self._doc_active_column_key())

    def _sync_doc_selection_from_grid(self, x: int, y: int) -> None:
        """Übernimmt die Doku-Auswahl von der Grid-Zelle (x, y).

        Nur wenn dort tatsächlich ein benannter Schüler sitzt -- sonst bleibt
        die bisherige Doku-Auswahl unverändert (kein erfundener Ersatz).

        Args:
            x: Raster-x-Koordinate der aktuellen Grid-Auswahl.
            y: Raster-y-Koordinate der aktuellen Grid-Auswahl.
        """
        idx = _resolve_doc_student_index_for_cell(self._doc_student_coords, x, y)
        if idx is None:
            return
        self._doc_selected_student_index = idx
        self._sync_docs_cursor()

    def _sync_grid_selection_from_doc(self) -> None:
        """Übernimmt die Grid-Auswahl vom aktuell in der Dokutabelle ausgewählten Schüler.

        Nur bei einem gültigen Doku-Index -- sonst bleibt die bisherige
        Grid-Auswahl unverändert (kein erfundener Ersatz).
        """
        cell = _resolve_grid_cell_for_doc_index(self._doc_student_coords, self._doc_selected_student_index)
        if cell is None:
            return
        self._set_selection_single(*cell)

    def _documentation_cell_text(
        self, symbols: dict[str, int], participation: ParticipationRating | None = None
    ) -> str:
        """Erstellt den Anzeigetext für eine Dokumentations-Zelle aus Symbolen und Mitarbeit-Bewertung.

        Args:
            symbols: Dictionary von symbol_name → Stärke.
            participation: Mitarbeit-Bewertung des Tages ("+"/"o"/"-"), falls gesetzt.

        Returns:
            Leerzeichen-getrennter String: Bewertung (falls gesetzt) vor den Symbol-Glyphen.
        """
        chunks: list[str] = []
        if participation:
            chunks.append(participation)
        for symbol, strength in sorted(symbols.items()):
            glyph = self._symbol_glyph(symbol)
            chunks.append(glyph * symbol_level(strength))
        return " ".join(chunks)

    def _documentation_summary_cell_text(
        self,
        latest: dict[str, int],
        counts: Mapping[SubmissionStatus, int],
        names: Mapping[SubmissionStatus, str] | None,
    ) -> str:
        """Text der Zusammenfassungsspalte: neueste Symbole, dann die Abgabenbilanz (``✓5 ◐1 X3``).

        Die drei Abgabesymbole erscheinen nicht als "neuester Stand", sondern
        nur gezählt (Reihenfolge = ``SubmissionStatus``, Glyphen aus dem Katalog,
        Status mit 0 entfallen). Ohne *names* (Abgabesymbol fehlt im Katalog)
        bleibt die Zelle wie die übrigen Symbolzellen.

        Args:
            latest: Neueste Symbolstärken der Person.
            counts: Anzahl der Doku-Tage je Abgabestatus.
            names: Status → gespeicherter Symbolname oder ``None``.
        """
        if names is None:
            return self._documentation_cell_text(latest)
        submission_names = set(names.values())
        text = self._documentation_cell_text({k: v for k, v in latest.items() if k not in submission_names})
        tally = [
            f"{self._symbol_glyph(names[status])}{counts[status]}"
            for status in SubmissionStatus
            if counts.get(status)
        ]
        return " ".join(part for part in (text, " ".join(tally)) if part)

    def _doc_column_label(self, column_id: str) -> str:
        """Gibt den Anzeigenamen einer logischen Dokumentations-Spalte zurück.

        Args:
            column_id: Spaltenschlüssel (``"nachname"``, ``"date_3"``, ``"summary"``, ``"grade_..."`` …).

        Returns:
            Lesbarer Spaltenname (bei Datumsspalten das Datum).
        """
        if column_id == NACHNAME_KEY:
            return "Nachname"
        if column_id == VORNAME_KEY:
            return "Vorname"
        date_index = self._doc_axis.date_index_of(column_id)
        if date_index is not None and date_index < len(self._doc_dates):
            return self._doc_dates[date_index]
        if column_id == NOTES_KEY:
            return NOTES_LABEL
        notes_label = self._notes_column_label(column_id)
        if notes_label is not None:
            return notes_label
        if column_id == SUMMARY_KEY:
            return "Zusammenfassung"
        if column_id == OVERALL_KEY:
            return "Gesamtnote"
        for category, total_key in CATEGORY_TOTAL_KEYS.items():
            if column_id == total_key:
                return f"{GRADE_CATEGORY_LABELS[category]} gesamt"
        raw_id = grade_column_id(column_id)
        column = self.active_documentation.column_by_id(raw_id) if self.current_plan and raw_id else None
        if column is not None:
            if column.weight == DEFAULT_COLUMN_WEIGHT:
                return column.title
            return f"{column.title} ×{format_factor(column.weight)}"
        return column_id

    def _docs_cell_value_text(self, student: Student, key: str) -> str:
        """Wert der Zelle (*student*, *key*) als Text: die eine Regel für Kopieren und Spalten-CSV.

        Zellen mit Textwert (Noten, Notizen, ``DocColumnAxis.holds_text``)
        liefern ihre Eingabeform (``docs_cell_editing.cell_text``, z. B.
        ``"2.3"`` oder die allgemeinen Notizen mit einer Notiz je Zeile), alle
        übrigen (Doku-Tage, Ja/Nein, Teil- und Gesamtnoten) den angezeigten Text.

        Args:
            student: Person der Zeile.
            key: Spaltenschlüssel (muss zur aktuellen Achse gehören).

        Returns:
            Der Zellwert, ``""`` ohne Wert oder ohne Tabellenzeile.
        """
        if self._doc_axis.holds_text(key):
            return cell_text(self.current_plan, self.active_course, CellEditTarget(student.student_id, key))
        row = self._doc_rows.get(str(student.student_id))
        return self._doc_axis.value_of(row, key) if row is not None else ""

    def select_today_documentation_date(self) -> None:
        """Springt in der Dokumentationstabelle auf das heutige Datum (v4: GoToTodayIntent).

        ``apply_state`` übernimmt ``state.doc_selected_date`` anschließend in
        ``self._doc_selected_date_index`` und aktualisiert die Spaltenkopf-Markierung.
        """
        if not self._doc_dates:
            return
        self._select_doc_nondate_column(None)
        self._controller.dispatch(GoToTodayIntent())

    def _refresh_doc_selection_status(self) -> None:
        """Aktualisiert die Status-Statusvariable mit Name und Datum der aktuellen Doku-Zelle."""
        student_index, date_key = self._selected_docs_student_index(), self._doc_anchor_date()
        if not self.current_plan or student_index is None or date_key is None:
            self._doc_selection_status_var.set("Doku-Zelle: -")
            return
        x, y = self._doc_student_coords[student_index]
        student = self.current_plan.student_at(x, y)
        # Einzige Formatierung "Nachname, Vorname" (mit Koordinaten-Fallback) liegt in Student.display_name().
        display_name = student.display_name() if student is not None else f"({x},{y})"
        if self._doc_selected_nondate_column_id:
            label = self._doc_column_label(self._doc_selected_nondate_column_id)
            self._doc_selection_status_var.set(f"Doku-Zelle: {display_name} | {label}")
            return
        self._doc_selection_status_var.set(f"Doku-Zelle: {display_name} | {date_key}")

    def _selected_docs_student_index(self) -> int | None:
        """Index der ausgewählten Zeile in ``_doc_student_coords`` (geklemmt), ``None`` ohne Zeilen."""
        if not self._doc_student_coords:
            return None
        return max(0, min(self._doc_selected_student_index, len(self._doc_student_coords) - 1))

    def _doc_anchor_date(self) -> str | None:
        """Datum des Datumsankers (geklemmt), ``None`` ohne Datumsspalten.

        Einzige Auflösung des Ankers: Ziel von Symbolaktionen und Abgaben zählen
        -- auch wenn gerade eine Namens-/Notenspalte aktiv ist.
        """
        if not self._doc_dates:
            return None
        return self._doc_dates[max(0, min(self._doc_selected_date_index, len(self._doc_dates) - 1))]

    def _selected_docs_student(self) -> Student | None:
        """Benannter Schüler der ausgewählten Zeile, sonst ``None`` (unbenannter Tisch, keine Zeilen)."""
        return self._named_docs_student(self._selected_docs_student_index())

    def _named_docs_student(self, student_index: int | None) -> Student | None:
        """Benannter Schüler zur Zeile *student_index* (Index in ``_doc_student_coords``), sonst ``None``.

        Args:
            student_index: Zeilenindex oder ``None``.
        """
        if not self.current_plan or student_index is None:
            return None
        student = self.current_plan.student_at(*self._doc_student_coords[student_index])
        return student if student is not None and student.is_named() else None

    def _sort_docs_table_by_key(self, key: str) -> None:
        """Wendet die Sortier-Klickregel auf *key* an und ordnet die Doku-Tabelle neu.

        Ändert nur den Sortierstapel (``next_sort_stack``: gleiche Spalte →
        Richtung umkehren, neue Spalte → aufsteigend vorne, frühere Stufen als
        Tie-Breaker) und kürzt ihn um Stufen, die keine Gleichstände mehr
        auflösen (``prune_sort_stack``, nur hier beim Klick). Die Reihenfolge
        wird daraus in ``_apply_doc_row_order`` berechnet.

        Args:
            key: Logischer Spaltenschlüssel der angeklickten Kopfzeile.
        """
        stack = next_sort_stack(self._doc_sort_stack, key)
        self._doc_sort_stack = prune_sort_stack(stack, self._doc_rows.values(), self._doc_axis)
        self._apply_doc_row_order()
        self._sync_docs_cursor()
