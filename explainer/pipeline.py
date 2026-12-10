"""Explain a whole presentation concurrently and save the results as JSON."""

import asyncio
import json
from dataclasses import asdict, dataclass
from pathlib import Path

from google import genai

from explainer.gemini_client import create_client, explain_slide
from explainer.pptx_parser import Slide, extract_slides

# Upper bound on requests in flight at once, to stay within the API rate limits.
MAX_CONCURRENT_REQUESTS = 5


@dataclass(frozen=True)
class SlideExplanation:
    """Gemini's explanation of one slide, saved as one item of the output JSON."""

    slide_number: int
    slide_text: str
    explanation: str


def output_path_for(pptx_path: str | Path) -> Path:
    """Return the output path: same folder and base name, with a .json extension."""
    return Path(pptx_path).with_suffix(".json")


async def _explain_with_limit(
    client: genai.Client, slide: Slide, semaphore: asyncio.Semaphore
) -> SlideExplanation:
    """Explain one slide, waiting for a free slot in the semaphore first."""
    async with semaphore:
        explanation = await explain_slide(client, slide)
    return SlideExplanation(slide.number, slide.text, explanation)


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


def explain_presentation(pptx_path: str | Path) -> Path:
    """Explain every slide of a .pptx file and return the path of the saved JSON."""
    slides = extract_slides(str(pptx_path))
    explanations = asyncio.run(explain_slides(slides))
    output_path = output_path_for(pptx_path)
    save_explanations(explanations, output_path)
    return output_path
