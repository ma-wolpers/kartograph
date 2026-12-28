"""Assistent „In Lerngruppe übernehmen“: ein Fenster, bis zu vier Seiten.

Kurs → Sitzplan und Personen → Widersprüche → Übernehmen. Was entschieden ist und
was noch fehlt, weiß allein ``TakeoverDraft``; hier werden nur Felder gezeigt und
gelesen. Bis zum letzten Knopf wird nichts geschrieben.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date

from stammbuch.school_term import SchoolTerm

from kartograph.adapters.gui.course_fields import CourseFields
from kartograph.application.takeover_draft import TakeoverDraft
from kartograph.core.domain.register import GROUP_KIND_LABELS, GroupKind
from kartograph.core.domain.student_id import StudentId
from kartograph.core.intents.takeover_intents import TakeOverPlanIntent
from kartograph.core.usecases.course_usecases import grade_level_in_name
from kartograph.core.usecases.takeover_conflicts import KEEP, TAKE
from kartograph.core.usecases.takeover_suggestion import documented_days, suggest_group_name, suggest_subject
from bw_gui.runtime import on_combobox_select, ui
from bw_gui.runtime import widgets as tui
from bw_gui.widgets import RadioGroup, ScrollableFrame

_WRAP = 580
_PAST_TERMS = 4
"""Alte Pläne können aus früheren Halbjahren stammen."""
_UNDECIDED = "Bitte wählen …"
_NEW_PERSON = "Neue Person"


class TakeoverWizard:
    """Führt in einem vorhandenen Dialogfenster durch die Übernahme eines alten Plans."""

    def __init__(
        self,
        dialog: ui.Toplevel,
        draft: TakeoverDraft,
        *,
        close: Callable[[], None],
        take_over: Callable[[TakeOverPlanIntent], str],
    ) -> None:
        """Baut Rahmen, Knopfzeile und die erste Seite.

        Args:
            dialog: Leeres, modales Fenster.
            draft: Zwischenstand der Übernahme.
            close: Schließt das Fenster.
            take_over: Führt die Übernahme aus; liefert die Fehlermeldung oder leer.
        """
        self._draft = draft
        self._close = close
        self._take_over = take_over
        self._back_stack: list[Callable[[], None]] = []
        self._leave: Callable[[], None] = lambda: None
        self._next_page: Callable[[], None] = lambda: None

        outer = tui.Frame(dialog)
        outer.pack(fill="both", expand=True, padx=14, pady=14)
        buttons = tui.Frame(outer)
        buttons.pack(side="bottom", fill="x", pady=(10, 0))
        self.next_button = tui.Button(buttons, command=self.go_on)
        self.next_button.pack(side="right")
        self.back_button = tui.Button(buttons, text="Zurück", command=self.go_back)
        self.back_button.pack(side="right", padx=(0, 8))
        tui.Button(buttons, text="Abbrechen", command=close).pack(side="left")
        self._error_var = ui.StringVar(master=dialog)
        tui.Label(outer, textvariable=self._error_var, style="Error.TLabel", wraplength=_WRAP, justify="left").pack(
            side="bottom", anchor="w", pady=(8, 0)
        )
        self._title_var = ui.StringVar(master=dialog)
        tui.Label(outer, textvariable=self._title_var, style="SectionTitle.TLabel").pack(anchor="w", pady=(0, 10))
        self._page = tui.Frame(outer)
        self._page.pack(fill="both", expand=True)
        self._show_course_page()

    # -- Ablauf ---------------------------------------------------------

    def go_on(self) -> None:
        """Prüft die Seite; ist sie vollständig, folgt die nächste."""
        self._error_var.set("")
        shown = self._current
        try:
            self._leave()
        except ValueError as error:
            self._error_var.set(str(error))
            return
        self._back_stack.append(shown)
        self._next_page()

    def go_back(self) -> None:
        """Zeigt die vorige Seite; was schon entschieden ist, bleibt vorbelegt."""
        self._error_var.set("")
        if self._back_stack:
            self._back_stack.pop()()

    def _start_page(
        self, title: str, page: Callable[[], None], leave: Callable[[], None], next_page: Callable[[], None],
        *, button: str = "Weiter",
    ) -> tui.Frame:
        """Leert die Seite und setzt Titel, Prüfung und Nachfolger.

        Args:
            title: Überschrift.
            page: Methode, die diese Seite zeigt (Ziel von „Zurück“).
            leave: Übernimmt die Eingaben; ``ValueError`` hält die Seite offen.
            next_page: Nächste Seite.
            button: Text des Weiter-Knopfs.
        """
        for child in self._page.winfo_children():
            child.destroy()
        self._title_var.set(title)
        self._current, self._leave, self._next_page = page, leave, next_page
        self.next_button.configure(text=button)
        self.back_button.state(["!disabled"] if self._back_stack else ["disabled"])
        return self._page

    # -- Seite 1: Kurs --------------------------------------------------

    def _show_course_page(self) -> None:
        """Lerngruppe, Fach, Stufe und Halbjahr; vorbelegt aus Name und Tagesdoku des alten Plans."""
        draft, name = self._draft, self._draft.source.meta.name
        page = self._start_page(f"„{name}“ in eine Lerngruppe übernehmen", self._show_course_page, self._read_course, self._show_persons_page)
        groups = sorted((group.name for group in draft.register.groups), key=str.casefold)
        suggested = draft.group_name or suggest_group_name(name, groups)
        tui.Label(page, text="Lerngruppe (wählen oder neuen Namen eingeben)").pack(anchor="w")
        self._group_var = ui.StringVar(value=suggested)
        box = tui.Combobox(page, textvariable=self._group_var, values=groups, width=24)
        box.pack(anchor="w", pady=(2, 10))
        self._kind_var = ui.StringVar(value=draft.kind.value)
        kinds = RadioGroup(
            page, title="Art", variable=self._kind_var,
            options=[(kind.value, label) for kind, label in GROUP_KIND_LABELS.items()],
        )
        kinds.pack(anchor="w", pady=(0, 10))

        def follow_group(*_args) -> None:
            """Eine vorhandene Lerngruppe hat ihre Art schon."""
            known = next((g for g in draft.register.groups if g.name.casefold() == self._group_var.get().strip().casefold()), None)
            if known is not None:
                self._kind_var.set(known.kind.value)
            for button in kinds.buttons:
                button.state(["disabled"] if known is not None else ["!disabled"])

        self._group_var.trace_add("write", follow_group)
        on_combobox_select(box, follow_group)
        follow_group()

        days = documented_days(draft.source)
        course = draft.course
        self._fields = CourseFields(
            page,
            subject_short=course.subject_short if course else suggest_subject(name),
            grade_level=draft.grade_level if course else grade_level_in_name(suggested or name),
            term=course.term if course else SchoolTerm.containing(days[1] if days else date.today()),
            past_terms=_PAST_TERMS,
        )
        if days:
            tui.Label(page, text=f"Tagesdoku im alten Plan: {days[0]:%d.%m.%Y} bis {days[1]:%d.%m.%Y}").pack(anchor="w")

    def _read_course(self) -> None:
        """Übernimmt Lerngruppe und Kurs."""
        course, grade_level = self._fields.read()
        self._draft.choose_course(self._group_var.get(), GroupKind(self._kind_var.get()), course, grade_level)

    # -- Seite 2: Sitzplan und Personen ---------------------------------

    def _show_persons_page(self) -> None:
        """Welcher Sitzplan bleibt und wer wer ist; unklare Personen stehen oben."""
        draft = self._draft
        page = self._start_page("Sitzplan und Personen", self._show_persons_page, self._read_persons, self._show_conflicts_page)
        self._seats_var = ui.StringVar(value=TAKE if draft.use_incoming_seats else KEEP)
        if draft.target is not None:
            RadioGroup(
                page, title="Welcher Sitzplan bleibt? Der andere wird ein Snapshot.", variable=self._seats_var,
                options=[(KEEP, f"Der von {draft.group_name}"), (TAKE, f"Der aus „{draft.source.meta.name}“")],
            ).pack(anchor="w", pady=(0, 12))
        self._person_choices: dict[StudentId, tuple[ui.StringVar, dict[str, StudentId | None]]] = {}
        if not any(draft.options_for(match) for match in draft.matches):
            tui.Label(page, text=f"Alle {len(draft.matches)} Personen kommen neu dazu.").pack(anchor="w")
            return
        tui.Label(page, text="Wer ist wer? Links der alte Plan, rechts die Person im Register.").pack(anchor="w", pady=(0, 6))
        scroll = ScrollableFrame(page)
        scroll.pack(fill="both", expand=True)
        for match in draft.ordered_matches():
            labels = {_NEW_PERSON: None}
            for person_id in draft.options_for(match):
                labels[_free_label(self._person_label(person_id), labels)] = person_id
            chosen = next(
                (label for label, person_id in labels.items() if person_id == draft.choices[match.source_id]), _UNDECIDED
            ) if match.source_id in draft.choices else _UNDECIDED
            row = tui.Frame(scroll.content)
            row.pack(fill="x", pady=2)
            tui.Label(row, text=match.name.list_label(), width=30, anchor="w").pack(side="left")
            variable = ui.StringVar(value=chosen)
            tui.Combobox(row, textvariable=variable, values=list(labels), state="readonly", width=38).pack(side="left")
            self._person_choices[match.source_id] = (variable, labels)

    def _person_label(self, person_id: StudentId) -> str:
        """Name im Register mit den Lerngruppen, damit Namensvettern unterscheidbar sind."""
        groups = ", ".join(g.name for g in self._draft.register.groups if person_id in g.member_ids)
        name = self._draft.register.persons[person_id].list_label()
        return f"{name} ({groups})" if groups else name

    def _read_persons(self) -> None:
        """Übernimmt Sitzplan und Zuordnung."""
        draft = self._draft
        draft.use_incoming_seats = self._seats_var.get() == TAKE
        for source_id, (variable, labels) in self._person_choices.items():
            if variable.get() in labels:
                draft.choices[source_id] = labels[variable.get()]
        if problem := draft.persons_problem():
            raise ValueError(problem)

    # -- Seite 3: Widersprüche ------------------------------------------

    def _show_conflicts_page(self) -> None:
        """Eine Frage je Widerspruch, nichts vorbelegt; ohne Widersprüche entfällt die Seite."""
        draft = self._draft
        conflicts = draft.conflicts()
        if not conflicts:
            self._show_summary_page()
            return
        page = self._start_page("Widersprüche", self._show_conflicts_page, self._read_answers, self._show_summary_page)
        tui.Label(
            page, text=f"Hier sagen {draft.group_name} und der alte Plan Verschiedenes. Was soll gelten?",
            wraplength=_WRAP, justify="left",
        ).pack(anchor="w", pady=(0, 6))
        self._answer_vars = {
            conflict.key: ui.StringVar(value=draft.answers.get(conflict.key, "")) for conflict in conflicts
        }

        def answer_open(value: str) -> None:
            """Beantwortet alle noch offenen Fragen gleich; schon Gewähltes bleibt."""
            for variable in self._answer_vars.values():
                if not variable.get():
                    variable.set(value)

        shortcuts = tui.Frame(page)
        shortcuts.pack(anchor="w", pady=(0, 8))
        tui.Button(shortcuts, text=f"Alle offenen: {draft.group_name}", command=lambda: answer_open(KEEP)).pack(side="left")
        tui.Button(shortcuts, text="Alle offenen: alter Plan", command=lambda: answer_open(TAKE)).pack(side="left", padx=(8, 0))
        scroll = ScrollableFrame(page)
        scroll.pack(fill="both", expand=True)
        for conflict in conflicts:
            RadioGroup(
                scroll.content, title=conflict.question, variable=self._answer_vars[conflict.key], options=conflict.options
            ).pack(anchor="w", pady=(0, 10))

    def _read_answers(self) -> None:
        """Übernimmt die Antworten."""
        self._draft.answers = {key: variable.get() for key, variable in self._answer_vars.items() if variable.get()}
        missing = len(self._answer_vars) - len(self._draft.answers)
        if missing:
            raise ValueError(f"Bitte beantworte noch {missing} {'Frage' if missing == 1 else 'Fragen'}.")

    # -- Seite 4: Übernehmen --------------------------------------------

    def _show_summary_page(self) -> None:
        """Was gleich geschieht."""
        page = self._start_page("Übernehmen", self._show_summary_page, self._finish, lambda: None, button="Übernehmen")
        for line in self._draft.summary():
            tui.Label(page, text=line, wraplength=_WRAP, justify="left").pack(anchor="w", pady=(0, 6))

    def _finish(self) -> None:
        """Führt die Übernahme aus; ein Fehler bleibt im Fenster stehen."""
        if problem := self._take_over(self._draft.intent()):
            raise ValueError(problem)
        self._close()


def _free_label(label: str, taken: dict[str, StudentId | None]) -> str:
    """*label*, bei Namensvettern derselben Lerngruppe mit laufender Nummer."""
    number, free = 1, label
    while free in taken:
        number += 1
        free = f"{label} [{number}]"
    return free
