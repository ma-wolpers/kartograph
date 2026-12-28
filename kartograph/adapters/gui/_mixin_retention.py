"""Löschfristen im Hauptfenster: Hinweis über der Planliste, Dialog, Einstellungen, Tischvorlagen (Mixin).

Felder und Dialog kommen aus bw-gui (``RETENTION_CONTRACT.md``), Regel und
Standardwerte aus ``stammbuch.retention``; ``KartographSettings.retention`` hält nur
Rohwerte. Im Schulpiloten entscheidet dessen eine Einstellung
(``effective_retention_settings``), der Abschnitt entfällt dann hier.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date

from stammbuch.retention import Deferral, Remainder, RetentionPolicy
from stammbuch.retention_texts import hint, nothing_due

from kartograph.adapters.gui._local_keys import ENTER, bind_action, dialog_keys
from kartograph.adapters.gui.dialog_services import messagebox
from kartograph.adapters.gui.main_window_constants import LOGGER
from kartograph.adapters.gui.retention_texts import NOTICE, SCRAMBLED_NOTICE, dialog_items
from kartograph.core.intents.retention_intents import ApplySeatingTemplateIntent, RunRetentionIntent
from bw_gui.dialogs import RETENTION_KEYS, RetentionDialogService, retention_settings_section
from bw_gui.dialogs import SettingsSectionSpec as SharedSettingsSectionSpec
from bw_gui.files import FileServiceError
from bw_gui.runtime import ui
from bw_gui.runtime import widgets as tui
from bw_gui.widgets import RadioGroup, ScrollableFrame


class RetentionMixin:
    """Mixin: Löschfristen anzeigen, entscheiden und einstellen."""

    _retention_hint: str = ""
    """Zeile über der Planliste, solange etwas fällig oder angekündigt ist."""

    # --- Einstellungen ------------------------------------------------------

    def _retention_sections(self) -> tuple[SharedSettingsSectionSpec, ...]:
        """Abschnitt „Löschfristen“; keiner, wenn das umgebende Fenster darüber entscheidet."""
        if not self.owns_retention_settings:
            return ()
        return (retention_settings_section(defaults=RetentionPolicy().to_settings()),)

    def _retention_dialog_values(self) -> dict[str, object]:
        """Gespeicherte Werte, ergänzt um die Standardwerte."""
        return {**RetentionPolicy().to_settings(), **self._controller.state.settings.retention}

    def _retention_from_payload(self, payload: Mapping[str, object]) -> dict[str, object]:
        """Fristen aus dem Dialogergebnis; ohne den Abschnitt bleiben die gespeicherten.

        Args:
            payload: Ergebnis des Einstellungsdialogs.

        Raises:
            ValueError: Eine Angabe ist unbrauchbar; der Text ist für die Oberfläche.
        """
        taken = {key: payload[key] for key in RETENTION_KEYS if key in payload}
        return RetentionPolicy.from_settings(taken).to_settings() if taken else self._controller.state.settings.retention

    def _retention_policy(self) -> RetentionPolicy:
        """Geltende Fristen, im Schulpiloten dessen Einstellung.

        Raises:
            ValueError: Die gespeicherten Werte sind unbrauchbar.
        """
        return RetentionPolicy.from_settings(self.effective_retention_settings(self._controller.state.settings.retention))

    # --- Hinweis und Dialog -------------------------------------------------

    def _check_retention(self) -> None:
        """Beendet unterbrochene Löschläufe und aktualisiert den Hinweis über der Planliste.

        Läuft beim Start, nach jedem Löschlauf und nach geänderten Einstellungen. Ein
        Fehler steht in derselben Zeile; er hält das Programm nicht auf.
        """
        try:
            finished = self._controller.retention.resume(self.plans_dir, date.today())
            overview = self._controller.retention.overview(self.plans_dir, self._retention_policy(), date.today())
            self._retention_hint = hint(item.status for item in overview.items)
        except (FileServiceError, ValueError) as error:
            LOGGER.exception("_check_retention failed")
            finished, self._retention_hint = 0, f"Löschfristen konnten nicht geprüft werden: {error}"
        if finished:
            self.refresh_plan_list()
            self.status_var.set("Ein unterbrochener Löschlauf wurde beendet")
        self._show_list_hint()

    def retention_dialog(self) -> None:
        """Zeigt fällige und angekündigte Einträge und führt die Entscheidungen aus."""
        self._commit_pending_edits(final=True)
        self._flush_pending_plan_save()
        today = date.today()
        try:
            policy = self._retention_policy()
            self._controller.retention.resume(self.plans_dir, today)
            overview = self._controller.retention.overview(self.plans_dir, policy, today)
        except (FileServiceError, ValueError) as error:
            messagebox.showerror("Löschfristen", str(error), parent=self)
            return
        items = dialog_items(overview.items, overview.names_in_titles, policy, today)
        unreadable = f"Nicht lesbar und deshalb nicht geprüft: {', '.join(overview.unreadable)}. " if overview.unreadable else ""
        if not items:
            messagebox.showinfo("Löschfristen", unreadable + nothing_due(item.status for item in overview.items), parent=self)
            return
        decision = RetentionDialogService().ask(
            "Löschfristen",
            items,
            check_deferral=lambda _key, until, reason: Deferral.decided_on(today, until, reason),
            notice=unreadable + NOTICE + (SCRAMBLED_NOTICE if policy.remainder is Remainder.SCRAMBLED else ""),
            parent=self,
        )
        if decision is None:
            return
        if decision.delete:
            self._docs_copied_entry = None
        self._controller.dispatch(
            RunRetentionIntent(
                policy=policy,
                today=today,
                delete=decision.delete,
                defer={key: Deferral.decided_on(today, *answer) for key, answer in decision.defer.items()},
            )
        )
        self._check_retention()

    # --- Tischvorlagen ------------------------------------------------------

    def seating_template_dialog(self) -> None:
        """Übernimmt eine leere Tischanordnung aus einem früheren Löschlauf in den offenen Sitzplan."""
        if self.current_plan is None or not self.current_plan.group_id:
            self.status_var.set("Bitte zuerst eine Lerngruppe öffnen")
            return
        try:
            templates = self._controller.retention.seating_templates(self.plans_dir)
        except FileServiceError as error:
            self.status_var.set(f"Tischvorlagen nicht lesbar: {error}")
            return
        if not templates:
            self.status_var.set("Noch keine Tischvorlage. Sie entsteht, wenn eine Lerngruppe nach Ablauf der Frist gelöscht wird.")
            return
        dialog = self._create_overlay_dialog("Tischanordnung übernehmen", "380x360")
        frame = tui.Frame(dialog)
        frame.pack(fill="both", expand=True, padx=12, pady=12)
        buttons = tui.Frame(frame)
        buttons.pack(side="bottom", fill="x")
        choice = ui.StringVar(value="0")
        scroll = ScrollableFrame(frame)
        scroll.pack(fill="both", expand=True)
        options = [(str(number), template.label()) for number, template in enumerate(templates)]
        RadioGroup(scroll.content, options=options, variable=choice).pack(anchor="w")

        def confirm() -> None:
            dialog.destroy()
            self._commit_pending_edits()
            self._controller.dispatch(ApplySeatingTemplateIntent(template=templates[int(choice.get())]))

        bind_action(dialog_keys(dialog), ENTER, confirm, binding_id="dialog.confirm")
        self._build_grade_dialog_buttons(buttons, dialog, confirm)
        self._focus_overlay_widget(dialog, scroll.content)
