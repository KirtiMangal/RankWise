from app.core.errors import ProblemException

TERMINAL_REVIEWER_STATUSES = {"hired", "withdrawn"}


def validate_stage_transition(
    *,
    current_status: str,
    to_status: str,
    allowed_stages: list[str],
) -> None:
    """Validate that an application stage transition is permitted."""
    if to_status not in allowed_stages:
        raise ProblemException(
            422,
            f"Status '{to_status}' is not configured for this institution.",
            code="validation_failed",
        )
    if to_status == "withdrawn":
        raise ProblemException(
            409,
            "Use the withdrawal endpoint for student withdrawals.",
            code="conflict",
        )
    if current_status == to_status:
        raise ProblemException(
            409,
            f"Application is already in '{to_status}' status.",
            code="conflict",
        )
    if current_status in TERMINAL_REVIEWER_STATUSES:
        raise ProblemException(
            409,
            f"Cannot transition an application from terminal status '{current_status}'.",
            code="conflict",
        )
