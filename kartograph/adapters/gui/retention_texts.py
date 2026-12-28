"""Texte zu den Löschfristen: Dialogeinträge und Hinweis über der Planliste (ohne Tk)."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from datetime import date, timedelta

from stammbuch.retention import Remainder, RetentionPolicy, RetentionState

from bw_gui.dialogs import RetentionItem as DialogItem

from kartograph.core.domain.retention_items import RetentionItem, RetentionKind

_DATE = "%d.%m.%Y"
_SUGGESTED_DEFERRAL = timedelta(days=90)
_STATE_TEXTS = {
    RetentionState.DUE: "fällig seit {}",
    RetentionState.ANNOUNCED: "wird fällig am {}",
    RetentionState.DEFERRED: "zurückgestellt bis {}",
}
_ORDER = tuple(_STATE_TEXTS)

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
    shown = sorted(
        (item for item in items if item.status.state in _STATE_TEXTS),
        key=lambda item: (_ORDER.index(item.status.state), item.status.due_on, item.label.casefold()),
    )
    return [
        DialogItem(
            key=item.key,
            label=item.label,
            state=_STATE_TEXTS[item.status.state].format(item.status.due_on.strftime(_DATE)),
            deleted=_deleted(item),
            remains=_remains(item, names_in_titles.get(item.key, ()), policy),
            can_delete=item.status.state is RetentionState.DUE,
            suggested_until=max(today, item.status.due_on) + _SUGGESTED_DEFERRAL,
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


def list_hint(items: Iterable[RetentionItem]) -> str:
    """Zeile über der Planliste; leer, solange nichts fällig oder angekündigt ist.

    Args:
        items: Alle Einträge.
    """
    states = [item.status.state for item in items]
    due, announced = states.count(RetentionState.DUE), states.count(RetentionState.ANNOUNCED)
    parts = [text for count, text in ((due, f"{due} fällig"), (announced, f"{announced} bald fällig")) if count]
    return f"Personenbezogene Daten: {', '.join(parts)}. Entscheiden unter Datei → Löschfristen." if parts else ""


def nothing_due(items: Iterable[RetentionItem]) -> str:
    """Meldung, wenn es nichts zu entscheiden gibt; nennt den nächsten Termin.

    Args:
        items: Alle Einträge.
    """
    days = [item.status.due_on for item in items]
    following = f" Nächster Termin: {min(days).strftime(_DATE)}." if days else ""
    return f"Löschfristen: Zurzeit ist nichts zu löschen.{following}"
