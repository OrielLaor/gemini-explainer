"""Explain a whole presentation concurrently and save the results as JSON."""

import asyncio
import json
import logging
from dataclasses import asdict, dataclass
from pathlib import Path

from google import genai
from google.genai import errors

from explainer.gemini_client import create_client, explain_slide
from explainer.pptx_parser import Slide, extract_slides

# Upper bound on requests in flight at once, to stay within the API rate limits.
MAX_CONCURRENT_REQUESTS = 5

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class SlideExplanation:
    """The result for one slide, saved as one item of the output JSON.

    Exactly one of `explanation` and `error` is set.
    """

    slide_number: int
    slide_text: str
    explanation: str | None = None
    error: str | None = None


def output_path_for(pptx_path: str | Path) -> Path:
    """Return the output path: same folder and base name, with a .json extension."""
    return Path(pptx_path).with_suffix(".json")


def _describe_error(error: Exception) -> str:
    """Return a short, readable description of why a slide failed.

    API errors keep only the status and message, not the whole response body.
    """
    if isinstance(error, errors.APIError):
        return f"Gemini API error {error.code} {error.status}: {error.message}"
    return f"{type(error).__name__}: {error}"


async def _explain_with_limit(
    client: genai.Client, slide: Slide, semaphore: asyncio.Semaphore
) -> SlideExplanation:
    """Explain one slide, waiting for a free slot in the semaphore first.

    Any error is logged and recorded in the result instead of being raised,
    so one failing slide does not stop the rest of the presentation.
    """
    async with semaphore:
        try:
            explanation = await explain_slide(client, slide)
        except Exception as error:  # noqa: BLE001 - isolate failures per slide
            logger.error("Slide %d failed: %s", slide.number, _describe_error(error))
            return SlideExplanation(slide.number, slide.text, error=_describe_error(error))
    return SlideExplanation(slide.number, slide.text, explanation=explanation)


async def explain_slides(slides: list[Slide]) -> list[SlideExplanation]:
    """Send all slides to Gemini concurrently and return results in slide order."""
    client = create_client()
    semaphore = asyncio.Semaphore(MAX_CONCURRENT_REQUESTS)
    async with client.aio:
        return await asyncio.gather(
            *(_explain_with_limit(client, slide, semaphore) for slide in slides)
        )


def save_explanations(explanations: list[SlideExplanation], output_path: Path) -> None:
    """Write the explanations to a UTF-8 JSON file as a list of objects."""
    data = [asdict(explanation) for explanation in explanations]
    output_path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def explain_presentation(
    pptx_path: str | Path, output_path: str | Path | None = None
) -> Path:
    """Explain every slide of a .pptx file and return the path of the saved JSON.

    By default the JSON is saved next to the presentation (see output_path_for).
    """
    slides = extract_slides(str(pptx_path))
    explanations = asyncio.run(explain_slides(slides))
    succeeded = sum(1 for item in explanations if item.error is None)
    logger.info("Explained %d of %d slides", succeeded, len(explanations))
    output_path = Path(output_path) if output_path else output_path_for(pptx_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    save_explanations(explanations, output_path)
    return output_path
