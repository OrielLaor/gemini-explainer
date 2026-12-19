"""HTTP client for the gemini-explainer Web API."""

from pathlib import Path
from typing import Any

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

    def upload(self, path: str | Path, email: str | None = None) -> str:
        """Upload a file and return its uid.

        With an email, the upload can later be found with status_by_filename.
        Without one it is anonymous, and the uid is the only way to find it.

        Raises ExplainerError if talking to the Web API fails. A local file that
        doesn't exist raises FileNotFoundError as usual - the server isn't involved.
        """
        path = Path(path)
        with path.open("rb") as file:
            try:
                response = requests.post(
                    f"{self.base_url}/upload",
                    files={"file": (path.name, file)},
                    data={"email": email} if email else None,
                    timeout=self.timeout,
                )
            except requests.RequestException as error:
                raise ExplainerError(f"Upload of {path} failed: {error}") from error
        self._raise_for_error(response, f"Upload of {path} failed")
        return response.json()["uid"]

    def status(self, uid: str) -> Status:
        """Return the status of the upload with this uid.

        Raises UploadNotFoundError if there is no such upload, and ExplainerError
        on any other failure.
        """
        return self._get_status(f"/status/{uid}", f"uid {uid}")

    def status_by_filename(self, email: str, filename: str) -> Status:
        """Return the status of the user's latest upload with this filename.

        Raises the same exceptions as status.
        """
        params = {"email": email, "filename": filename}
        return self._get_status("/status", f"filename {filename} of {email}", params)

    def history(self, email: str) -> list[Status]:
        """Return all the uploads of a user, newest first.

        The explanations aren't included: get them with status(upload.uid).
        A user with no uploads gets an empty list.
        Raises ExplainerError if the email is invalid or the request fails.
        """
        uploads = self._get_json("/history", f"History of {email}", {"email": email})
        return [Status.from_json(upload) for upload in uploads]

    def _get_status(self, url_path: str, target: str, params: dict | None = None) -> Status:
        """Request the status of one upload. `target` describes it in error messages."""
        return Status.from_json(self._get_json(url_path, f"Status check of {target}", params))

    def _get_json(self, url_path: str, action: str, params: dict | None = None) -> Any:
        """Send a GET request and return its JSON. `action` describes it in error messages."""
        try:
            response = requests.get(
                f"{self.base_url}{url_path}", params=params, timeout=self.timeout
            )
        except requests.RequestException as error:
            raise ExplainerError(f"{action} failed: {error}") from error
        if response.status_code == 404:
            raise UploadNotFoundError(f"{action} failed: no such upload")
        self._raise_for_error(response, f"{action} failed")
        return response.json()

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
