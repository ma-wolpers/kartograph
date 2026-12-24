from __future__ import annotations

from dataclasses import dataclass

from kartograph.core.domain.models_v4 import ParticipationRating
from kartograph.core.domain.student_id import StudentId
from kartograph.core.intents.base import Intent


@dataclass(frozen=True)
class SetParticipationRatingIntent(Intent):
    """Setzt/löscht (Toggle) die Mitarbeit-Bewertung eines Schülers für ein Datum."""

    student_id: StudentId
    date: str
    rating: ParticipationRating
