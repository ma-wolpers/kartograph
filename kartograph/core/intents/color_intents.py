from __future__ import annotations

from dataclasses import dataclass

from kartograph.core.domain.student_id import StudentId
from kartograph.core.intents.base import Intent


@dataclass(frozen=True)
class ToggleColorIntent(Intent):
    """Setzt oder entfernt einen Farbpunkt (*color_key*) bei einem Schüler."""

    student_id: StudentId
    color_key: str


@dataclass(frozen=True)
class AddFlagColumnIntent(Intent):
    """Legt eine Ja/Nein-Spalte an (= Farbspalte; ``color_key=None`` → farblos)."""

    title: str
    color_key: str | None


@dataclass(frozen=True)
class SetPaletteMeaningIntent(Intent):
    """Setzt die Bedeutung von *color_key* (= Titel der Ja/Nein-Spalte); leer wird abgelehnt."""

    color_key: str
    meaning: str


@dataclass(frozen=True)
class DeleteFlagColumnIntent(Intent):
    """Löscht eine Ja/Nein-Spalte samt allen Markierungen."""

    key: str
