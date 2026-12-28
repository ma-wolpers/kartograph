"""Spaltenknopf „Spalte als CSV exportieren“: Name + Zellwert je Person, für den Korrektor (Mixin).

Wer mit welchem Namen in der Datei steht, entscheidet allein
``core/domain/column_csv_export.build_column_csv_rows``; der Zellwert kommt aus
``DocsViewMixin._docs_cell_value_text`` (dieselbe Regel wie Kopieren), der
Spaltentitel aus ``_doc_column_label``; Noten eines Schulnoten-Plans schreibt
``column_csv_value_of`` als Trendnote. Kein eigener Dialog: es gibt nichts
einzustellen, nur den Speicherort.
"""

from __future__ import annotations

from pathlib import Path

from kartograph.adapters.gui.dialog_services import filedialog
from kartograph.adapters.gui.export_feedback import show_export_result
from kartograph.core.domain.column_csv_export import build_column_csv_rows, column_csv_value_of
from kartograph.core.intents.view_intents import ExportCompletedIntent
from kartograph.infrastructure.exporters.column_csv_exporter import export_column_csv


class ColumnCsvExportMixin:
    """Mixin: exportiert die Spalte der ausgewählten Zelle als CSV (Name; Wert)."""

    def export_docs_column_csv(self, column_key: str) -> bool:
        """Fragt nach dem Speicherort und schreibt die Spalte *column_key* als CSV.

        Args:
            column_key: Spaltenschlüssel der Datenansicht (Doku, Notizen oder Noten;
                ``docs_column_actions.can_run("csv", …)`` hat ihn geprüft).

        Returns:
            ``True``, wenn die Datei geschrieben wurde.
        """
        plan = self.current_plan
        if plan is None or not self._doc_axis.has(column_key):
            return False
        column_title = self._doc_column_label(column_key)
        course = self.active_course if self._doc_axis.area_of(column_key).needs_course else None
        output = filedialog.asksaveasfilename(
            parent=self, defaultextension=".csv", filetypes=[("CSV", "*.csv")],
            initialfile=f"{plan.title_for(course)} – {column_title}.csv",
        )
        if not output:
            return False
        value_of = column_csv_value_of(
            lambda student: self._docs_cell_value_text(student, column_key),
            holds_grade=self._doc_axis.holds_grade_value(column_key),
            scale_id=self.active_documentation.grade_scale,
        )
        rows = build_column_csv_rows(plan.classroom.students, column_title, value_of)
        result = export_column_csv(rows, Path(output))
        if not show_export_result(
            result, Path(output), parent=self, failure_title="CSV-Export fehlgeschlagen",
            success_status=lambda path: f"Spalte „{column_title}“ als CSV exportiert: {path.name}",
            status_var=self.status_var,
        ):
            return False
        self._controller.dispatch(ExportCompletedIntent(kind="column_csv"))
        return True
