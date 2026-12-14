"""HTTP client for the gemini-explainer Web API."""

from pathlib import Path

import requests

from gemini_explainer_client.errors import ExplainerError, UploadNotFoundError
from gemini_explainer_client.status import Status

DEFAULT_BASE_URL = "http://127.0.0.1:8000"
# Without a timeout a stuck server would block the caller forever.
DEFAULT_TIMEOUT_SECONDS = 30


class ExplainerClient:
    """Uploads presentations to the Web API and checks their status."""

    def __init__(self, base_url: str = DEFAULT_BASE_URL, timeout: float = DEFAULT_TIMEOUT_SECONDS):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    def upload(self, path: str | Path) -> str:
        """Upload a file and return its uid.

        Raises ExplainerError if talking to the Web API fails. A local file that
        doesn't exist raises FileNotFoundError as usual - the server isn't involved.
        """
        path = Path(path)
        with path.open("rb") as file:
            try:
                response = requests.post(
                    f"{self.base_url}/upload",
                    files={"file": (path.name, file)},
                    timeout=self.timeout,
                )
            except requests.RequestException as error:
                raise ExplainerError(f"Upload of {path} failed: {error}") from error
        self._raise_for_error(response, f"Upload of {path} failed")
        return response.json()["uid"]

    def status(self, uid: str) -> Status:
        """Return the status of an upload.

        Raises UploadNotFoundError if there is no upload with this uid,
        and ExplainerError on any other failure.
        """
        try:
            response = requests.get(f"{self.base_url}/status/{uid}", timeout=self.timeout)
        except requests.RequestException as error:
            raise ExplainerError(f"Status check of {uid} failed: {error}") from error
        if response.status_code == 404:
            raise UploadNotFoundError(f"No upload found with uid {uid}")
        self._raise_for_error(response, f"Status check of {uid} failed")
        return Status.from_json(response.json())

    @staticmethod
    def _raise_for_error(response: requests.Response, message: str) -> None:
        """Raise ExplainerError with the server's error message if the response failed."""
        if response.ok:
            return
        try:
            detail = response.json().get("error", response.text)
        except ValueError:  # the error body isn't JSON
            detail = response.text
        raise ExplainerError(f"{message}: HTTP {response.status_code}: {detail}")
