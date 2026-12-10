"""Prompt design: the role Gemini plays and the prompt sent for each slide."""

from explainer.pptx_parser import Slide

SYSTEM_INSTRUCTION = (
    "You are a patient programming teacher. Explain lecture slides to a beginner "
    "software developer: clarify every concept that appears on the slide, add a "
    "short example where it helps, and keep it concise (one to three short "
    "paragraphs). Answer in plain text, without Markdown."
)


def build_prompt(slide: Slide) -> str:
    """Build the user prompt that asks Gemini to explain one slide."""
    return (
        f"Please explain slide {slide.number} of a lecture presentation.\n\n"
        f'Slide content:\n"""\n{slide.text}\n"""'
    )
