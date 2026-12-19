"""Create the database file and its tables.

Run with: python -m db.init_db

Only missing tables are created; an existing table is never updated. After a
change in models.py, delete the DB file and run this script again.
"""

from db.engine import DB_PATH, engine
from db.models import Base


def main() -> None:
    """Create all the tables that don't exist yet."""
    Base.metadata.create_all(engine)
    print(f"Database is ready: {DB_PATH}")


if __name__ == "__main__":
    main()
