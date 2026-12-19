"""System tests: the CLI of part 1, and the whole web system end to end."""

import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import pytest

from gemini_explainer_client import ExplainerClient, ExplainerError, UploadNotFoundError

TESTS_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = TESTS_DIR.parent
DEMO_PPTX = TESTS_DIR / "data" / "demo.pptx"
DEMO_JSON = DEMO_PPTX.with_suffix(".json")

# Not 8000, so the test doesn't clash with a server you may be running by hand.
E2E_PORT = 8001
# Must be a domain that receives mail, unlike example.com. Nothing is sent to it.
E2E_EMAIL = "gemini-explainer-test@gmail.com"
SERVER_START_TIMEOUT_SECONDS = 15
PROCESSING_TIMEOUT_SECONDS = 120
POLL_INTERVAL_SECONDS = 1

requires_gemini_key = pytest.mark.skipif(
    not os.environ.get("GEMINI_API_KEY"),
    reason="GEMINI_API_KEY is not set; this test calls the real Gemini API",
)


def _assert_valid_demo_explanations(explanations: list[dict]) -> None:
    """Check the explanations of demo.pptx: one per slide with text, none failed."""
    # Slide 3 of the demo has no text, so it is skipped.
    assert [item["slide_number"] for item in explanations] == [1, 2, 4, 5, 6]
    for item in explanations:
        assert item["error"] is None, f"slide {item['slide_number']}: {item['error']}"
        assert item["explanation"]


@requires_gemini_key
def test_creates_json_for_demo_presentation() -> None:
    """Running the script on demo.pptx creates demo.json with one item per slide."""
    # Remove the output of earlier runs, so the test can only pass if this run
    # actually created the file.
    DEMO_JSON.unlink(missing_ok=True)

    # Run the script as a separate process, the way a user would, with a path
    # relative to the project folder.
    result = subprocess.run(
        [sys.executable, "-m", "explainer", str(DEMO_PPTX.relative_to(PROJECT_ROOT))],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        timeout=300,
    )

    assert result.returncode == 0, result.stderr
    assert DEMO_JSON.is_file()
    _assert_valid_demo_explanations(json.loads(DEMO_JSON.read_text(encoding="utf-8")))


def _start_process(*args: str) -> subprocess.Popen:
    """Start `python <args>` from the project folder, as a separate process."""
    return subprocess.Popen([sys.executable, *args], cwd=PROJECT_ROOT)


def _stop_process(process: subprocess.Popen) -> None:
    """Stop a process and wait for it to exit; kill it if it doesn't stop in time."""
    process.terminate()
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()


def _wait_for_api(client: ExplainerClient, api: subprocess.Popen) -> None:
    """Wait until the Web API answers requests.

    A status check of a uid that doesn't exist tells the two cases apart:
    UploadNotFoundError means the server answered (with 404), while any other
    ExplainerError means it can't be reached yet.
    """
    deadline = time.monotonic() + SERVER_START_TIMEOUT_SECONDS
    while True:
        assert api.poll() is None, "the Web API exited while starting (is the port taken?)"
        try:
            client.status("0" * 32)
        except UploadNotFoundError:
            return
        except ExplainerError:
            if time.monotonic() > deadline:
                raise
            time.sleep(0.2)


@requires_gemini_key
def test_web_system_explains_an_uploaded_presentation() -> None:
    """Upload demo.pptx through the client; it is explained and can be found by email."""
    # Creates the tables if they don't exist yet, e.g. right after cloning the project.
    subprocess.run([sys.executable, "-m", "db.init_db"], cwd=PROJECT_ROOT, check=True)

    client = ExplainerClient(f"http://127.0.0.1:{E2E_PORT}")
    api = _start_process("-m", "flask", "--app", "web_api.app", "run", "--port", str(E2E_PORT))
    explainer = _start_process("-m", "explainer.service")
    try:
        _wait_for_api(client, api)

        uid = client.upload(DEMO_PPTX, email=E2E_EMAIL)
        assert re.fullmatch(r"[0-9a-f]{32}", uid)

        # Checked right after the upload. The Explainer may have picked it up already.
        status = client.status(uid)
        assert status.is_pending() or status.is_processing()
        assert status.filename == DEMO_PPTX.name
        assert status.explanation is None

        deadline = time.monotonic() + PROCESSING_TIMEOUT_SECONDS
        while not status.is_done():
            assert not status.is_failed(), f"processing failed: {status.error_message}"
            assert explainer.poll() is None, "the Explainer stopped"
            assert time.monotonic() < deadline, (
                f"not processed within {PROCESSING_TIMEOUT_SECONDS}s"
            )
            time.sleep(POLL_INTERVAL_SECONDS)
            status = client.status(uid)

        _assert_valid_demo_explanations(status.explanation)
        assert client.status_by_filename(E2E_EMAIL, DEMO_PPTX.name).uid == uid
    finally:
        # Always stop both, so no server is left running and holding the port.
        _stop_process(api)
        _stop_process(explainer)
