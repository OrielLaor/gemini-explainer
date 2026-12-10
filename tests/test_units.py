"""Fast unit tests that do not call the Gemini API."""

import asyncio
from pathlib import Path

import pytest
from google.genai import errors

from explainer import gemini_client, pipeline
from explainer.cli import main
from explainer.pptx_parser import Slide, clean_text, extract_slides
from explainer.prompt_builder import build_prompt

DEMO_PPTX = Path(__file__).resolve().parent / "data" / "demo.pptx"


def _quota_error(retry_delay: str | None = None) -> errors.APIError:
    """Build a 429 error like the ones Gemini returns."""
    body: dict = {"error": {"code": 429, "status": "RESOURCE_EXHAUSTED", "message": "Quota exceeded"}}
    if retry_delay is not None:
        body["error"]["details"] = [
            {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": retry_delay}
        ]
    return errors.APIError(429, body)


# --- pptx parsing ---------------------------------------------------------


def test_clean_text_normalizes_whitespace() -> None:
    raw = "  Base   case\tand\xa0\xa0recursion  \n\n   \nLine one\vLine two  "
    assert clean_text(raw) == "Base case and recursion\nLine one\nLine two"


def test_extract_slides_skips_empty_slides_and_keeps_numbers() -> None:
    slides = extract_slides(str(DEMO_PPTX))
    assert [slide.number for slide in slides] == [1, 2, 4, 5, 6]


def test_extract_slides_keeps_table_rows_on_one_line() -> None:
    table_slide = extract_slides(str(DEMO_PPTX))[-1]
    assert "Recursion | Iteration" in table_slide.text.splitlines()


# --- prompt and output path -----------------------------------------------


def test_prompt_contains_slide_text_but_not_its_number() -> None:
    prompt = build_prompt(Slide(number=7, text="Stacks are LIFO"))
    assert "Stacks are LIFO" in prompt
    assert "7" not in prompt


def test_output_path_has_same_name_with_json_extension() -> None:
    assert pipeline.output_path_for("lectures/week1.pptx") == Path("lectures/week1.json")


# --- retry delays ---------------------------------------------------------


def test_retry_delay_is_read_from_the_error() -> None:
    assert gemini_client._suggested_retry_delay(_quota_error("37s")) == 37.0
    assert gemini_client._suggested_retry_delay(_quota_error()) is None


def test_backoff_is_exponential_and_capped() -> None:
    delays = [gemini_client._backoff_delay(_quota_error(), attempt) for attempt in range(1, 8)]
    assert delays == [2.0, 4.0, 8.0, 16.0, 32.0, 60.0, 60.0]


def test_suggested_delay_is_capped() -> None:
    assert gemini_client._backoff_delay(_quota_error("3600s"), attempt=1) == 60.0


# --- per-slide error handling ---------------------------------------------


class _FakeAsyncClient:
    async def __aenter__(self) -> "_FakeAsyncClient":
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        pass


class _FakeClient:
    aio = _FakeAsyncClient()


def test_one_failing_slide_does_not_stop_the_others(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_explain_slide(client: object, slide: Slide) -> str:
        if slide.number == 2:
            raise TimeoutError("Gemini did not answer within 60 seconds")
        return f"explanation {slide.number}"

    monkeypatch.setattr(pipeline, "create_client", lambda: _FakeClient())
    monkeypatch.setattr(pipeline, "explain_slide", fake_explain_slide)
    slides = [Slide(1, "a"), Slide(2, "b"), Slide(3, "c")]

    results = asyncio.run(pipeline.explain_slides(slides))

    assert [r.explanation for r in results] == ["explanation 1", None, "explanation 3"]
    assert results[1].error == "TimeoutError: Gemini did not answer within 60 seconds"


# --- command line ---------------------------------------------------------


@pytest.mark.parametrize("bad_path", ["missing.pptx", __file__])
def test_cli_rejects_missing_or_non_pptx_files(bad_path: str) -> None:
    with pytest.raises(SystemExit) as exit_info:
        main([bad_path])
    assert exit_info.value.code == 2
