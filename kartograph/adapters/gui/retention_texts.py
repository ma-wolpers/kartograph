"""Texte zu den Löschfristen: Dialogeinträge (ohne Tk); was aus der Frist selbst folgt, steht in `stammbuch.retention_texts`."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from datetime import date

from stammbuch.retention import Remainder, RetentionPolicy, RetentionState
from stammbuch.retention_texts import is_shown, state_text, suggested_deferral, urgency

from bw_gui.dialogs import RetentionItem as DialogItem

from kartograph.core.domain.retention_items import RetentionItem, RetentionKind

NOTICE = (
    "Nicht erreicht werden: exportierte PDF-, Bild- und CSV-Dateien (auch für Namenfit und Mappenblick), "
    "ältere Fassungen der Cloud, Kopien auf Backup-Laufwerken und die Sicherungen anderer Rechner. "
    "Öffne Kartograph dort ebenfalls und lösche die Exporte von Hand."
)
SCRAMBLED_NOTICE = " Verwürfelte Noten sind nicht sicher anonym: Wer die Personen gut kennt, erkennt sie vielleicht wieder."


def dialog_items(
    items: Iterable[RetentionItem], names_in_titles: Mapping[str, Sequence[str]], policy: RetentionPolicy, today: date
) -> list[DialogItem]:
    """Einträge für den Dialog von bw-gui: fällige zuerst, laufende fehlen.

    Args:
        items: Alle Einträge.
        names_in_titles: Ersetzte Namen je Schlüssel.
        policy: Eingestellte Fristen.
        today: Heutiger Tag.
    """
    shown = sorted((item for item in items if is_shown(item.status)), key=lambda item: (*urgency(item.status), item.label.casefold()))
    return [
        DialogItem(
            key=item.key,
            label=item.label,
            state=state_text(item.status),
            deleted=_deleted(item),
            remains=_remains(item, names_in_titles.get(item.key, ()), policy),
            can_delete=item.status.state is RetentionState.DUE,
            suggested_until=suggested_deferral(item.status, today),
        )
        for item in shown
    ]


def _deleted(item: RetentionItem) -> tuple[str, ...]:
    """Was mit *item* verschwindet."""
    if item.kind is RetentionKind.BACKUPS:
        return (f"{len(item.backups)} Sicherungen von Plänen, Kursen oder Lerngruppen, die es nicht mehr gibt",)
    if item.kind is RetentionKind.COURSE:
        return ("Noten und Tagesdoku dieses Kurses", "alle Sicherungen, die sie enthalten")
    courses = f" ({', '.join(course.label() for course in item.courses)})" if item.courses else ""
    return ("Namen (außer in anderen Lerngruppen)", "Notizen, Symbole und Farben", f"Noten und Tagesdoku{courses}", "alle Sicherungen davon")


def _remains(item: RetentionItem, replaced: Sequence[str], policy: RetentionPolicy) -> tuple[str, ...]:
    """Was nach *item* übrig bleibt."""
    remains = ["Sitzplan und übrige Kurse der Lerngruppe"] if item.kind is RetentionKind.COURSE else []
    if item.kind is RetentionKind.BACKUPS or policy.remainder is Remainder.NOTHING:
        return tuple(remains)
    remains.append("Noten, Mitarbeit und Symbole ohne Namen in zufälliger Reihenfolge")
    if item.kind is not RetentionKind.COURSE:
        remains.append("leere Tischanordnung als Vorlage")
    if replaced:
        remains.append(f"Überschriften, darin ersetzt: {', '.join(replaced)}")
    return tuple(remains)
