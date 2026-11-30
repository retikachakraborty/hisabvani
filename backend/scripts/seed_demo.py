"""Controlled demo seed script using the comprehensive seeder."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.database import Base, SessionLocal, engine
from app.services.seed import seed_demo_data


def main() -> None:
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        stats = seed_demo_data(db, force=True)
        print(f"Demo data seeded successfully: {stats}")
    finally:
        db.close()


if __name__ == "__main__":
    main()
