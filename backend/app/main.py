from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .config import get_settings
from .database import Base, SessionLocal, engine
from .routes import router
from .services.accounting import get_or_create_shop
from .services.seed import is_demo_seeded, remove_legacy_test_customer, repair_legacy_demo_sales, seed_demo_data


def ensure_sqlite_schema():
    if engine.dialect.name != "sqlite":
        return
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
        # One-time, exact cleanup for an old manual Docker persistence test.
        # It is separate from seed data and is safe on every restart.
        remove_legacy_test_customer(db)
        repair_legacy_demo_sales(db)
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
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173", "https://hisabvani-delta.vercel.app"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

import logging
from fastapi import Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

logger = logging.getLogger("hisabvani")


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    errors = exc.errors()
    error_summaries = []
    for err in errors:
        loc = " -> ".join(str(l) for l in err.get("loc", []))
        msg = err.get("msg", "")
        error_type = err.get("type", "")
        error_summaries.append(f"[{loc}]: {msg} ({error_type})")
    logger.warning(
        f"Request validation failure on {request.method} {request.url.path}: {'; '.join(error_summaries)}"
    )
    formatted_detail = "; ".join(error_summaries)
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={"detail": formatted_detail, "errors": errors},
    )


app.include_router(router)


@app.get("/health", tags=["system"])
async def health_check() -> dict[str, str]:
    """Return service readiness for local development and deployment checks."""
    return {"status": "ok", "service": "hisabvani-api"}
