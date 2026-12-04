"""Reject invalid input with a message."""


def reject_when(condition, message: str) -> None:
    """Raise a ValueError with the message when the condition holds."""
    if condition:
        raise ValueError(message)


def stop_when(condition) -> None:
    """Stop the run when the condition holds."""
    if condition:
        raise SystemExit(1)
