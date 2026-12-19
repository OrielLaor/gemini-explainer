"""The status of an upload, as returned by the Web API."""

from dataclasses import dataclass
from datetime import datetime
from typing import Any

PENDING = "pending"
PROCESSING = "processing"
DONE = "done"
FAILED = "failed"


@dataclass(frozen=True)
class Status:
    """Status of one upload.

    `finish_time` is set once the processing ended, successfully or not.
    `error_message` is set only when the status is failed, and `explanation`
    only when it is done. Uploads from the history never have an explanation.
    """

    uid: str
    status: str
    filename: str
    timestamp: datetime
    finish_time: datetime | None = None
    error_message: str | None = None
    explanation: Any = None

    @classmethod
    def from_json(cls, data: dict) -> "Status":
        """Build a Status from the JSON object returned by the status or history endpoint."""
        finish_time = data["finish_time"]
        return cls(
            uid=data["uid"],
            status=data["status"],
            filename=data["filename"],
            timestamp=datetime.fromisoformat(data["timestamp"]),
            finish_time=datetime.fromisoformat(finish_time) if finish_time else None,
            error_message=data["error_message"],
            explanation=data.get("explanation"),
        )

    def is_pending(self) -> bool:
        """Return True if the upload is still waiting to be processed."""
        return self.status == PENDING

    def is_processing(self) -> bool:
        """Return True if the upload is being processed right now."""
        return self.status == PROCESSING

    def is_done(self) -> bool:
        """Return True if the upload was processed and the explanation is ready."""
        return self.status == DONE

    def is_failed(self) -> bool:
        """Return True if the processing failed. See error_message for the reason."""
        return self.status == FAILED
