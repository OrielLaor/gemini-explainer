"""Folders of the files that the Web API and the Explainer share."""

from pathlib import Path

# Resolved relative to this file, so every component uses the same folders
# no matter which working directory it is started from.
DATA_DIR = Path(__file__).resolve().parent.parent / "data"
UPLOADS_DIR = DATA_DIR / "uploads"
OUTPUTS_DIR = DATA_DIR / "outputs"
