"""Connection to the system's SQLite database.

Import `engine` from here to work with the database.
"""

from pathlib import Path

from sqlalchemy import create_engine

# Resolved relative to this file, so every component uses the same DB file
# no matter which working directory it is started from.
DB_PATH = Path(__file__).resolve().parent / "gemini_explainer.db"

engine = create_engine(f"sqlite:///{DB_PATH}")
