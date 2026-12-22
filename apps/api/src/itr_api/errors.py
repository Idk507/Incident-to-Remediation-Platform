"""Typed application errors and stable API error payloads."""


class ApiError(Exception):
    """An expected application error safe to return to an API client."""

    def __init__(self, *, code: str, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
