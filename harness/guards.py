"""Reject invalid input with a message."""


def _raise(exception) -> None:
    """Raise the exception."""
    raise exception


def reject_when(condition, message: str) -> None:
    """Raise a ValueError with the message when the condition holds."""
    outcomes = {
        True: lambda: _raise(ValueError(message)),
        False: lambda: None,
    }
    outcomes[bool(condition)]()


def stop_when(condition) -> None:
    """Stop the run when the condition holds."""
    outcomes = {
        True: lambda: _raise(SystemExit(1)),
        False: lambda: None,
    }
    outcomes[bool(condition)]()
