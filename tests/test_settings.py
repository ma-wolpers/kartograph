"""Tests für KartographSettings (Phase D1)."""

from kartograph.core.domain.settings import KartographSettings


class TestFromDict:
    def test_empty_payload_uses_defaults(self):
        settings = KartographSettings.from_dict({})
        assert settings == KartographSettings()

    def test_non_dict_payload_uses_defaults(self):
        settings = KartographSettings.from_dict(None)  # type: ignore[arg-type]
        assert settings == KartographSettings()

    def test_clamps_out_of_range_canvas_radius(self):
        settings = KartographSettings.from_dict({"canvas_radius": 9999})
        assert settings.canvas_radius == 50

    def test_invalid_canvas_radius_falls_back_to_default(self):
        settings = KartographSettings.from_dict({"canvas_radius": "not-a-number"})
        assert settings.canvas_radius == 50

    def test_invalid_name_format_falls_back_to_default(self):
        settings = KartographSettings.from_dict({"name_format": "Unbekanntes Format"})
        assert settings.name_format == "Vorname Nachname"

    def test_legacy_grid_name_format_key_still_read(self):
        """Alte Settings-Dateien (vor der Umbenennung) nutzten ``grid_name_format``."""
        settings = KartographSettings.from_dict({"grid_name_format": "Nachname"})
        assert settings.name_format == "Nachname"

    def test_name_format_key_wins_over_legacy_key(self):
        settings = KartographSettings.from_dict({"name_format": "Vorname", "grid_name_format": "Nachname"})
        assert settings.name_format == "Vorname"

    def test_disambiguate_colliding_names_defaults_false_when_missing(self):
        settings = KartographSettings.from_dict({})
        assert settings.disambiguate_colliding_names is False

    def test_disambiguate_colliding_names_parses_truthy_string(self):
        settings = KartographSettings.from_dict({"disambiguate_colliding_names": "true"})
        assert settings.disambiguate_colliding_names is True

    def test_disambiguate_colliding_names_parses_bool(self):
        settings = KartographSettings.from_dict({"disambiguate_colliding_names": True})
        assert settings.disambiguate_colliding_names is True

    def test_show_archived_plans_defaults_false_when_missing(self):
        settings = KartographSettings.from_dict({})
        assert settings.show_archived_plans is False

    def test_show_archived_plans_parses_bool(self):
        settings = KartographSettings.from_dict({"show_archived_plans": True})
        assert settings.show_archived_plans is True

    def test_theme_passthrough_for_arbitrary_string(self):
        # Validierung gegen die GUI-Theme-Registry bleibt Aufgabe der GUI.
        settings = KartographSettings.from_dict({"theme": "porcelain"})
        assert settings.theme == "porcelain"

    def test_blank_theme_means_not_set(self):
        # None = bw-guis Standard-Theme; die Domäne kennt keinen eigenen Standard.
        settings = KartographSettings.from_dict({"theme": "   "})
        assert settings.theme is None

    def test_grid_visible_symbols_filters_blank_entries(self):
        settings = KartographSettings.from_dict({"grid_visible_symbols": ["Laptop", "  ", "Tablet"]})
        assert settings.grid_visible_symbols == ("Laptop", "Tablet")

    def test_grid_hidden_symbols_missing_is_none_but_empty_list_is_empty(self):
        assert KartographSettings.from_dict({}).grid_hidden_symbols is None
        assert KartographSettings.from_dict({"grid_hidden_symbols": []}).grid_hidden_symbols == ()
        assert KartographSettings.from_dict({"grid_hidden_symbols": None}).grid_hidden_symbols is None

    def test_save_delay_defaults_when_missing(self):
        settings = KartographSettings.from_dict({})
        assert settings.save_delay == 2.0

    def test_save_delay_accepts_fractional_seconds(self):
        settings = KartographSettings.from_dict({"save_delay": 1.5})
        assert settings.save_delay == 1.5

    def test_legacy_name_save_delay_key_still_read(self):
        """Alte Settings-Dateien (vor der Zusammenlegung mit dem Plan-Save-Debounce,

        s. Performance-Fix 2026-08-29) nutzten ``name_save_delay``.
        """
        settings = KartographSettings.from_dict({"name_save_delay": 5})
        assert settings.save_delay == 5.0

    def test_save_delay_key_wins_over_legacy_key(self):
        settings = KartographSettings.from_dict({"save_delay": 1.0, "name_save_delay": 5})
        assert settings.save_delay == 1.0

    def test_save_delay_clamps_below_minimum(self):
        settings = KartographSettings.from_dict({"save_delay": 0.01})
        assert settings.save_delay == 0.3

    def test_save_delay_clamps_above_maximum(self):
        settings = KartographSettings.from_dict({"save_delay": 999})
        assert settings.save_delay == 30.0

    def test_save_delay_invalid_value_falls_back_to_default(self):
        settings = KartographSettings.from_dict({"save_delay": "not-a-number"})
        assert settings.save_delay == 2.0


class TestToDictRoundtrip:
    def test_roundtrip_preserves_values(self):
        settings = KartographSettings(
            plans_dir="C:/plans",
            theme="porcelain",
            canvas_radius=10,
            symbol_strength=2,
            viewport_follow_buffer=3,
            name_format="Nachname",
            disambiguate_colliding_names=True,
            grid_visible_symbols=("Laptop",),
            grid_hidden_symbols=("Tablet", "Konzentration"),
            details_overlay_position="left",
            tablegroup_overlay_position="bottom",
            save_delay=3.5,
            show_archived_plans=True,
        )
        restored = KartographSettings.from_dict(settings.to_dict())
        assert restored == settings

    def test_roundtrip_writes_new_key_not_legacy_key(self):
        settings = KartographSettings(save_delay=4.0)
        payload = settings.to_dict()
        assert payload["save_delay"] == 4.0
        assert "name_save_delay" not in payload


class TestNameClearDelay:
    """Frist, bevor ein geleerter Name einer Person mit Daten wirklich gespeichert wird."""

    def test_default_and_roundtrip(self):
        from kartograph.core.domain.settings import DEFAULT_NAME_CLEAR_DELAY

        assert KartographSettings().name_clear_delay == DEFAULT_NAME_CLEAR_DELAY == 30.0
        restored = KartographSettings.from_dict(KartographSettings(name_clear_delay=45.0).to_dict())
        assert restored.name_clear_delay == 45.0

    def test_values_are_clamped_and_invalid_falls_back(self):
        from kartograph.core.domain.settings import (
            DEFAULT_NAME_CLEAR_DELAY,
            MAX_NAME_CLEAR_DELAY,
            MIN_NAME_CLEAR_DELAY,
            parse_name_clear_delay,
        )

        assert parse_name_clear_delay(1) == MIN_NAME_CLEAR_DELAY
        assert parse_name_clear_delay(10_000) == MAX_NAME_CLEAR_DELAY
        assert parse_name_clear_delay("kaputt") == DEFAULT_NAME_CLEAR_DELAY
        assert KartographSettings.from_dict({}).name_clear_delay == DEFAULT_NAME_CLEAR_DELAY
