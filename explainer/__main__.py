"""Entry point: python -m explainer path/to/presentation.pptx"""

import sys

from explainer.pipeline import explain_presentation


def main() -> None:
    """Explain the presentation given on the command line."""
    if len(sys.argv) != 2:
        sys.exit("Usage: python -m explainer path/to/presentation.pptx")
    output_path = explain_presentation(sys.argv[1])
    print(f"Explanations saved to {output_path}")


if __name__ == "__main__":
    main()
