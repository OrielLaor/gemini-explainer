"""Send slides to the Gemini API and return their explanations."""

import os

from google import genai
from google.genai import types

from explainer.pptx_parser import Slide
from explainer.prompt_builder import SYSTEM_INSTRUCTION, build_prompt

MODEL_NAME = "gemini-3.5-flash-lite"
API_KEY_ENV_VAR = "GEMINI_API_KEY"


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


async def explain_slide(client: genai.Client, slide: Slide) -> str:
    """Send one slide to Gemini asynchronously and return its explanation."""
    response = await client.aio.models.generate_content(
        model=MODEL_NAME,
        contents=build_prompt(slide),
        config=types.GenerateContentConfig(system_instruction=SYSTEM_INSTRUCTION),
    )
    return (response.text or "").strip()
