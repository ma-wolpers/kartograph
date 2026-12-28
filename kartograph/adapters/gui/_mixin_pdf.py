"""PDF-Export-Mixin für das Kartograph-Hauptfenster.

Stellt den interaktiven PDF-Export-Dialog bereit, über den Perspektive,
Notenansicht, Symbole, Farbpunkte und Legende konfiguriert werden können.
"""

from __future__ import annotations

from pathlib import Path

from kartograph.adapters.gui._local_keys import ENTER, ESCAPE, bind_action, dialog_keys
from kartograph.adapters.gui.dialog_services import filedialog, messagebox
from kartograph.adapters.gui.export_feedback import show_export_result
from kartograph.core.domain.grade_display_mode import DEFAULT_GRADE_DISPLAY_MODE, GRADE_DISPLAY_MODES, GRADE_MODE_NONE
from kartograph.core.domain.pdf_view_mode import PDF_VIEW_MODES
from kartograph.core.domain.seat_orientation import ORIENTATION_MODES, TEACHER_BOTTOM
from kartograph.core.intents.view_intents import ExportCompletedIntent
from kartograph.infrastructure.exporters.export_service import export_through_service
from bw_gui.runtime import ui
from bw_gui.runtime import widgets as tui
from bw_gui.widgets import Checkbox, RadioGroup


class PdfMixin:
    """Mixin: Konfigurationsdialog für den PDF-Export eines Sitzplans."""

    def _build_orientation_radios(
        self, container: ui.Widget, variable: ui.StringVar, options: tuple[tuple[str, str], ...] = ORIENTATION_MODES
    ) -> ui.Widget:
        """Baut den Abschnitt "Ansicht wählen" als bw-gui ``RadioGroup``.

        Gemeinsamer Baustein für den PDF-Export-Dialog und den
        Sitzplan-Vorschau-Dialog: Die Vorschau bietet ``ORIENTATION_MODES``,
        der PDF-Export ``PDF_VIEW_MODES`` (dieselben Einträge plus "beide auf
        einer Seite"), sodass gleiche Ansichten gleich heißen. Die Vorbelegung
        bestimmt der Aufrufer über den Startwert von *variable*.

        Args:
            container: Eltern-Widget, in das die Gruppe gepackt wird.
            variable: ``StringVar``, die den gewählten Ansicht-Schlüssel hält.
            options: ``(Schlüssel, Label)``-Paare, Standard ``ORIENTATION_MODES``.

        Returns:
            Den ersten Radiobutton, damit der Aufrufer ihn fokussieren kann.
        """
        group = RadioGroup(container, title="Ansicht wählen", options=options, variable=variable)
        group.pack(anchor="w", pady=(0, 10))
        return group.first_button

    def export_plan_pdf_dialog(self) -> None:
        """Öffnet den PDF-Export-Dialog und exportiert den aktuellen Plan bei Bestätigung.

        Konfigurierbare Optionen:
        - Ansicht (Lehrertisch unten / oben / beide auf einer A4-Seite)
        - Notenansicht (keine / nur Gesamtnote / inkl. Klammernoten)
        - Welche Symbole exportiert werden (nur tatsächlich vorhandene)
        - Farbpunkte und Legendenseite ein-/ausblenden
        """
        if not self.current_plan or not self.current_plan_path:
            self.status_var.set("Kein Plan geöffnet")
            return

        dialog = self._create_overlay_dialog("PDF exportieren", "560x710")
        container = tui.Frame(dialog)
        container.pack(fill="both", expand=True, padx=12, pady=12)

        mode_var = ui.StringVar(value=TEACHER_BOTTOM)
        grade_mode_var = ui.StringVar(value=DEFAULT_GRADE_DISPLAY_MODE)
        include_color_markers_var = ui.BooleanVar(value=False)
        include_legend_var = ui.BooleanVar(value=False)
        available_symbols = self._collect_export_symbols(self.current_plan)
        symbol_vars: dict[str, ui.BooleanVar] = {}

        first_mode_button = self._build_orientation_radios(container, mode_var, PDF_VIEW_MODES)

        if self.active_course is not None:  # ohne Kurs gibt es keine Noten zu drucken
            RadioGroup(container, title="Noten", variable=grade_mode_var, options=GRADE_DISPLAY_MODES).pack(
                anchor="w", pady=(0, 10)
            )

        tui.Label(container, text="Symbole (nur im Plan vorhandene)").pack(anchor="w", pady=(0, 6))
        symbols_frame = tui.Frame(container)
        symbols_frame.pack(fill="x")
        if available_symbols:
            for symbol_name in available_symbols:
                var = ui.BooleanVar(value=True)
                symbol_vars[symbol_name] = var
                Checkbox(symbols_frame, text=symbol_name, variable=var).pack(anchor="w", pady=(0, 2))
            symbol_button_row = tui.Frame(container)
            symbol_button_row.pack(fill="x", pady=(4, 8))
            all_symbols_button = tui.Button(
                symbol_button_row,
                text="Alle Symbole",
                command=lambda: [var.set(True) for var in symbol_vars.values()],
            )
            all_symbols_button.pack(side="left")
            self._attach_hover_help(all_symbols_button, label="Alle verfügbaren Symbole für Export aktivieren", shortcut=None)
            no_symbols_button = tui.Button(
                symbol_button_row,
                text="Keine Symbole",
                command=lambda: [var.set(False) for var in symbol_vars.values()],
            )
            no_symbols_button.pack(side="left", padx=(6, 0))
            self._attach_hover_help(no_symbols_button, label="Alle Symbolauswahlen deaktivieren", shortcut=None)
        else:
            tui.Label(symbols_frame, text="Im Plan sind aktuell keine Symbole vorhanden.").pack(anchor="w", pady=(0, 8))

        Checkbox(container, text="Farbige Punkte mit exportieren", variable=include_color_markers_var).pack(anchor="w", pady=(0, 6))
        Checkbox(container, text="Legende auf weiterer Seite exportieren", variable=include_legend_var).pack(anchor="w", pady=(0, 6))

        self._focus_overlay_widget(dialog, first_mode_button)

        def do_export() -> None:
            selected_symbols = {symbol_name for symbol_name, var in symbol_vars.items() if var.get()}
            titled_course = None if grade_mode_var.get() == GRADE_MODE_NONE else self.active_course
            output = filedialog.asksaveasfilename(
                parent=dialog,
                defaultextension=".pdf",
                filetypes=[("PDF", "*.pdf")],
                initialfile=f"{self.current_plan.title_for(titled_course)}.pdf",
            )
            if not output:
                return
            plan, course = self.current_plan, self.active_course
            try:
                result = export_through_service("pdf", Path(output), lambda path: self.pdf_exporter.export_plan(
                    plan,
                    course,
                    path,
                    mode_var.get(),
                    grade_mode=grade_mode_var.get(),
                    visible_symbols=selected_symbols,
                    include_color_markers=include_color_markers_var.get(),
                    include_legend_page=include_legend_var.get(),
                    name_format=self.name_format,
                    disambiguate_colliding_names=self.disambiguate_colliding_names,
                ))
            except Exception as exc:
                messagebox.showerror("PDF-Export fehlgeschlagen", str(exc), parent=dialog)
                return
            if show_export_result(
                result, Path(output), parent=dialog, failure_title="PDF-Export fehlgeschlagen",
                success_status=lambda path: f"PDF exportiert: {path.name}", status_var=self.status_var,
            ):
                self._controller.dispatch(ExportCompletedIntent(kind="pdf"))
                dialog.destroy()

        bind_action(dialog_keys(dialog), ENTER, do_export, binding_id="dialog.confirm")

        button_row = tui.Frame(container)
        button_row.pack(fill="x", pady=(12, 0))
        cancel_button = tui.Button(button_row, text="Abbrechen", command=dialog.destroy)
        cancel_button.pack(side="right")
        self._attach_hover_help(cancel_button, label="Exportdialog ohne Datei schließen", shortcut=ESCAPE)
        export_button = tui.Button(button_row, text="Exportieren", command=do_export)
        export_button.pack(side="right", padx=(0, 8))
        self._attach_hover_help(export_button, label="Sitzplan als PDF exportieren", shortcut=ENTER)
