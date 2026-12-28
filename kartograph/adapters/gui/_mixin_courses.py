"""Kurse im Hauptfenster: Kursleiste, Dialog „Neuer Kurs“ und „Kurs entfernen“ (Mixin).

Die Kursleiste steht in der Raster- und in der Datenansicht (beide haben eine
eigene Werkzeugleiste) und zeigt dieselben Variablen: Name der Lerngruppe,
gewählter Kurs, Knopf für einen neuen. Was gewählt ist, steht nur im
``AppState.active_course``; die Leiste folgt über ``_sync_course_bar``.
"""

from __future__ import annotations

from datetime import date

from kartograph.adapters.gui._local_keys import ENTER, bind_action, dialog_keys
from kartograph.adapters.gui.dialog_services import messagebox
from kartograph.adapters.gui.ui_intents import UiIntent
from kartograph.core.domain.plan_course import PlanCourse
from kartograph.core.intents.course_intents import AddCourseIntent, RemoveCourseIntent, SelectCourseIntent
from kartograph.core.usecases.course_usecases import sorted_courses, suggested_grade_level
from stammbuch.learning_group import parse_grade_level
from stammbuch.school_term import SchoolTerm
from stammbuch.subjects import COURSE_SUBJECT_TO_SHORT
from bw_gui.runtime import on_combobox_select, release_focus_after_list, ui
from bw_gui.runtime import widgets as tui
from bw_gui.widgets import RadioGroup

_NO_COURSE_CHOICE = "Nur Sitzplan"
_OLD_FORMAT_CHOICE = "Ohne Kurs (alter Plan)"
_EMPTY_TEMPLATE = "Leer beginnen"


def term_label(term: SchoolTerm) -> str:
    """Halbjahr für Menschen, z. B. ``26-2 (1. Halbjahr 2026/27)``.

    Args:
        term: Halbjahr eines Kurses.
    """
    return f"{term} ({term.school_half}. Halbjahr {term.school_year})"


class CoursesMixin:
    """Mixin: Kurs wählen, anlegen und entfernen."""

    def _init_course_bar_state(self) -> None:
        """Legt die Variablen und Listen an, die beide Kursleisten teilen (vor dem Layout)."""
        self.plan_name_var = ui.StringVar(value="")
        self._course_choice_var = ui.StringVar(value="")
        self._course_choices: list[PlanCourse | None] = [None]
        self._course_boxes: list[tui.Combobox] = []
        self._course_buttons: list[tui.Button] = []

    def _build_course_bar(self, parent: ui.Widget) -> None:
        """Baut Name der Lerngruppe, Kursauswahl und „Neuer Kurs“ rechts in *parent*.

        Vor den Knöpfen gepackt: Reicht die Fensterbreite nicht, fehlen eher
        Symbolknöpfe (alle auch im Menü) als die Auswahl des Kurses.

        Args:
            parent: Fertig bestückte Werkzeugleiste der Raster- oder der Datenansicht.
        """
        bar = tui.Frame(parent, style="Toolbar.TFrame")
        bar.pack(side="right", padx=(8, 14), before=parent.pack_slaves()[0])
        tui.Label(bar, textvariable=self.plan_name_var).pack(side="left", padx=(0, 8))
        box = tui.Combobox(bar, textvariable=self._course_choice_var, state="readonly", width=20)
        box.pack(side="left", padx=(0, 6))
        on_combobox_select(box, lambda change: self._on_course_picked(change.index))
        release_focus_after_list(box)
        self._attach_hover_help(box, label="Kurs wählen: Noten und Tagesdoku gehören zum gewählten Kurs")
        button = self._create_toolbar_shortcut_button(
            bar, icon_key="new_course", icon="＋", intent=UiIntent.NEW_COURSE, label="Neuen Kurs anlegen", padx=(0, 0)
        )
        self._course_boxes.append(box)
        self._course_buttons.append(button)

    def _on_course_picked(self, index: int | None) -> None:
        """Wechselt den Kurs; offene Eingaben gehören zum bisherigen und werden vorher gespeichert.

        Args:
            index: Zeile der Auswahlliste.
        """
        if self.current_plan is None or index is None or index >= len(self._course_choices):
            return
        self._commit_pending_edits()
        self._controller.dispatch(SelectCourseIntent(course=self._course_choices[index]))

    def _sync_course_bar(self) -> None:
        """Zeigt Lerngruppe, Kurse und Auswahl des offenen Plans in beiden Kursleisten."""
        plan = self.current_plan
        if plan is None:
            self.plan_name_var.set("")
            return
        waiting = len(plan.members_without_seat)
        self.plan_name_var.set(f"{plan.meta.name} · {waiting} ohne Platz" if waiting else plan.meta.name)
        self._course_choices = [None, *sorted_courses(plan)]
        labels = [_NO_COURSE_CHOICE, *(course.label() for course in self._course_choices[1:])]
        if plan.group_id:
            self._course_choice_var.set(self.active_course.label() if self.active_course else _NO_COURSE_CHOICE)
        else:
            self._course_choice_var.set(_OLD_FORMAT_CHOICE)
        for box, button in zip(self._course_boxes, self._course_buttons):
            box.configure(values=labels, state="readonly" if plan.group_id else "disabled")
            button.state(["!disabled"] if plan.group_id else ["disabled"])

    def new_course_dialog(self) -> None:
        """Dialog „Neuer Kurs“: Fach, Stufe, Halbjahr und auf Wunsch der Aufbau eines anderen Kurses.

        Aus der Planliste heraus wird zuerst die markierte Lerngruppe geöffnet. Eine
        ungültige Eingabe hält den Dialog offen und nennt den Grund.
        """
        plan = self._open_plan_for_course_action()
        if plan is None:
            return
        if not plan.group_id:
            self.status_var.set("Dieser Plan ist noch keiner Lerngruppe zugeordnet")
            return
        existing = sorted_courses(plan)
        dialog = self._create_overlay_dialog(f"Neuer Kurs für {plan.meta.name}", "380x400")
        frame = tui.Frame(dialog)
        frame.pack(fill="both", expand=True, padx=12, pady=12)

        subject_var = ui.StringVar(value=existing[0].subject_short if existing else "")
        subjects = RadioGroup(
            frame, title="Fach", variable=subject_var,
            options=[(short, name) for name, short in COURSE_SUBJECT_TO_SHORT.items()],
        )
        subjects.pack(anchor="w", pady=(0, 10))
        grade_level = suggested_grade_level(plan)
        grade_var = ui.StringVar(value="" if grade_level is None else str(grade_level))
        tui.Label(frame, text="Stufe").pack(anchor="w")
        tui.Entry(frame, textvariable=grade_var, width=6).pack(anchor="w", pady=(2, 10))
        current_term = SchoolTerm.containing(date.today())
        terms = {term_label(term): term for term in (current_term.shifted(step) for step in (-1, 0, 1))}
        term_var = ui.StringVar(value=term_label(current_term))
        tui.Label(frame, text="Halbjahr").pack(anchor="w")
        tui.Combobox(frame, textvariable=term_var, values=list(terms), state="readonly", width=30).pack(anchor="w", pady=(2, 10))
        templates = {_EMPTY_TEMPLATE: None} | {course.label(): course for course in existing}
        template_var = ui.StringVar(value=_EMPTY_TEMPLATE)
        if existing:
            tui.Label(frame, text="Notenspalten und Gewichtung übernehmen von").pack(anchor="w")
            tui.Combobox(frame, textvariable=template_var, values=list(templates), state="readonly", width=30).pack(
                anchor="w", pady=(2, 10)
            )
        error_var = ui.StringVar()
        tui.Label(frame, textvariable=error_var, style="Error.TLabel").pack(anchor="w")

        def confirm() -> None:
            course = PlanCourse(subject_var.get(), terms[term_var.get()])
            if not course.is_assigned:
                error_var.set("Bitte wähle ein Fach.")
                return
            try:
                level = parse_grade_level(grade_var.get())
            except ValueError as error:
                error_var.set(str(error))
                return
            if self.current_plan.has_course(course):
                error_var.set(f"Den Kurs {course.label()} gibt es schon.")
                return
            dialog.destroy()
            self._commit_pending_edits()
            self._controller.dispatch(
                AddCourseIntent(course=course, grade_level=level, template=templates[template_var.get()])
            )

        bind_action(dialog_keys(dialog), ENTER, confirm, binding_id="dialog.confirm")
        self._build_grade_dialog_buttons(frame, dialog, confirm)
        self._focus_overlay_widget(dialog, subjects.first_button)

    def remove_course_dialog(self) -> None:
        """Entfernt den gewählten Kurs (Editor) oder den markierten (Planliste) nach Rückfrage.

        Aus der Planliste heraus bleibt danach der Sitzplan der Lerngruppe offen,
        damit Strg+Z den Kurs zurückholt.
        """
        if self.current_plan is None:
            entry = self._selected_plan_list_entry()
            name, course = (entry.name, entry.course) if entry else ("", None)
        else:
            name, course = self.current_plan.meta.name, self.active_course
        if course is None or not course.is_assigned:
            self.status_var.set("Bitte zuerst einen Kurs auswählen")
            return
        if not messagebox.askyesno(
            "Kurs entfernen",
            f"Kurs {course.label()} aus {name} entfernen?\n\n"
            "Alle Noten und die ganze Tagesdoku dieses Kurses werden gelöscht. Sitzplan, Notizen und andere Kurse bleiben.",
            parent=self,
        ):
            return
        if self._open_plan_for_course_action() is None:
            return
        self._commit_pending_edits()
        self._controller.dispatch(RemoveCourseIntent(course=course))

    def _open_plan_for_course_action(self):
        """Der offene Plan; aus der Planliste heraus wird die markierte Lerngruppe geöffnet.

        Returns:
            Offener Plan oder ``None`` (nichts markiert, archiviert oder nicht lesbar).
        """
        if self.current_plan is None:
            entry = self._selected_plan_list_entry()
            if entry is None:
                self.status_var.set("Bitte zuerst eine Lerngruppe anlegen")
                return None
            if entry.is_archived:
                self.status_var.set("Die Lerngruppe liegt im Archiv. Stelle sie zuerst wieder her.")
                return None
            self.open_plan(entry.path, entry.course)
        return self.current_plan
