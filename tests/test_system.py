"""System test: run the explainer end to end on the demo presentation."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

TESTS_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = TESTS_DIR.parent
DEMO_PPTX = TESTS_DIR / "data" / "demo.pptx"
DEMO_JSON = DEMO_PPTX.with_suffix(".json")


@pytest.mark.skipif(
    not os.environ.get("GEMINI_API_KEY"),
    reason="GEMINI_API_KEY is not set; this test calls the real Gemini API",
)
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
    explanations = json.loads(DEMO_JSON.read_text(encoding="utf-8"))
    # Slide 3 of the demo has no text, so it is skipped.
    assert [item["slide_number"] for item in explanations] == [1, 2, 4, 5, 6]
    for item in explanations:
        assert item["error"] is None, f"slide {item['slide_number']}: {item['error']}"
        assert item["explanation"]
