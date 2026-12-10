"""Entry point: python -m explainer path/to/presentation.pptx"""

import logging
import sys

from explainer.gemini_client import MissingApiKeyError
from explainer.pipeline import explain_presentation


def main() -> None:
    """Explain the presentation given on the command line."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    if len(sys.argv) != 2:
        sys.exit("Usage: python -m explainer path/to/presentation.pptx")
    try:
        output_path = explain_presentation(sys.argv[1])
    except MissingApiKeyError as error:
        sys.exit(str(error))
    print(f"Explanations saved to {output_path}")


if __name__ == "__main__":
    main()
