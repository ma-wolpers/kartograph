"""Typisierte Kartograph-Einstellungen (ersetzt das freie Settings-Dict).

Lebt in ``kartograph/core/domain/``, nicht in ``kartograph/adapters/gui/``: Core- und
Application-Schicht dürfen nicht von der GUI abhängen. Default-Werte sind
deshalb als Literale dupliziert statt aus ``main_window_constants.py`` importiert.

Ausnahme Textfeld-Schrift (``text_font_family``/``text_font_size``): Auswahl,
Standard und Grenzen gehören bw-gui (``bw_gui.dialogs.text_font_settings``, eine
Quelle für alle Programme). Hier stehen nur Rohwerte (``None`` = nicht gesetzt,
reine Typprüfung); die GUI normalisiert und wendet an. Ebenso die beiden
Export-Einstellungen (``export_open_after``/``export_locked_target_policy``,
``bw_gui.dialogs.export_settings``, bw-gui-Entscheidung 48): Schlüssel und
Defaults gehören bw-gui, hier stehen nur Rohwerte.
"""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass, field
from pathlib import Path

from kartograph.core.domain.data_view_areas import DataArea, dump_stored_areas, normalize_visible_areas, parse_stored_areas
from kartograph.core.domain.symbol_renames import canonical_symbol_name

DEFAULT_CANVAS_RADIUS = 50
MIN_CANVAS_RADIUS = 1
MAX_CANVAS_RADIUS = 50
DEFAULT_SYMBOL_STRENGTH = 1
DEFAULT_VIEWPORT_FOLLOW_BUFFER = 0
DEFAULT_NAME_FORMAT = "Vorname Nachname"
NAME_FORMAT_OPTIONS = ("Vorname", "Vorname N", "Vorname Nachname", "V. Nachname", "Nachname")
DEFAULT_DETAILS_OVERLAY_POSITION = "bottom"
DEFAULT_TABLEGROUP_OVERLAY_POSITION = "right"
DEFAULT_THEME_KEY = "mono_day"
DEFAULT_SITZPLAN_POPUP_DELAY = 3
# Debounce-Verzoegerung fuers Speichern -- gilt sowohl fuer Namensfelder
# (Tippruhe) als auch fuer Noten-/Symbol-/Farb-Edits (buendelt eine schnelle
# Serie von Aktionen, z. B. eine Notenspalte durchgehen, zu einem einzigen
# Schreibvorgang statt vielen). MIN_SAVE_DELAY ist hart erzwungen (0.3s) --
# darunter waere der Debounce faktisch wirkungslos. Ueber MAX_SAVE_DELAY
# hinaus (harte Obergrenze) ist nichts sinnvoll konfigurierbar.
# Fensterschliessen/Planwechsel/Feld verlassen flushen sofort, unabhaengig
# von dieser Verzoegerung.
DEFAULT_SAVE_DELAY = 2.0
MIN_SAVE_DELAY = 0.3
MAX_SAVE_DELAY = 30.0

# Frist, bevor ein geleerter Name wirklich gespeichert wird, wenn die Person Daten
# traegt (Farbpunkte, Notizen, Symbole, Noten): ohne Namen verschwinden diese
# (Invariante "Personendaten nur an benannten Tischen"). Bis dahin warnt das
# Detail-Panel; ein neuer Name hebt das Loeschen auf. Plan-/Programmschluss
# fuehren es sofort aus.
DEFAULT_NAME_CLEAR_DELAY = 30.0
MIN_NAME_CLEAR_DELAY = 5.0
MAX_NAME_CLEAR_DELAY = 600.0


def parse_name_clear_delay(value: object) -> float:
    """Einzige Regel für gültige Löschfristen nach geleertem Namen (Datei und Dialog).

    Args:
        value: Rohwert (Zahl oder Text); ungültig = Standard.

    Returns:
        Sekunden, begrenzt auf ``MIN_NAME_CLEAR_DELAY``..``MAX_NAME_CLEAR_DELAY``.
    """
    try:
        parsed = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        parsed = DEFAULT_NAME_CLEAR_DELAY
    return max(MIN_NAME_CLEAR_DELAY, min(MAX_NAME_CLEAR_DELAY, parsed))


@dataclass(frozen=True)
class KartographSettings:
    """Typisierte, persistente Kartograph-Einstellungen.

    Ersetzt das vormals freie Dict aus ``JsonSettingsRepository.load_settings()``.
    """

    plans_dir: str = ""
    theme: str = DEFAULT_THEME_KEY
    canvas_radius: int = DEFAULT_CANVAS_RADIUS
    symbol_strength: int = DEFAULT_SYMBOL_STRENGTH
    viewport_follow_buffer: int = DEFAULT_VIEWPORT_FOLLOW_BUFFER
    name_format: str = DEFAULT_NAME_FORMAT
    disambiguate_colliding_names: bool = False
    grid_visible_symbols: tuple[str, ...] = field(default_factory=tuple)  # nur noch gelesen (Altformat)
    grid_hidden_symbols: tuple[str, ...] | None = None  # None = noch nie im neuen Format gespeichert
    details_overlay_position: str = DEFAULT_DETAILS_OVERLAY_POSITION
    tablegroup_overlay_position: str = DEFAULT_TABLEGROUP_OVERLAY_POSITION
    sitzplan_popup_delay: int = DEFAULT_SITZPLAN_POPUP_DELAY
    save_delay: float = DEFAULT_SAVE_DELAY
    name_clear_delay: float = DEFAULT_NAME_CLEAR_DELAY
    show_archived_plans: bool = False
    hide_snapshot_delete_confirm: bool = False
    # Zuletzt gewählter Wert der Checkbox "Abwesende ohne Abgabe ebenfalls mit X" (Abgaben zählen).
    submission_mark_absent: bool = False
    # Sichtbare Bereiche der Datenansicht je plan_id (Regeln in data_view_areas; fehlt = Vorgabe).
    data_view_areas: dict[str, tuple[DataArea, ...]] = field(default_factory=dict)
    # Schrift aller Textfelder als Rohwerte (None = nicht gesetzt; Normalisierung in bw-gui).
    text_font_family: str | None = None
    text_font_size: int | None = None
    # Export-Einstellungen als Rohwerte (None = nicht gesetzt; Normalisierung in bw-gui).
    export_open_after: bool | None = None
    export_locked_target_policy: str | None = None

    def with_data_view_areas(self, plan_id: str, areas: tuple[DataArea, ...]) -> "KartographSettings":
        """Kopie mit neuer Bereichsauswahl für *plan_id* (übrige Pläne unverändert).

        Args:
            plan_id: ID des Plans.
            areas: Sichtbare Bereiche (werden normalisiert).

        Returns:
            Neue Einstellungen.
        """
        stored = {**self.data_view_areas, plan_id: normalize_visible_areas(areas)}
        return dataclasses.replace(self, data_view_areas=stored)

    @classmethod
    def from_dict(cls, payload: dict) -> "KartographSettings":
        """Erstellt ``KartographSettings`` aus einem rohen Settings-Dict.

        Ungültige oder fehlende Werte werden defensiv durch Standardwerte
        ersetzt; das Theme wird nicht gegen die GUI-Theme-Registry validiert
        (das bleibt Aufgabe der GUI), nur grob in einen String normalisiert.

        Args:
            payload: Rohes Dict, z. B. aus ``SettingsRepository.load_settings()``.

        Returns:
            Validiertes ``KartographSettings``-Objekt.
        """
        if not isinstance(payload, dict):
            payload = {}

        def _int(value: object, default: int, *, minimum: int, maximum: int) -> int:
            try:
                parsed = int(value)  # type: ignore[arg-type]
            except (TypeError, ValueError):
                parsed = default
            return max(minimum, min(maximum, parsed))

        def _float(value: object, default: float, *, minimum: float, maximum: float) -> float:
            try:
                parsed = float(value)  # type: ignore[arg-type]
            except (TypeError, ValueError):
                parsed = default
            return max(minimum, min(maximum, parsed))

        def _str(value: object, default: str, *, options: tuple[str, ...] | None = None) -> str:
            text = str(value or "").strip()
            if not text:
                return default
            if options is not None and text not in options:
                return default
            return text

        def _bool(value: object, default: bool) -> bool:
            if isinstance(value, bool):
                return value
            if value is None:
                return default
            return str(value).strip().lower() in {"1", "true", "yes", "y", "on", "ja"}

        def _symbol_keys(value: object) -> tuple[str, ...] | None:
            """Symbolschlüssel-Liste (umbenannte Altschlüssel kanonisiert, ohne Dubletten); ``None`` ohne Liste."""
            if not isinstance(value, list):
                return None
            return tuple(dict.fromkeys(canonical_symbol_name(str(item).strip()) for item in value if str(item).strip()))

        grid_visible_symbols = _symbol_keys(payload.get("grid_visible_symbols")) or ()
        grid_hidden_symbols = _symbol_keys(payload.get("grid_hidden_symbols"))
        raw_font_family = payload.get("text_font_family")
        raw_font_size = payload.get("text_font_size")
        raw_open_after = payload.get("export_open_after")
        raw_lock_policy = payload.get("export_locked_target_policy")

        return cls(
            plans_dir=str(payload.get("plans_dir") or ""),
            theme=_str(payload.get("theme"), DEFAULT_THEME_KEY),
            canvas_radius=_int(payload.get("canvas_radius"), DEFAULT_CANVAS_RADIUS, minimum=MIN_CANVAS_RADIUS, maximum=MAX_CANVAS_RADIUS),
            symbol_strength=_int(payload.get("symbol_strength"), DEFAULT_SYMBOL_STRENGTH, minimum=0, maximum=2),
            viewport_follow_buffer=_int(payload.get("viewport_follow_buffer"), DEFAULT_VIEWPORT_FOLLOW_BUFFER, minimum=0, maximum=5),
            name_format=_str(
                payload.get("name_format") or payload.get("grid_name_format"),
                DEFAULT_NAME_FORMAT,
                options=NAME_FORMAT_OPTIONS,
            ),
            disambiguate_colliding_names=_bool(payload.get("disambiguate_colliding_names"), False),
            grid_visible_symbols=grid_visible_symbols,
            grid_hidden_symbols=grid_hidden_symbols,
            details_overlay_position=_str(payload.get("details_overlay_position"), DEFAULT_DETAILS_OVERLAY_POSITION, options=("left", "right", "bottom")),
            tablegroup_overlay_position=_str(payload.get("tablegroup_overlay_position"), DEFAULT_TABLEGROUP_OVERLAY_POSITION, options=("left", "right", "bottom")),
            sitzplan_popup_delay=_int(payload.get("sitzplan_popup_delay"), DEFAULT_SITZPLAN_POPUP_DELAY, minimum=1, maximum=30),
            # "save_delay" ersetzt das fruehere, nur namensbezogene "name_save_delay"
            # (jetzt auch fuer Noten-/Symbol-/Farb-Edits genutzt, s. _mixin_plan_save.py) —
            # alte Settings-Dateien lesen den frueheren Schluessel als Fallback, damit ein
            # bereits gesetzter Wert nicht stillschweigend auf den Standard zurueckfaellt.
            save_delay=_float(
                payload.get("save_delay", payload.get("name_save_delay")),
                DEFAULT_SAVE_DELAY,
                minimum=MIN_SAVE_DELAY,
                maximum=MAX_SAVE_DELAY,
            ),
            name_clear_delay=parse_name_clear_delay(payload.get("name_clear_delay")),
            show_archived_plans=_bool(payload.get("show_archived_plans"), False),
            hide_snapshot_delete_confirm=_bool(payload.get("hide_snapshot_delete_confirm"), False),
            submission_mark_absent=_bool(payload.get("submission_mark_absent"), False),
            data_view_areas=parse_stored_areas(payload.get("data_view_areas")),
            text_font_family=raw_font_family.strip() if isinstance(raw_font_family, str) and raw_font_family.strip() else None,
            text_font_size=raw_font_size if isinstance(raw_font_size, int) and not isinstance(raw_font_size, bool) else None,
            export_open_after=raw_open_after if isinstance(raw_open_after, bool) else None,
            export_locked_target_policy=raw_lock_policy if isinstance(raw_lock_policy, str) else None,
        )

    def to_dict(self) -> dict:
        """Wandelt die Einstellungen in ein JSON-kompatibles Dict um.

        Returns:
            Dict, das via ``SettingsRepository.save_settings()`` persistiert werden kann.
        """
        return {
            "plans_dir": self.plans_dir,
            "theme": self.theme,
            "canvas_radius": self.canvas_radius,
            "symbol_strength": self.symbol_strength,
            "viewport_follow_buffer": self.viewport_follow_buffer,
            "name_format": self.name_format,
            "disambiguate_colliding_names": self.disambiguate_colliding_names,
            "grid_visible_symbols": list(self.grid_visible_symbols),
            "grid_hidden_symbols": None if self.grid_hidden_symbols is None else list(self.grid_hidden_symbols),
            "details_overlay_position": self.details_overlay_position,
            "tablegroup_overlay_position": self.tablegroup_overlay_position,
            "sitzplan_popup_delay": self.sitzplan_popup_delay,
            "save_delay": self.save_delay,
            "name_clear_delay": self.name_clear_delay,
            "show_archived_plans": self.show_archived_plans,
            "hide_snapshot_delete_confirm": self.hide_snapshot_delete_confirm,
            "submission_mark_absent": self.submission_mark_absent,
            "data_view_areas": dump_stored_areas(self.data_view_areas),
            "text_font_family": self.text_font_family,
            "text_font_size": self.text_font_size,
            "export_open_after": self.export_open_after,
            "export_locked_target_policy": self.export_locked_target_policy,
        }


def resolve_plans_dir(raw: str, default: Path) -> Path:
    """Liefert den konfigurierten Plan-Ordner, sonst *default*.

    Einzige Stelle, die "konfiguriert oder Standard" für den Plan-Ordner
    entscheidet — wird sowohl von der Handler-Schicht (mit
    ``KartographSettings.plans_dir``) als auch von GUI-Code (teils mit
    rohem Dialog-Text) genutzt, damit diese Logik nicht mehrfach dupliziert
    auseinanderlaufen kann.

    Args:
        raw: Roher, konfigurierter Ordnerpfad (leer, wenn nichts gesetzt ist).
        default: Fallback, falls *raw* leer ist.
    """
    text = (raw or "").strip()
    return Path(text) if text else default
