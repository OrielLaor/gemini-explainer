"""Extract and clean the text of every slide in a PowerPoint (.pptx) file."""

import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pptx.shapes.base import BaseShape
from pptx.table import _Cell

# Runs of spaces, tabs and non-breaking spaces (\xa0) inside a line.
_INLINE_WHITESPACE = re.compile(r"[ \t\xa0]+")


@dataclass(frozen=True)
class Slide:
    """The text of one slide, with its original 1-based number in the deck."""

    number: int
    text: str


def clean_text(text: str) -> str:
    """Normalize raw slide text.

    Turns soft line breaks (Shift+Enter, which python-pptx returns as \\v)
    into regular newlines, collapses runs of spaces/tabs/non-breaking spaces
    into a single space, strips every line and drops empty lines.
    """
    text = text.replace("\v", "\n").replace("\r", "\n")
    lines = (_INLINE_WHITESPACE.sub(" ", line).strip() for line in text.split("\n"))
    return "\n".join(line for line in lines if line)


def _table_row_text(cells: Iterable[_Cell]) -> str:
    """Join one table row into a single line, with cells separated by " | "."""
    return " | ".join(" ".join(cell.text.split()) for cell in cells)


def _iter_shape_texts(shapes: Iterable[BaseShape]) -> Iterator[str]:
    """Yield the raw text of every text box, table row and grouped shape."""
    for shape in shapes:
        if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
            yield from _iter_shape_texts(shape.shapes)
        elif shape.has_text_frame:
            yield shape.text_frame.text
        elif getattr(shape, "has_table", False):
            for row in shape.table.rows:
                yield _table_row_text(row.cells)


def extract_slides(pptx_path: str) -> list[Slide]:
    """Return the cleaned text of each slide in the presentation.

    Slides with no text are skipped, but the remaining slides keep their
    original numbers (if slide 3 is empty, the result is 1, 2, 4, ...).
    """
    presentation = Presentation(pptx_path)
    slides: list[Slide] = []
    for number, slide in enumerate(presentation.slides, start=1):
        text = clean_text("\n".join(_iter_shape_texts(slide.shapes)))
        if text:
            slides.append(Slide(number=number, text=text))
    return slides
