"""Command-line interface for the Gemini Explainer."""

import argparse
import logging
import sys
from pathlib import Path

from explainer.gemini_client import MissingApiKeyError
from explainer.pipeline import explain_presentation


def _existing_pptx(value: str) -> Path:
    """argparse type: accept only a path to an existing .pptx file."""
    path = Path(value)
    if not path.is_file():
        raise argparse.ArgumentTypeError(f"file not found: {value}")
    if path.suffix.lower() != ".pptx":
        raise argparse.ArgumentTypeError(f"not a .pptx file: {value}")
    return path


def build_parser() -> argparse.ArgumentParser:
    """Define the command-line arguments."""
    parser = argparse.ArgumentParser(
        prog="python -m explainer",
        description=(
            "Explain every slide of a PowerPoint presentation with Google Gemini "
            "and save the explanations to a JSON file."
        ),
    )
    parser.add_argument(
        "pptx_path", type=_existing_pptx, help="path to the .pptx presentation"
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        help="where to save the JSON (default: next to the presentation, "
        "with the same name and a .json extension)",
    )
    parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="also show the logs of the Gemini SDK and the HTTP client",
    )
    return parser


def _configure_logging(verbose: bool) -> None:
    """Show our progress logs; show third-party logs only in verbose mode."""
    logging.basicConfig(
        level=logging.INFO if verbose else logging.WARNING,
        format="%(levelname)s: %(message)s",
    )
    logging.getLogger("explainer").setLevel(logging.INFO)


def main(argv: list[str] | None = None) -> None:
    """Parse the arguments, explain the presentation and report where it was saved."""
    args = build_parser().parse_args(argv)
    _configure_logging(args.verbose)
    try:
        output_path = explain_presentation(args.pptx_path, args.output)
    except MissingApiKeyError as error:
        sys.exit(str(error))
    print(f"Explanations saved to {output_path}")
