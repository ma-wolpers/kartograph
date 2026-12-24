"""Export-Einstellungen in Kartograph: Rohwerte, Sektion „Export“, Schnappschuss, Angebotsprüfung.

Schlüssel, Werte und Defaults kommen aus bw-gui (Entscheidung 48); der Kern hält nur Rohwerte.
"""

from __future__ import annotations

import csv
from types import SimpleNamespace

from bw_gui.dialogs.export_settings import LOCKED_TARGET_POLICY_KEY, OPEN_AFTER_EXPORT_KEY, export_settings_fields
from bw_gui.files import current_export_settings
from bw_gui.testing.export_settings_check import check_export_settings_offered

from kartograph.adapters.gui._mixin_export_settings import ExportSettingsMixin
from kartograph.core.domain.settings import KartographSettings
from kartograph.infrastructure.exporters.export_service import EXPORT_KINDS
from kartograph.infrastructure.exporters.namenfit_csv_exporter import namenfit_csv_bytes
from kartograph.tools.isolated_window import open_isolated_window
from kartograph.tools.perf_bench_docs_table import build_synthetic_plan


def test_raw_values_default_to_not_set_and_round_trip():
    assert (KartographSettings().export_open_after, KartographSettings().export_locked_target_policy) == (None, None)
    settings = KartographSettings(export_open_after=False, export_locked_target_policy="alternate_name")
    assert KartographSettings.from_dict(settings.to_dict()) == settings


def test_wrong_types_become_not_set():
    settings = KartographSettings.from_dict({"export_open_after": "ja", "export_locked_target_policy": 3})
    assert (settings.export_open_after, settings.export_locked_target_policy) == (None, None)


def _window(settings: KartographSettings = KartographSettings()) -> ExportSettingsMixin:
    window = ExportSettingsMixin()
    window._controller = SimpleNamespace(state=SimpleNamespace(settings=settings))
    return window


def test_export_section_and_defaults_in_the_dialog():
    window = _window()
    section = window._export_settings_section()
    assert (section.key, section.label, section.fields) == ("export", "Export", export_settings_fields())
    assert window._export_settings_dialog_values() == {OPEN_AFTER_EXPORT_KEY: True, LOCKED_TARGET_POLICY_KEY: "error"}


def test_payload_is_stored_normalized():
    values = ExportSettingsMixin._export_settings_from_payload(
        {OPEN_AFTER_EXPORT_KEY: False, LOCKED_TARGET_POLICY_KEY: "unbekannt", "canvas_radius": 3}
    )
    assert values == {"export_open_after": False, "export_locked_target_policy": "error"}


def test_sync_swaps_the_snapshot_only_on_change():
    window = _window()
    window._sync_export_settings(KartographSettings(export_open_after=False))
    assert current_export_settings().open_after_export is False
    window._sync_export_settings(KartographSettings(export_open_after=False, export_locked_target_policy="alternate_name"))
    assert current_export_settings().locked_target_policy == "alternate_name"


def test_namenfit_csv_bytes_match_the_former_file_writer(tmp_path):
    rows = [["Tisch 1", ""], ["Änne Groß", "Ben Meier"]]
    former = tmp_path / "former.csv"
    with open(former, "w", newline="", encoding="utf-8") as handle:
        csv.writer(handle).writerows(rows)
    assert namenfit_csv_bytes(rows) == former.read_bytes()


def test_real_settings_dialog_offers_both_export_fields(tmp_path):
    app, close = open_isolated_window(tmp_path, build_synthetic_plan(2, 1, 1))
    try:
        assert check_export_settings_offered(app._build_settings_dialog_spec(), EXPORT_KINDS) == []
    finally:
        close()
