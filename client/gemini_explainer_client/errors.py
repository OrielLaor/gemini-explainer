"""Exceptions raised by the client.

The client raises only these, never exceptions of the requests library, so
users of the package can catch errors without knowing how HTTP is done inside.
"""


class ExplainerError(Exception):
    """Any failure talking to the Web API: connection error, timeout or error response."""


class UploadNotFoundError(ExplainerError):
    """The Web API has no upload with the given uid (HTTP 404 from status)."""
