"""Schreibt das ZIP-Archiv mit den Sitzkärtchen-PNGs (ein Bild je Schüler).

Dünne I/O-Orchestrierung: holt Geometrien und Dateinamen aus der Domain-
Schicht, rendert pro benanntem Schüler ein PNG über
``student_png_renderer.py``, baut das ZIP im Speicher und schreibt es über den
Export-Dienst (``export_service.py``): atomar, mit Sperrprüfung vor dem Schreiben.
"""

from __future__ import annotations

import io
import zipfile
from dataclasses import dataclass
from pathlib import Path

from bw_gui.files import Container, ExportResult, ExportService, bytes_writer

from kartograph.core.domain.models_v4 import SeatingPlan
from kartograph.core.domain.permanent_absence import active_students, apply_export_visibility
from kartograph.core.domain.student_png_export import StudentPngExportError, build_student_png_filenames
from kartograph.core.domain.table_groups import build_seat_geometries_v4
from kartograph.core.usecases.v4.tablegroup_usecases import normalize_tablegroups
from kartograph.infrastructure.exporters.export_service import export_through_service
from kartograph.infrastructure.exporters.student_png_renderer import build_geometry_transform, render_student_png


@dataclass(frozen=True, slots=True)
class StudentPngZipOutcome:
    """Ergebnis eines PNG-ZIP-Exports.

    Attributes:
        result: Ergebnis des Export-Dienstes (geschriebenes ZIP oder Fehler).
        count: Anzahl der PNG-Dateien im ZIP.
    """

    result: ExportResult
    count: int


def build_student_png_zip(plan: SeatingPlan) -> tuple[bytes, int]:
    """Rendert für jeden benannten Schüler eine transparente PNG-Miniaturkarte und packt sie in ein ZIP.

    Ablauf: ``normalize_tablegroups()`` -> ``build_seat_geometries_v4()`` ->
    Filter auf ``permanent_absence.is_active`` (benannt, nicht dauerhaft abwesend; deren Tische
    leer oder weggelassen nach ``apply_export_visibility``) -> ``StudentPngExportError`` falls leer ->
    ``build_geometry_transform()`` (einmal für den ganzen Export) ->
    ``build_student_png_filenames()`` -> pro Schüler ``render_student_png()``
    -> Eintrag ins ZIP (im Speicher).

    ZIP-Einträge sind garantiert flache Dateinamen ohne Pfadanteile: Die
    Dateinamens-Auflösung (``sanitize_windows_filename_component()``) ersetzt
    ``\\`` und ``/`` immer durch ``_``, ein Eintrag kann daher nie als
    relativer/aufsteigender Pfad interpretiert werden.

    Args:
        plan: Zu exportierender Sitzplan. Wird intern über
            ``normalize_tablegroups()`` normalisiert; der übergebene Plan
            bleibt unverändert (gleiches Muster wie ``build_namenfit_rows()``).

    Returns:
        ``(ZIP-Bytes, Anzahl PNG-Dateien)``.

    Raises:
        StudentPngExportError: Wenn der Plan keine benannten Schüler enthält.
        RuntimeError: Wenn Pillow nicht installiert ist (aus ``render_student_png()``).
    """
    export_plan = normalize_tablegroups(plan)
    geometries = apply_export_visibility(export_plan, build_seat_geometries_v4(export_plan))
    named_students = active_students(g.student for g in geometries if g.student is not None)
    if not named_students:
        raise StudentPngExportError("Plan enthaelt keine benannten Schueler, PNG-Export abgebrochen.")

    transform = build_geometry_transform(geometries)
    filenames = build_student_png_filenames(named_students)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for student in named_students:
            archive.writestr(filenames[student.student_id], render_student_png(geometries, transform, student.student_id))
    return buffer.getvalue(), len(named_students)


def export_student_pngs_zip(
    plan: SeatingPlan, output_path: Path, *, service: ExportService | None = None
) -> StudentPngZipOutcome:
    """Exportiert die Sitzkärtchen von *plan* als ZIP nach *output_path*.

    Alle Kärtchen werden gerendert, bevor etwas geschrieben wird: Scheitert ein
    Rendering oder fehlen benannte Schüler, bleibt *output_path* unberührt. Das
    Schreiben selbst ist atomar (nie ein halbes ZIP).

    Args:
        plan: Zu exportierender Sitzplan.
        output_path: Zieldatei (``.zip``, wird ersetzt, falls vorhanden).
        service: Export-Dienst (Tests); ``None`` nimmt den der App.

    Returns:
        Ergebnis des Export-Dienstes und Anzahl der Kärtchen.

    Raises:
        StudentPngExportError: Wenn der Plan keine benannten Schüler enthält.
        RuntimeError: Wenn Pillow nicht installiert ist.
    """
    data, count = build_student_png_zip(plan)
    result = export_through_service("png", output_path, bytes_writer(data), container=Container.ZIP, service=service)
    return StudentPngZipOutcome(result=result, count=count)
