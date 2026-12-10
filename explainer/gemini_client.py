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
# Throttling (429) and temporary server errors are retried. If Gemini says how
# long to wait (retryDelay), we wait that long; otherwise we back off
# exponentially: 2s, 4s, 8s, 16s, 32s (capped at 60s). Together the waits span
# more than a minute, so a per-minute free-tier quota has time to reset.
RETRYABLE_STATUS_CODES = frozenset({429, 500, 502, 503, 504})
MAX_ATTEMPTS = 6
INITIAL_BACKOFF_SECONDS = 2.0
MAX_BACKOFF_SECONDS = 60.0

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


def _suggested_retry_delay(error: errors.APIError) -> float | None:
    """Return the wait time (in seconds) Gemini suggests in an error, if any.

    A 429 response body looks like:
    {"error": {"details": [{"@type": "...RetryInfo", "retryDelay": "37s"}]}}
    """
    body = error.details if isinstance(error.details, dict) else {}
    error_body = body.get("error")
    details = error_body.get("details", []) if isinstance(error_body, dict) else []
    for detail in details:
        delay = detail.get("retryDelay") if isinstance(detail, dict) else None
        if isinstance(delay, str) and delay.endswith("s"):
            try:
                return float(delay[:-1])
            except ValueError:
                return None
    return None


def _backoff_delay(error: errors.APIError, attempt: int) -> float:
    """Seconds to wait before the next attempt: Gemini's hint, else exponential.

    Both are capped at MAX_BACKOFF_SECONDS: when the daily quota runs out, Gemini
    may suggest waiting for hours, and we would rather fail the slide than hang.
    """
    suggested = _suggested_retry_delay(error)
    if suggested is not None:
        return min(suggested, MAX_BACKOFF_SECONDS)
    return min(INITIAL_BACKOFF_SECONDS * 2 ** (attempt - 1), MAX_BACKOFF_SECONDS)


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
            delay = _backoff_delay(error, attempt)
            logger.warning(
                "Slide %d: Gemini returned %s, retrying in %.0fs (attempt %d/%d)",
                slide.number, error.code, delay, attempt + 1, MAX_ATTEMPTS,
            )
            await asyncio.sleep(delay)
            attempt += 1
