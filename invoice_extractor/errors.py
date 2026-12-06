"""Errors that the API turns into a JSON body instead of a stack trace."""


class AppError(Exception):
    """A failure the caller can act on: bad file, missing OCR, model down."""

    def __init__(
        self,
        code: str,
        message: str,
        status_code: int = 400,
        *,
        retry_after: int | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.retry_after = retry_after
