"""Entry point: python -m explainer path/to/presentation.pptx"""

import logging
import sys
from pathlib import Path

from explainer.gemini_client import MissingApiKeyError
from explainer.pipeline import explain_presentation


def main() -> None:
    """Explain the presentation given on the command line."""
    # Third-party libraries log only warnings; our own modules also log progress.
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s: %(message)s")
    logging.getLogger("explainer").setLevel(logging.INFO)
    if len(sys.argv) != 2:
        sys.exit("Usage: python -m explainer path/to/presentation.pptx")
    pptx_path = Path(sys.argv[1])
    if not pptx_path.is_file():
        sys.exit(f"File not found: {pptx_path}")
    try:
        output_path = explain_presentation(pptx_path)
    except MissingApiKeyError as error:
        sys.exit(str(error))
    print(f"Explanations saved to {output_path}")


if __name__ == "__main__":
    main()
