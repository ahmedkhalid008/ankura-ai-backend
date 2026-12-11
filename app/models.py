"""SQLAlchemy ORM models for ANKURA AI."""

from datetime import datetime, timezone

from sqlalchemy import Column, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import relationship

from app.database import Base


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class FarmerProfile(Base):
    """Stores Bangladeshi farmer profile and land/AEZ context."""

    __tablename__ = "farmer_profiles"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(120), nullable=False, default="আব্দুল করিম")
    district = Column(String(100), nullable=False, default="গাজীপুর (AEZ-28)")
    land_size = Column(String(100), nullable=False, default="২ বিঘা (৬৬ শতাংশ)")
    bigha_count = Column(Float, nullable=False, default=2.0)
    soil_type = Column(String(100), nullable=False, default="দোআঁশ মাটি (Loam)")
    primary_crop = Column(String(120), nullable=False, default="বোরো ধান (BRRI dhan89)")
    created_at = Column(DateTime(timezone=True), default=_utc_now, nullable=False)
    updated_at = Column(
        DateTime(timezone=True), default=_utc_now, onupdate=_utc_now, nullable=False
    )

    expenses = relationship(
        "ExpenseEntry", back_populates="farmer", cascade="all, delete-orphan"
    )


class ExpenseEntry(Base):
    """Stores Krishi Khata farm expense records."""

    __tablename__ = "expense_entries"

    id = Column(Integer, primary_key=True, index=True)
    farmer_id = Column(Integer, ForeignKey("farmer_profiles.id"), nullable=True, index=True)
    title = Column(String(255), nullable=False)
    category = Column(String(64), nullable=False, index=True)
    amount = Column(Float, nullable=False)
    date_label = Column(String(64), nullable=False, default="আজ")
    created_at = Column(DateTime(timezone=True), default=_utc_now, nullable=False)

    farmer = relationship("FarmerProfile", back_populates="expenses")


class PestOutbreak(Base):
    """Stores community pest & disease radar alerts by district/AEZ."""

    __tablename__ = "pest_outbreaks"

    id = Column(Integer, primary_key=True, index=True)
    district = Column(String(100), nullable=False, index=True)
    crop = Column(String(120), nullable=False)
    disease = Column(String(160), nullable=False)
    severity = Column(String(64), nullable=False, default="মাঝারি")
    confidence = Column(Integer, nullable=False, default=85)
    distance_km = Column(Float, nullable=False, default=2.5)
    direction = Column(String(40), nullable=False, default="উত্তর")
    reported_count = Column(Integer, nullable=False, default=1)
    advisory_bn = Column(Text, nullable=False)
    latitude = Column(Float, nullable=True)
    longitude = Column(Float, nullable=True)
    reported_at = Column(DateTime(timezone=True), default=_utc_now, nullable=False)
