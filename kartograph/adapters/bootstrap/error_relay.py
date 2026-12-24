"""Fehlerweg von den Repositories zur GUI, bevor es die GUI gibt.

Die Composition-Root baut die Repositories vor dem Hauptfenster. Ihre
Pflicht-Rückrufe (``on_save_error``, ``on_backup_error``) zeigen deshalb auf
einen ``ErrorRelay``; ``kartograph.py`` bindet ihn an das Fenster, sobald es steht.
Fehler davor gehen nicht verloren: Sie werden geloggt und beim Binden
nachgereicht. So bleibt jeder Speicherfehler sichtbar (bw-gui-Entscheidung 45),
ohne dass die Infrastruktur die GUI kennt.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Generic, TypeVar

E = TypeVar("E", bound=Exception)

_log = logging.getLogger("kartograph.errors")


class ErrorRelay(Generic[E]):
    """Rückruf, der Fehler an ein später gebundenes Ziel weiterreicht."""

    def __init__(self, label: str) -> None:
        """Legt ein ungebundenes Relais an.

        Args:
            label: Wofür das Relais steht (für das Log), z. B. „Einstellungen speichern“.
        """
        self._label = label
        self._sink: Callable[[E], None] | None = None
        self._pending: list[E] = []

    def __call__(self, error: E) -> None:
        """Meldet *error*: sofort an das Ziel, sonst vorgemerkt bis :meth:`bind`.

        Args:
            error: Der aufgetretene Fehler.
        """
        if self._sink is None:
            _log.warning("%s fehlgeschlagen (vor dem Fenster): %s", self._label, error)
            self._pending.append(error)
            return
        self._sink(error)

    def bind(self, sink: Callable[[E], None]) -> None:
        """Bindet das Ziel und reicht vorgemerkte Fehler in ihrer Reihenfolge nach.

        Args:
            sink: Zeigt den Fehler an (GUI).
        """
        self._sink = sink
        pending, self._pending = self._pending, []
        for error in pending:
            sink(error)
