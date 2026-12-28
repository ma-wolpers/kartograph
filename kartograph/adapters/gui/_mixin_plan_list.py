"""Plan-Listen-Mixin für das Kartograph-Hauptfenster (intent-basiert).

Die Liste zeigt je Lerngruppe eine Zeile und darunter ihre Kurse
(``build_plan_list``). Dieses Mixin füllt sie, hält die Markierung, öffnet
Pläne und legt neue Lerngruppen an.
"""

from __future__ import annotations

import time
from pathlib import Path

from kartograph.adapters.gui._local_keys import ENTER, bind_action, dialog_keys
from kartograph.adapters.gui.dialog_services import messagebox
from kartograph.adapters.gui.main_window_constants import LOGGER
from kartograph.application.app_state import PlanListEntry
from kartograph.application.plan_listing import build_plan_list
from kartograph.core.domain.plan_course import PlanCourse
from kartograph.core.domain.register import GROUP_KIND_LABELS, GroupKind
from kartograph.core.intents.plan_intents import CreatePlanIntent, OpenPlanIntent
from stammbuch.learning_group import normalize_group_name
from bw_gui.files import FileServiceError
from bw_gui.runtime import listbox_selection, ui
from bw_gui.runtime import widgets as tui
from bw_gui.widgets import RadioGroup

_EMPTY_LIST_HINT = "Noch keine Lerngruppe. Lege mit „Neue Lerngruppe“ (Strg+N) eine an."


class PlanListMixin:
    """Mixin: Planliste aktualisieren, Pläne öffnen und neu erstellen."""

    _list_problem: str = ""
    """Warum Lerngruppen in der Liste fehlen; gesetzt in ``refresh_plan_list``."""

    def refresh_plan_list(self) -> None:
        """Lädt alle Pläne aus dem Sitzplan-Ordner neu und aktualisiert die Listbox."""
        started = time.perf_counter()
        LOGGER.info("refresh_plan_list started")
        include_archived = self._controller.state.settings.show_archived_plans
        try:
            plan_list = build_plan_list(self.plan_repository, self.plans_dir, include_archived=include_archived)
        except Exception as exc:
            self.status_var.set(f"Planliste konnte nicht geladen werden: {exc}")
            LOGGER.exception("refresh_plan_list: list_plans failed")
            plan_list = []

        self._list_problem = self._register_problem()
        self._apply_plan_list(plan_list)
        LOGGER.info("refresh_plan_list finished in %.3fs with %d plans", time.perf_counter() - started, len(plan_list))

    def _register_problem(self) -> str:
        """Warum Lerngruppen in der Liste fehlen, falls das Register nicht lesbar ist; sonst leer."""
        try:
            self.plan_repository.load_register(self.plans_dir)
        except FileServiceError as error:
            return f"Lerngruppen können nicht angezeigt werden: {error}"
        return ""

    def _show_list_hint(self) -> None:
        """Zeigt über der Liste, warum etwas fehlt oder wie es losgeht, und fällige Löschfristen; sonst ist sie weg."""
        hint = self._list_problem or ("" if self._plan_index else _EMPTY_LIST_HINT)
        self.list_hint_var.set("\n".join(text for text in (hint, self._retention_hint) if text))
        if self.list_hint_var.get():
            self.list_hint_label.pack(side="top", anchor="w", pady=(0, 8), before=self.plan_listbox)
        else:
            self.list_hint_label.pack_forget()

    def _marked_plan_list_entry(self) -> PlanListEntry | None:
        """Markierte Zeile der Planliste oder ``None``."""
        marked = self.plan_listbox.curselection() if hasattr(self, "plan_listbox") else ()
        return self._plan_index[marked[0]] if marked and marked[0] < len(self._plan_index) else None

    def _ensure_list_selection(self, preferred_row: tuple[Path, PlanCourse | None] | None = None) -> None:
        """Stellt sicher, dass in der Planliste eine Zeile ausgewählt ist.

        Args:
            preferred_row: Plandatei und Kurs der gewünschten Zeile. Fehlt der Kurs
                inzwischen, wird die Lerngruppe markiert; fehlt beides (oder ``None``),
                bleibt die aktuelle Zeile, sonst die erste.
        """
        if not self._plan_index:
            return
        rows = [(entry.path, entry.course) for entry in self._plan_index]
        marked = self.plan_listbox.curselection()
        index = int(marked[0]) if marked else 0
        if preferred_row in rows:
            index = rows.index(preferred_row)
        elif preferred_row is not None and (preferred_row[0], None) in rows:
            index = rows.index((preferred_row[0], None))
        index = min(index, len(rows) - 1)
        listbox_selection.set(self.plan_listbox, [index])
        self.plan_listbox.activate(index)
        self.plan_listbox.see(index)

    def open_selected_plan_from_list(self) -> None:
        """Öffnet die markierte Zeile: eine Lerngruppe zeigt nur den Sitzplan, ein Kurs auch sein Notenbuch."""
        self._ensure_list_selection()
        entry = self._marked_plan_list_entry()
        if entry is not None:
            self.open_plan(entry.path, entry.course)

    def open_plan(self, plan_path: Path, course: PlanCourse | None = None) -> None:
        """Lädt einen Sitzplan und wechselt in die Rasteransicht.

        Args:
            plan_path: Dateipfad des zu ladenden Sitzplans.
            course: Kurs, dessen Notenbuch gewählt sein soll; ``None`` zeigt nur den Sitzplan.
        """
        started = time.perf_counter()
        LOGGER.info("open_plan started: %s", plan_path)

        self._commit_pending_edits(final=True)
        self._flush_pending_plan_save()

        # Pre-load for out-of-bounds check
        try:
            plan = self.plan_repository.load_plan(plan_path)
        except Exception as exc:
            LOGGER.exception("open_plan failed while loading %s", plan_path)
            messagebox.showerror("Fehler beim Öffnen", str(exc))
            return

        out_of_bounds = self._count_out_of_bounds_desks(plan)
        if out_of_bounds > 0:
            messagebox.showwarning(
                "Plan nur teilweise darstellbar",
                f"{out_of_bounds} Schülertische liegen außerhalb des aktuellen Canvas-Bereichs (+/-{self.canvas_radius}) und können nicht angezeigt werden.",
                parent=self,
            )

        self._controller.dispatch(OpenPlanIntent(plan_path=plan_path, course=course))
        # Immer nur ein modaler Dialog: Kürzelkonflikte erscheinen sonst beim nächsten Öffnen.
        if not self._report_grade_conflicts():
            self._report_custom_shortcut_conflicts()
        LOGGER.info("open_plan finished in %.3fs", time.perf_counter() - started)

    def create_new_plan_dialog(self) -> None:
        """Dialog „Neue Lerngruppe“: Name und Art; ihr Sitzplan wird danach geöffnet.

        Ob der Name frei ist, wird vor dem Dispatch geprüft: Eine Ausnahme des
        Handlers erreichte diesen Aufrufer nie.
        """
        dialog = self._create_overlay_dialog("Neue Lerngruppe", "360x270")
        frame = tui.Frame(dialog)
        frame.pack(fill="both", expand=True, padx=12, pady=12)
        tui.Label(frame, text="Name (z. B. gr6)").pack(anchor="w")
        name_var = ui.StringVar()
        name_entry = tui.Entry(frame, textvariable=name_var)
        name_entry.pack(fill="x", pady=(2, 10))
        kind_var = ui.StringVar(value=GroupKind.CLASS.value)
        RadioGroup(
            frame, title="Art", variable=kind_var, options=[(kind.value, label) for kind, label in GROUP_KIND_LABELS.items()]
        ).pack(anchor="w", pady=(0, 10))
        error_var = ui.StringVar()
        tui.Label(frame, textvariable=error_var, style="Error.TLabel").pack(anchor="w")

        def confirm() -> None:
            try:
                name = normalize_group_name(name_var.get())
            except ValueError as error:
                error_var.set(str(error))
                return
            overwrite = False
            if self.plan_repository.new_plan_name_taken(self.plans_dir, name):
                choice = self._ask_overwrite_plan(dialog)
                if choice is None:
                    dialog.destroy()
                if not choice:
                    return
                overwrite = True
            dialog.destroy()
            self._commit_pending_edits(final=True)
            self._flush_pending_plan_save()
            self._controller.dispatch(CreatePlanIntent(name=name, overwrite=overwrite, kind=GroupKind(kind_var.get())))

        bind_action(dialog_keys(dialog), ENTER, confirm, binding_id="dialog.confirm")
        self._build_grade_dialog_buttons(frame, dialog, confirm)
        self._focus_overlay_widget(dialog, name_entry)

    def _ask_overwrite_plan(self, parent) -> bool | None:
        """Rückfrage, wenn der gewünschte Name schon vergeben ist (Neu, Umbenennen, Duplizieren).

        Args:
            parent: Fenster, über dem gefragt wird.

        Returns:
            ``True`` ersetzt den vorhandenen Plan, ``False`` fragt erneut nach dem
            Namen, ``None`` bricht ab.
        """
        return messagebox.askyesnocancel(
            "Name schon vergeben",
            "Für diese Lerngruppe existiert bereits ein Plan. Überschreiben?\n\n"
            "Sitzplan, Noten und Tagesdoku der vorhandenen Lerngruppe gehen dabei verloren.",
            parent=parent,
        )
