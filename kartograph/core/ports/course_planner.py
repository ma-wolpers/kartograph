"""Andockstelle zum Kursplaner: den Kurs einer Lerngruppe dort zeigen (Schulpilot, Sprung Sitzplan → Kurs).

Kartograph kennt den Kursplaner nicht. Im Schulpilot steckt der Hub einen Adapter
ein (``schulpilot.bootstrap.wiring``), allein gestartet bleibt die Andockstelle leer,
und es gibt keinen Knopf dafür. Vorlage: ``schulpilot/docs/DATENMODELL.md``, Abschnitt
„Springen“ (Ziel = Programm, Art, Schlüssel; unbekannte Ziele melden, nie raten).

Vertrag:

* Synchron, wirft nie: Fehler und unbekannte Ziele meldet das Zielmodul selbst.
* Wird nie aus einem offenen modalen Dialog heraus gerufen; offene Eingaben hat
  Kartograph vorher übernommen.
* Der Schlüssel ist ``stammbuch.CourseKey``, die Lerngruppe ihr Name aus dem Register.
"""

from __future__ import annotations

from typing import Protocol

from stammbuch.course_key import CourseKey


class CoursePlannerLink(Protocol):
    """Zeigt einen Kurs im Kursplaner."""

    def open_course(self, group_name: str, course: CourseKey | None) -> None:
        """Zeigt den Kursplaner mit diesem Kurs.

        Args:
            group_name: Name der Lerngruppe des offenen Plans.
            course: Gewählter Kurs; ``None``, wenn nur der Sitzplan offen ist. Dann wählt
                der Kursplaner unter den Kursen der Lerngruppe (einer: dieser, mehrere:
                Auswahl, keiner: Meldung).
        """
