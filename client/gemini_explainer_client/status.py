"""The status of an upload, as returned by the Web API."""

from dataclasses import dataclass
from datetime import datetime
from typing import Any

DONE = "done"
PENDING = "pending"


@dataclass(frozen=True)
class Status:
    """Status of one upload. `explanation` is set only when the status is done."""

    status: str
    filename: str
    timestamp: datetime
    explanation: Any = None

    @classmethod
    def from_json(cls, data: dict) -> "Status":
        """Build a Status from the JSON object returned by the status endpoint."""
        return cls(
            status=data["status"],
            filename=data["filename"],
            timestamp=datetime.fromisoformat(data["timestamp"]),
            explanation=data.get("explanation"),
        )

    def is_done(self) -> bool:
        """Return True if the upload was processed and the explanation is ready."""
        return self.status == DONE

    def is_pending(self) -> bool:
        """Return True if the upload is still waiting to be processed."""
        return self.status == PENDING
