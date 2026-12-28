from __future__ import annotations

from kartograph.application.app_state import AppState
from kartograph.application.handler_context import HandlerContext
from kartograph.application.handlers._shared import _commit_plan_change, requires_course
from kartograph.core.intents.participation_intents import SetParticipationRatingIntent
from kartograph.core.usecases.v4.participation_usecases import set_participation_rating


@requires_course
def handle_set_participation_rating(
    intent: SetParticipationRatingIntent, state: AppState, ctx: HandlerContext
) -> AppState:
    """Setzt/löscht die Mitarbeit-Bewertung aus *intent* für den Schüler an diesem Datum.

    Args:
        intent: Schüler-ID, Datum und zu setzende Bewertung.
        state: Aktueller AppState.
        ctx: Handler-Kontext (Repository, History).
    """
    next_plan = set_participation_rating(
        state.current_plan, state.active_course, intent.student_id, intent.date, intent.rating
    )
    return _commit_plan_change(state, ctx, next_plan)
