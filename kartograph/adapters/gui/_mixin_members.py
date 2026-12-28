"""Dialoge für Mitglieder der Lerngruppe, die noch keinen Tisch haben (Mixin).

Zwei Fenster: „Personen ohne Platz“ (an Tische setzen, aus der Gruppe nehmen) und
„Personen aufnehmen“ (aus anderen Lerngruppen des Registers, z. B. für einen Kurs
aus mehreren Klassen). Welche Plätze belegt werden, regelt ``seat_members``.
"""

from __future__ import annotations

from kartograph.adapters.gui._local_keys import ENTER, bind_action, dialog_keys
from kartograph.core.domain.register import GroupKind, PersonName, Register
from kartograph.core.domain.student_id import StudentId
from kartograph.core.intents.course_intents import AddMembersIntent, RemoveUnseatedMembersIntent, SeatMembersIntent
from bw_gui.files import FileServiceError
from bw_gui.runtime import on_combobox_select, ui
from bw_gui.runtime import widgets as tui
from bw_gui.widgets import CheckList, ScrollableFrame

_SEATING_HINT = "Gesetzt wird zuerst auf die im Raster markierten freien Stellen, danach auf leere Tische."


def person_options(persons: dict[StudentId, PersonName]) -> list[tuple[str, str]]:
    """Auswahlzeilen ``(ID, „Nachname, Vorname“)``, alphabetisch.

    Args:
        persons: Namen je Personen-ID.
    """

    def label(name: PersonName) -> str:
        """Nachname zuerst; fehlt er, steht der Vor- oder Spitzname allein."""
        return ", ".join(part for part in (name.last_name, name.first_name or name.nickname) if part)

    return sorted(((str(pid), label(name)) for pid, name in persons.items()), key=lambda option: option[1].casefold())


class MembersMixin:
    """Mixin: Personen ohne Platz setzen, entfernen und aufnehmen."""

    def unseated_members_dialog(self) -> None:
        """Dialog „Personen ohne Platz“ für die offene Lerngruppe."""
        plan = self.current_plan
        if plan is None or not plan.group_id:
            self.status_var.set("Bitte zuerst eine Lerngruppe öffnen")
            return
        dialog = self._create_overlay_dialog(f"Personen ohne Platz in {plan.meta.name}", "440x480")
        frame = tui.Frame(dialog)
        frame.pack(fill="both", expand=True, padx=12, pady=12)
        buttons = tui.Frame(frame)
        buttons.pack(side="bottom", fill="x", pady=(10, 0))
        persons = plan.members_without_seat
        picker = None
        if persons:
            tui.Label(frame, text=_SEATING_HINT, wraplength=400, justify="left").pack(anchor="w", pady=(0, 8))
            scroll = ScrollableFrame(frame)
            scroll.pack(fill="both", expand=True)
            options = person_options(persons)
            picker = CheckList(scroll.content, groups=[("", options)], selected=[value for value, _label in options])
            picker.pack(fill="x")
        else:
            tui.Label(frame, text="Alle haben einen Platz.").pack(anchor="w")

        def chosen() -> tuple[StudentId, ...]:
            return tuple(StudentId(value) for value in picker.selected_values())

        def finish(intent_for) -> None:
            person_ids = chosen()
            dialog.destroy()
            if person_ids:
                self._controller.dispatch(intent_for(person_ids))

        def seat() -> None:
            cells = tuple(self.selection.cells())
            finish(lambda person_ids: SeatMembersIntent(person_ids=person_ids, cells=cells))

        def add() -> None:
            dialog.destroy()
            self.add_members_dialog()

        tui.Button(buttons, text="Schließen", command=dialog.destroy).pack(side="right")
        tui.Button(buttons, text="Aufnehmen …", command=add).pack(side="left")
        if picker is not None:
            tui.Button(
                buttons, text="Entfernen", command=lambda: finish(lambda ids: RemoveUnseatedMembersIntent(person_ids=ids))
            ).pack(side="left", padx=(8, 0))
            tui.Button(buttons, text="An Tische setzen", command=seat).pack(side="right", padx=(0, 8))
            bind_action(dialog_keys(dialog), ENTER, seat, binding_id="dialog.confirm")

    def add_members_dialog(self) -> None:
        """Dialog „Personen aufnehmen“: Lerngruppe wählen, Personen ankreuzen.

        Die Auswahl gilt über mehrere Lerngruppen hinweg, damit ein Kurs aus
        mehreren Klassen in einem Schritt entsteht.
        """
        plan = self.current_plan
        if plan is None or not plan.group_id:
            self.status_var.set("Bitte zuerst eine Lerngruppe öffnen")
            return
        try:
            candidates = _candidates(self.plan_repository.load_register(self.plans_dir), plan)
        except FileServiceError as error:
            self.status_var.set(str(error))
            return
        if not candidates:
            self.status_var.set("Keine andere Lerngruppe enthält weitere Personen")
            return
        dialog = self._create_overlay_dialog(f"Personen in {plan.meta.name} aufnehmen", "420x480")
        frame = tui.Frame(dialog)
        frame.pack(fill="both", expand=True, padx=12, pady=12)
        group_var = ui.StringVar(value=next(iter(candidates)))
        box = tui.Combobox(frame, textvariable=group_var, values=list(candidates), state="readonly", width=24)
        box.pack(anchor="w", pady=(0, 8))
        scroll = ScrollableFrame(frame)
        chosen: dict[StudentId, PersonName] = {}

        def show_group() -> None:
            persons = candidates[group_var.get()]
            for child in scroll.content.winfo_children():
                child.destroy()

            def remember(selected: tuple[str, ...]) -> None:
                for person_id, name in persons.items():
                    if str(person_id) in selected:
                        chosen[person_id] = name
                    else:
                        chosen.pop(person_id, None)

            CheckList(
                scroll.content, groups=[("", person_options(persons))],
                selected=[str(person_id) for person_id in chosen], on_select=remember,
            ).pack(fill="x")

        def confirm() -> None:
            dialog.destroy()
            if chosen:
                self._controller.dispatch(AddMembersIntent(persons=dict(chosen)))

        on_combobox_select(box, lambda _change: show_group())
        self._build_grade_dialog_buttons(frame, dialog, confirm)
        scroll.pack(fill="both", expand=True)
        show_group()
        bind_action(dialog_keys(dialog), ENTER, confirm, binding_id="dialog.confirm")
        self._focus_overlay_widget(dialog, box)


def _candidates(register: Register, plan) -> dict[str, dict[StudentId, PersonName]]:
    """Personen je anderer Lerngruppe, die noch nicht dabei sind; Klassen vor Kursgruppen, ohne leere.

    Args:
        register: Register des Planordners.
        plan: Offener Plan der Lerngruppe, die Personen aufnimmt.
    """
    groups = sorted(register.groups, key=lambda group: (group.kind is not GroupKind.CLASS, group.name.casefold()))
    result = {
        group.name: {
            person_id: register.persons[person_id]
            for person_id in group.member_ids
            if plan.student_by_id(person_id) is None and person_id not in plan.members_without_seat
        }
        for group in groups
        if group.group_id != plan.group_id
    }
    return {name: persons for name, persons in result.items() if persons}
