"""Build prompts for slides and get their explanations from the Gemini API."""

import os

from google import genai
from google.genai import types

from explainer.pptx_parser import Slide

MODEL_NAME = "gemini-3.5-flash-lite"
API_KEY_ENV_VAR = "GEMINI_API_KEY"

SYSTEM_INSTRUCTION = (
    "You are a patient programming teacher. Explain lecture slides to a beginner "
    "software developer: clarify every concept that appears on the slide, add a "
    "short example where it helps, and keep it concise (one to three short "
    "paragraphs). Answer in plain text, without Markdown."
)


class MissingApiKeyError(RuntimeError):
    """Raised when the Gemini API key is not set in the environment."""


def create_client() -> genai.Client:
    """Create a Gemini client using the API key from GEMINI_API_KEY.

    The key is passed explicitly so that a GOOGLE_API_KEY variable, which the
    SDK would otherwise prefer, can never silently take its place.
    """
    api_key = os.environ.get(API_KEY_ENV_VAR)
    if not api_key:
        raise MissingApiKeyError(
            f"The {API_KEY_ENV_VAR} environment variable is not set. "
            f'Run: export {API_KEY_ENV_VAR}="your-api-key"'
        )
    return genai.Client(api_key=api_key)


def build_prompt(slide: Slide) -> str:
    """Build the user prompt that asks Gemini to explain one slide."""
    return (
        f"Please explain slide {slide.number} of a lecture presentation.\n\n"
        f'Slide content:\n"""\n{slide.text}\n"""'
    )


async def explain_slide(client: genai.Client, slide: Slide) -> str:
    """Send one slide to Gemini asynchronously and return its explanation."""
    response = await client.aio.models.generate_content(
        model=MODEL_NAME,
        contents=build_prompt(slide),
        config=types.GenerateContentConfig(system_instruction=SYSTEM_INSTRUCTION),
    )
    return (response.text or "").strip()
