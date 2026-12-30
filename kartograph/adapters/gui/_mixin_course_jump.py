"""Springen zwischen Sitzplan und Kurs (Schulpilot): Knopf „Kursplan“ und das Sprungziel ``show_course`` (Mixin).

Zwei Richtungen, beide nur im Schulpilot (Vorlage ``schulpilot/docs/DATENMODELL.md``,
„Springen“):

* **Sitzplan → Kurs:** Ist die Andockstelle ``CoursePlannerLink`` eingesteckt, steht in
  der Kursleiste der Knopf „Kursplan“ (Navigation, also getönt) und im Datei-Menü
  „Kurs im Kursplaner öffnen“. Gesprungen wird mit der Lerngruppe und dem gewählten
  Kurs; ohne gewählten Kurs entscheidet der Kursplaner unter den Kursen der Gruppe.
* **Kurs → Sitzplan:** ``show_course`` ist das Sprungziel, das ``kartograph.gui_module.open_course``
  ruft. Gesucht wird nur in der schon geladenen Planliste (``_plan_index``), es wird
  nichts neu gelesen (Laufzeit im Schulpilot). Verglichen wird über stammbuch
  (``CourseKey``, ``group_name_key``), nie über den Text.
"""

from __future__ import annotations

from stammbuch.course_key import CourseKey
from stammbuch.learning_group import group_name_key

from bw_gui.menu import MenuItem as SharedMenuItem
from bw_gui.runtime import widgets as tui
from kartograph.adapters.gui.dialog_services import messagebox
from kartograph.adapters.gui.ui_intents import UiIntent
from kartograph.application.app_state import PlanListEntry
from kartograph.core.ports.course_planner import CoursePlannerLink

_TITLE = "Kartograph"
_MENU_LABEL = "Kurs im Kursplaner öffnen"
_OLD_PLAN = "Alter Plan ohne Lerngruppe: erst in eine Lerngruppe übernehmen (Menü Datei), dann geht es zum Kurs."


class CourseJumpMixin:
    """Mixin: Knopf und Menüeintrag zum Kursplaner, Sprungziel aus dem Kursplaner."""

    _course_planner: CoursePlannerLink | None = None

    def _build_course_jump_button(self, bar) -> None:
        """Setzt „Kursplan“ in die Kursleiste *bar*; allein gestartet (keine Andockstelle) gibt es ihn nicht.

        Args:
            bar: Rahmen der Kursleiste (`CoursesMixin._build_course_bar`).
        """
        if self._course_planner is None:
            return
        button = tui.Button(
            bar, text="Kursplan", style="Action.Tinted.TButton", command=lambda: self._handle_intent(UiIntent.OPEN_IN_COURSE_PLANNER)
        )
        button.pack(side="left", padx=(6, 0))
        self._attach_hover_help(button, label="Den gewählten Kurs im Kursplaner öffnen")

    def _course_jump_menu_items(self) -> tuple[SharedMenuItem, ...]:
        """Der Menüeintrag zum Kursplaner, nur wenn die Andockstelle eingesteckt ist."""
        if self._course_planner is None:
            return ()
        return (SharedMenuItem(type="command", label=_MENU_LABEL, command=lambda: self._handle_intent(UiIntent.OPEN_IN_COURSE_PLANNER)),)

    def open_course_in_planner(self) -> None:
        """Springt mit Lerngruppe und gewähltem Kurs des offenen Plans zum Kursplaner.

        Offene Eingaben werden vorher übernommen (wie bei jedem Wechsel). Ohne offenen
        Plan oder bei einem alten Plan ohne Lerngruppe sagt die Statuszeile, warum nichts geschieht.
        """
        plan = self.current_plan
        if self._course_planner is None:
            return
        if plan is None:
            self.status_var.set("Erst eine Lerngruppe öffnen")
            return
        if not plan.group_id:
            self.status_var.set(_OLD_PLAN)
            return
        self._commit_pending_edits()
        course = self.active_course
        key = course.key(plan.meta.name) if course is not None and course.is_assigned else None
        self._course_planner.open_course(plan.meta.name, key)

    def show_course(self, key: CourseKey) -> None:
        """Sprungziel aus dem Kursplaner: öffnet den Sitzplan der Lerngruppe mit dem Notenbuch dieses Kurses.

        * Notenbuch des Kurses vorhanden: Plan mit diesem Kurs.
        * Nur die Lerngruppe vorhanden: ihr Sitzplan, dazu ein Hinweis in der Statuszeile.
        * Keine Lerngruppe dieses Namens in der Planliste: eine Meldung (archivierte stehen
          dort nur mit „Archivierte … anzeigen“), nie ein ähnlicher Treffer.

        Für den offenen Plan zählt sein Stand im Speicher, nicht die Planliste: Die liest
        Dateien und kennt einen gerade angelegten Kurs erst nach dem verzögerten Speichern.

        Args:
            key: Kursschlüssel aus dem Kursplaner, z. B. ``Mat gr6 26-2``.
        """
        if self._show_course_of_open_plan(key):
            return
        rows = [entry for entry in self._plan_index if not entry.is_old_format and group_name_key(entry.name) == group_name_key(key.group_name)]
        target = next((entry for entry in rows if _is_course(entry, key)), None)
        if target is not None:
            self.open_plan(target.path, target.course)
            self._note_archived(target)
            return
        group = next((entry for entry in rows if entry.course is None), None)
        if group is None:
            messagebox.showinfo(
                _TITLE,
                f"In der Planliste gibt es keine Lerngruppe „{key.group_name}“. Archivierte zeigt sie nur mit "
                "„Archivierte Sitzplaene anzeigen“ im Menü Ansicht.",
                parent=self,
            )
            return
        self.open_plan(group.path, None)
        self.status_var.set(_no_grade_book(key, group.name))
        self._note_archived(group)

    def _show_course_of_open_plan(self, key: CourseKey) -> bool:
        """Zeigt *key* im offenen Plan, wenn er zu dessen Lerngruppe gehört; ``False`` sonst.

        Sucht in den Notenbüchern des Plans im Speicher; fehlt das des Kurses, bleibt der
        Sitzplan offen, mit demselben Hinweis wie über die Planliste.
        """
        plan, path = self.current_plan, self.current_plan_path
        if plan is None or path is None or not plan.group_id:
            return False
        if group_name_key(plan.meta.name) != group_name_key(key.group_name):
            return False
        course = next(
            (book.course for book in plan.course_books if book.course.is_assigned and book.course.key(plan.meta.name).same_course(key)),
            None,
        )
        self.open_plan(path, course)
        if course is None:
            self.status_var.set(_no_grade_book(key, plan.meta.name))
        entry = next((entry for entry in self._plan_index if entry.path == path), None)
        if entry is not None:
            self._note_archived(entry)
        return True

    def _note_archived(self, entry: PlanListEntry) -> None:
        """Sagt in der Statuszeile, dass der geöffnete Plan im Archiv liegt (geöffnet, aber nicht still)."""
        if entry.is_archived:
            self.status_var.set(f"{entry.name} liegt im Archiv")


def _no_grade_book(key: CourseKey, group_name: str) -> str:
    """Hinweis der Statuszeile, wenn die Lerngruppe da ist, das Notenbuch des Kurses aber nicht."""
    return f"Kein Notenbuch für {key} – der Sitzplan von {group_name} ist offen"


def _is_course(entry: PlanListEntry, key: CourseKey) -> bool:
    """Ob die Zeile das Notenbuch des Kurses *key* ist (``CourseKey.same_course``: „GR6“ ist „gr6“)."""
    course = entry.course
    return course is not None and course.is_assigned and course.key(entry.name).same_course(key)
