"""Send slides to the Gemini API and return their explanations."""

import asyncio
import logging
import os

from google import genai
from google.genai import errors, types

from explainer.pptx_parser import Slide
from explainer.prompt_builder import SYSTEM_INSTRUCTION, build_prompt

MODEL_NAME = "gemini-3.5-flash-lite"
API_KEY_ENV_VAR = "GEMINI_API_KEY"

# Each request (one attempt) is cancelled if it takes longer than this.
REQUEST_TIMEOUT_SECONDS = 60
# Throttling (429) and temporary server errors are retried with exponential
# backoff: wait 2s, 4s, 8s... between attempts, up to MAX_ATTEMPTS in total.
RETRYABLE_STATUS_CODES = frozenset({429, 500, 502, 503, 504})
MAX_ATTEMPTS = 4
INITIAL_BACKOFF_SECONDS = 2.0

logger = logging.getLogger(__name__)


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


async def _request_explanation(client: genai.Client, slide: Slide) -> str:
    """Make a single Gemini request for one slide and return the reply text."""
    response = await client.aio.models.generate_content(
        model=MODEL_NAME,
        contents=build_prompt(slide),
        config=types.GenerateContentConfig(system_instruction=SYSTEM_INSTRUCTION),
    )
    return (response.text or "").strip()


async def explain_slide(client: genai.Client, slide: Slide) -> str:
    """Explain one slide, with a per-request timeout and retries on throttling.

    Raises TimeoutError if a request exceeds REQUEST_TIMEOUT_SECONDS, and
    google.genai.errors.APIError if the API keeps failing or fails with a
    non-retryable error (for example 400 or 403).
    """
    attempt = 1
    while True:
        try:
            return await asyncio.wait_for(
                _request_explanation(client, slide), timeout=REQUEST_TIMEOUT_SECONDS
            )
        except asyncio.TimeoutError:
            raise TimeoutError(
                f"Gemini did not answer within {REQUEST_TIMEOUT_SECONDS} seconds"
            ) from None
        except errors.APIError as error:
            if error.code not in RETRYABLE_STATUS_CODES or attempt >= MAX_ATTEMPTS:
                raise
            delay = INITIAL_BACKOFF_SECONDS * 2 ** (attempt - 1)
            logger.warning(
                "Slide %d: Gemini returned %s, retrying in %.0fs (attempt %d/%d)",
                slide.number, error.code, delay, attempt + 1, MAX_ATTEMPTS,
            )
            await asyncio.sleep(delay)
            attempt += 1
