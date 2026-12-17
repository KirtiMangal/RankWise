from typing import Protocol


class EmailAdapter(Protocol):
    def send(self, *, recipient_email: str, subject: str, body: str) -> None:
        ...


class ConsoleEmailAdapter:
    """Development email adapter that avoids leaking sensitive PII in subject lines."""

    def send(self, *, recipient_email: str, subject: str, body: str) -> None:
        # Intentionally minimal no-op/hook for pilot; production swaps in SMTP/SES/SendGrid.
        _ = (recipient_email, subject, body)
