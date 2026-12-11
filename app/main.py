"""ANKURA AI FastAPI application entry point."""

from contextlib import asynccontextmanager
import os

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import inspect, text
from sqlalchemy.orm import Session

from app.database import Base, SessionLocal, engine
from app.models import ExpenseEntry, FarmerProfile, PestOutbreak
from app.routers import agritube, assistant, doctor, fertilizer, khata, radar, weather

load_dotenv()


def _ensure_pest_outbreak_geo_columns() -> None:
    """Add latitude/longitude columns to pest_outbreaks if upgrading an existing SQLite/Postgres DB."""
    inspector = inspect(engine)
    if "pest_outbreaks" not in inspector.get_table_names():
        return
    existing_cols = {col["name"] for col in inspector.get_columns("pest_outbreaks")}
    with engine.begin() as conn:
        if "latitude" not in existing_cols:
            conn.execute(text("ALTER TABLE pest_outbreaks ADD COLUMN latitude FLOAT"))
        if "longitude" not in existing_cols:
            conn.execute(text("ALTER TABLE pest_outbreaks ADD COLUMN longitude FLOAT"))


def _seed_initial_data(db: Session) -> None:
    """Seed initial demo farmer, Krishi Khata entries, and Gazipur/Bogura pest radar alerts."""
    farmer = db.query(FarmerProfile).first()
    if farmer is None:
        farmer = FarmerProfile(
            name="আব্দুল করিম",
            district="গাজীপুর (AEZ-28)",
            land_size="২ বিঘা (৬৬ শতাংশ)",
            bigha_count=2.0,
            soil_type="দোআঁশ মাটি (Loam)",
            primary_crop="বোরো ধান (BRRI dhan89)",
        )
        db.add(farmer)
        db.commit()
        db.refresh(farmer)

    if db.query(ExpenseEntry).count() == 0:
        db.add_all(
            [
                ExpenseEntry(
                    farmer_id=farmer.id,
                    title="উন্নত মানের বোরো ধানের বীজ ক্রয়",
                    category="বীজ",
                    amount=1800.0,
                    date_label="০২ ডিসেম্বর",
                ),
                ExpenseEntry(
                    farmer_id=farmer.id,
                    title="জমি চাষ ও পাওয়ার টিলার ভাড়া",
                    category="যন্ত্র ও শ্রম",
                    amount=3200.0,
                    date_label="০৫ ডিসেম্বর",
                ),
                ExpenseEntry(
                    farmer_id=farmer.id,
                    title="ইউরিয়া ও টিএসপি সার প্রয়োগ",
                    category="সার",
                    amount=2450.0,
                    date_label="০৯ ডিসেম্বর",
                ),
            ]
        )
        db.commit()

    existing_outbreaks = db.query(PestOutbreak).all()
    if not existing_outbreaks:
        db.add_all(
            [
                PestOutbreak(
                    district="গাজীপুর (AEZ-28)",
                    crop="বোরো ধান",
                    disease="ধানের বাদামি দাগ রোগ (Brown Spot)",
                    severity="মাঝারি",
                    confidence=92,
                    distance_km=2.4,
                    direction="উত্তর",
                    reported_count=4,
                    latitude=24.0215,
                    longitude=90.4203,
                    advisory_bn="গত ২৪ ঘণ্টায় ৪টি জমিতে শনাক্ত হয়েছে। আগাম সতর্কতা হিসেবে জমির আইল পরিষ্কার রাখুন।",
                ),
                PestOutbreak(
                    district="গাজীপুর (AEZ-28)",
                    crop="টমেটো",
                    disease="টমেটোর নাবি ধ্বসা (Late Blight)",
                    severity="উচ্চ",
                    confidence=88,
                    distance_km=4.1,
                    direction="পূর্ব",
                    reported_count=3,
                    latitude=23.9999,
                    longitude=90.4605,
                    advisory_bn="কুয়াশাচ্ছন্ন আবহাওয়ায় দ্রুত ছড়াতে পারে—আগাম ছত্রাকনাশক প্রস্তুতি রাখুন।",
                ),
                PestOutbreak(
                    district="বগুড়া (AEZ-4)",
                    crop="আলু (BARI Alu-25)",
                    disease="আলুর নাবি ধ্বসা রোগ (Late Blight)",
                    severity="উচ্চ",
                    confidence=91,
                    distance_km=2.9,
                    direction="উত্তর-পশ্চিম",
                    reported_count=5,
                    latitude=24.8650,
                    longitude=89.3570,
                    advisory_bn="বগুড়ার আলু জমিতে কুয়াশার কারণে ধ্বসা রোগ দেখা দিয়েছে—আগাম মেটালাক্সিল+ম্যানকোজেব স্প্রে প্রস্তুতি রাখুন।",
                ),
            ]
        )
        db.commit()
    else:
        # Backfill coordinates on pre-existing seeded rows if missing
        updated = False
        for row in existing_outbreaks:
            if row.latitude is None or row.longitude is None:
                if "গাজীপুর" in row.district and "বাদামি" in row.disease:
                    row.latitude, row.longitude = 24.0215, 90.4203
                elif "গাজীপুর" in row.district:
                    row.latitude, row.longitude = 23.9999, 90.4605
                else:
                    row.latitude, row.longitude = 24.8650, 89.3570
                updated = True
        if updated:
            db.commit()

        has_seeded_bogura = (
            db.query(PestOutbreak)
            .filter(
                PestOutbreak.district == "বগুড়া (AEZ-4)",
                PestOutbreak.disease == "আলুর নাবি ধ্বসা রোগ (Late Blight)",
            )
            .first()
        )
        if not has_seeded_bogura:
            db.add(
                PestOutbreak(
                    district="বগুড়া (AEZ-4)",
                    crop="আলু (BARI Alu-25)",
                    disease="আলুর নাবি ধ্বসা রোগ (Late Blight)",
                    severity="উচ্চ",
                    confidence=91,
                    distance_km=2.9,
                    direction="উত্তর-পশ্চিম",
                    reported_count=5,
                    latitude=24.8650,
                    longitude=89.3570,
                    advisory_bn="বগুড়ার আলু জমিতে কুয়াশার কারণে ধ্বসা রোগ দেখা দিয়েছে—আগাম মেটালাক্সিল+ম্যানকোজেব স্প্রে প্রস্তুতি রাখুন।",
                )
            )
            db.commit()


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Initialize database schema and initial records on startup."""
    Base.metadata.create_all(bind=engine)
    _ensure_pest_outbreak_geo_columns()
    with SessionLocal() as db:
        _seed_initial_data(db)
    yield


app = FastAPI(
    title="ANKURA AI (অঙ্কুর AI) Backend",
    description="Bangla-first smart agriculture platform API for Bangladesh.",
    version="1.1.0",
    lifespan=lifespan,
)

cors_origins = [
    "http://localhost:5173",
    "https://ankura-ai.vercel.app",
    "*",
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(weather.router)
app.include_router(agritube.router)
app.include_router(khata.router)
app.include_router(fertilizer.router)
app.include_router(doctor.router)
app.include_router(assistant.router)
app.include_router(radar.router)


@app.get("/", tags=["Health"])
def read_root() -> dict:
    """Service root endpoint returning operational status and available routes."""
    return {
        "service": "ANKURA AI Backend",
        "status": "ok",
        "message_bn": "অঙ্কুর AI (ANKURA AI) স্মার্ট কৃষি প্ল্যাটফর্ম API সচল রয়েছে।",
        "environment": os.getenv("APP_ENV", "development"),
        "endpoints": [
            "/api/weather?district=গাজীপুর (AEZ-28)",
            "/api/agritube?q=ধান চাষ ও রোগ দমন&category=all",
            "/api/khata",
            "/api/fertilizer?crop=boro&bigha=2&soil_type=দোআঁশ মাটি (Loam)",
            "/api/doctor/diagnose",
            "/api/assistant/ask",
            "/api/radar/outbreaks?district=গাজীপুর (AEZ-28)&radius_km=5",
            "/api/bazar/prices?district=গাজীপুর (AEZ-28)",
        ],
    }


@app.get("/health", tags=["Health"])
def health_check() -> dict[str, str]:
    """Lightweight health check endpoint for uptime monitoring."""
    return {"status": "healthy"}
