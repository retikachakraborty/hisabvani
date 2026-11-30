from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .config import get_settings
from .database import Base, SessionLocal, engine
from .routes import router
from .services.accounting import get_or_create_shop
from .services.seed import is_demo_seeded, seed_demo_data


def ensure_sqlite_schema():
    with engine.connect() as conn:
        for table, col, col_type in [
            ("transaction_items", "adjustment_direction", "VARCHAR(8) NULL"),
            ("customers", "is_demo", "BOOLEAN DEFAULT 0"),
            ("products", "is_demo", "BOOLEAN DEFAULT 0"),
            ("transactions", "is_demo", "BOOLEAN DEFAULT 0"),
        ]:
            try:
                cols = [r[1] for r in conn.exec_driver_sql(f"PRAGMA table_info({table})").fetchall()]
                if cols and col not in cols:
                    conn.exec_driver_sql(f"ALTER TABLE {table} ADD COLUMN {col} {col_type}")
                    conn.commit()
            except Exception:
                pass


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Create local schema, migrate columns, and seed initial demo data if database is fresh."""
    Base.metadata.create_all(bind=engine)
    ensure_sqlite_schema()
    db = SessionLocal()
    try:
        shop = get_or_create_shop(db)
        if get_settings().auto_seed_demo and not is_demo_seeded(db, shop.id):
            seed_demo_data(db)
    except Exception as exc:
        print(f"Warning: Demo seed check failed: {exc}")
    finally:
        db.close()
    yield


app = FastAPI(
    title="HisabVani API",
    description="Voice-first bookkeeping API for small businesses.",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173", "https://hisabvani-delta.vercel.app",],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(router)


@app.get("/health", tags=["system"])
async def health_check() -> dict[str, str]:
    """Return service readiness for local development and deployment checks."""
    return {"status": "ok", "service": "hisabvani-api"}
