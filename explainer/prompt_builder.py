"""Prompt design: the role Gemini plays and the prompt sent for each slide."""

from explainer.pptx_parser import Slide

SYSTEM_INSTRUCTION = (
    "You are a patient programming teacher. Explain lecture slides to a beginner "
    "software developer: clarify every concept that appears on the slide, add a "
    "short example where it helps, and keep it concise (one to three short "
    "paragraphs). Answer in plain text, without Markdown. "
    "Each request is one slide from the middle of a continuous lecture, and the "
    "explanations are read one after another: do not greet the reader, do not "
    "introduce the lecture, and do not mention the slide number. Start directly "
    "with the explanation."
)


def build_prompt(slide: Slide) -> str:
    """Build the user prompt that asks Gemini to explain one slide."""
    return f'Explain the following lecture slide:\n"""\n{slide.text}\n"""'
