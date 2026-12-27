"""Theme-Mixin für das Kartograph-Hauptfenster.

Stellt das Anwenden und Umschalten von Themes bereit: Farben der klassischen
Tk-Widgets (Raster-Canvas, Planliste, Hover-Tooltips, Farbpunkt-Buttons). Die
ttk-Stile kommen ausschließlich von bw-gui.
"""

from __future__ import annotations

import dataclasses

from bw_gui.runtime import BwBaseWindow

from kartograph.adapters.gui.ui_theme import kartograph_theme, normalize_theme_key, theme_names
from kartograph.core.intents.view_intents import UpdateSettingsIntent


class ThemeMixin:
    """Mixin: Theme-Anwendung und Theme-Wechsel."""

    def _on_theme_changed(self) -> None:
        """Persistiert das in ``self.theme_var`` gewählte Theme über UpdateSettingsIntent (v4).

        ``apply_state`` erkennt die geänderte Einstellung im zurückgelaufenen
        ``AppState`` und wendet sie über ``BwBaseWindow.apply_theme()`` an
        (``self.theme_key`` ist eine schreibgeschützte Property der Shell) --
        diese Methode darf daher selbst nichts anwenden, sonst erkennt der
        Vergleich in ``apply_state`` keine Änderung mehr.
        """
        new_theme = normalize_theme_key(self.theme_var.get())
        self._controller.dispatch(UpdateSettingsIntent(
            settings=dataclasses.replace(self._controller.state.settings, theme=new_theme)
        ))

    def toggle_theme(self) -> None:
        """Rotiert zum nächsten Theme in der Reihenfolge von theme_names() (v4: UpdateSettingsIntent)."""
        names = theme_names()
        current_index = names.index(self.theme_key) if self.theme_key in names else 0
        next_theme = names[(current_index + 1) % len(names)]
        if self.is_embedded:  # Schulpilot: switch the host's one theme, never store it as Kartograph's own
            self.apply_theme(next_theme)
            return
        self.theme_var.set(next_theme)
        self._on_theme_changed()

    def apply_theme(self, theme_key: str | None = None) -> None:
        """Wechselt Theme und synchronisiert alle kartograph-spezifischen Flächen.

        Accepts an optional theme_key for BwBaseWindow compatibility (View menu radio).
        When called without arguments, re-applies the shell's current self.theme_key
        (``apply_state`` handles its own theme-change branch directly instead, so it
        does not re-trigger the persist step in this method).

        Stored only when the theme really changes: bw-gui's ``apply_appearance_settings``
        re-applies the *same* theme after a new theme intensity, also from
        ``_sync_appearance`` inside ``apply_state``; persisting there would dispatch
        re-entrantly in the middle of ``apply_state``.
        """
        if theme_key is not None:
            theme_key = normalize_theme_key(theme_key)
            changed = theme_key != self.theme_key
            BwBaseWindow.apply_theme(self, theme_key)  # updates self.theme_key via the shell
            self.theme_var.set(self.theme_key)
            if changed and not self.is_embedded:  # embedded the theme is the host's, never stored as Kartograph's own
                self._settings_theme_seen = self.theme_key  # already applied: apply_state need not repeat it
                self._on_theme_changed()  # persists via UpdateSettingsIntent
        else:
            BwBaseWindow.apply_theme(self, self.theme_key)
        self._apply_kartograph_theme()

    def _apply_kartograph_theme(self) -> None:
        """Färbt Kartographs eigene Nicht-ttk-Widgets im aktuellen Theme.

        ttk-Stile setzt Kartograph nicht selbst: Grundstile (``TFrame``, ``TLabel``,
        ``TButton``, ``TEntry``, ``Treeview`` …) und Flächen (``Panel.TFrame``,
        ``Toolbar.TFrame``) gehören bw-gui (``configure_ttk_theme`` über die Shell).
        Eingebettet teilen sich alle Module eines Schulpilot-Fensters einen
        Tk-Interpreter; eigene Werte für diese gemeinsamen Namen färbten sonst
        jedes andere Modul mit (bw-gui ``MODULE_HOST_CONTRACT.md``, Invariante 5).
        Die Flächen wählen die Rahmen schon beim Erzeugen (``_mixin_layout``,
        ``_mixin_layout_docs``, ``_mixin_details_layout``), damit die Labels darauf
        ihre Hintergrundfarbe von bw-gui ableiten.

        Übrig bleiben die klassischen Tk-Widgets mit Farben je Instanz: Raster-Canvas,
        Planliste, Hover-Tooltips und Farbpunkt-Buttons.
        """
        theme = kartograph_theme(self.theme_key)

        self.canvas.configure(bg=theme["bg_surface"])
        # Scrollbars färben sich selbst (bw-gui-Primitive mit Theme-Listener).

        self.plan_listbox.configure(
            bg=theme["bg_panel"],
            fg=theme["fg_primary"],
            selectbackground=theme["accent"],
            selectforeground=theme["fg_on_accent"],
            highlightbackground=theme["border"],
            highlightcolor=theme["focus_ring"],
            borderwidth=1,
            relief="solid",
        )

        shared_theme_key = self._shared_menu_theme_key()
        active_tooltips: list[object] = []
        for tooltip in self._hover_tooltips:
            owner = getattr(tooltip, "widget", None)
            if owner is None:
                continue
            try:
                if not int(owner.winfo_exists()):
                    continue
            except Exception:
                continue
            if hasattr(tooltip, "theme_key"):
                setattr(tooltip, "theme_key", shared_theme_key)
            active_tooltips.append(tooltip)
        self._hover_tooltips = active_tooltips

        self._apply_color_button_theme()

    def _apply_color_button_theme(self) -> None:
        """Passt Hintergrundfarben aller Farbpunkt-Buttons an das aktuelle Theme an."""
        theme = kartograph_theme(self.theme_key)
        for button in self._color_marker_buttons:
            button.configure(
                bg=theme["bg_panel"],
                activebackground=theme["accent_soft"],
                activeforeground=theme["fg_primary"],
                highlightbackground=theme["border"],
                bd=1,
            )
