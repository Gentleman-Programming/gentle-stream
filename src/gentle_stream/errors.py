"""`LibraryError`, apart from `library.py` so that `ctl status` can name it without loading numpy and the engine."""
from __future__ import annotations


class LibraryError(Exception):
    """A request the library cannot fulfil. The message is fixed text, safe for machines; `detail` adds the path or
    the cause for the terminal. `code`: not_found, invalid_request, exists (an export) or unavailable."""

    def __init__(self, code: str, message: str, detail: str | None = None):
        super().__init__(message)
        self.code, self.detail = code, detail
