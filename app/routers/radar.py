"""Community Pest Radar (Haversine geospatial filtering) & AgriBazar (DAM crop prices) router."""

from datetime import datetime, timezone
import math
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import PestOutbreak
from app.routers.weather import DISTRICTS, _resolve_district

router = APIRouter(prefix="/api", tags=["Pest Radar & AgriBazar"])


# -------------------- Haversine Helper --------------------


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Calculate great-circle distance in kilometers between two WGS84 coordinates."""
    earth_radius_km = 6371.0
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)

    a = (
        math.sin(d_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2.0) ** 2
    )
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
    return round(earth_radius_km * c, 2)


def _bearing_direction_bn(lat1: float, lon1: float, lat2: float, lon2: float) -> str:
    d_lat = lat2 - lat1
    d_lon = lon2 - lon1
    if abs(d_lat) < 1e-4 and abs(d_lon) < 1e-4:
        return "নিকটস্থ এলাকা"
    angle = math.degrees(math.atan2(d_lon, d_lat)) % 360.0
    if angle < 22.5 or angle >= 337.5:
        return "উত্তর"
    if angle < 67.5:
        return "উত্তর-পূর্ব"
    if angle < 112.5:
        return "পূর্ব"
    if angle < 157.5:
        return "দক্ষিণ-পূর্ব"
    if angle < 202.5:
        return "দক্ষিণ"
    if angle < 247.5:
        return "দক্ষিণ-পশ্চিম"
    if angle < 292.5:
        return "পশ্চিম"
    return "উত্তর-পশ্চিম"


# -------------------- Pest Radar Schemas --------------------


class OutbreakCreateRequest(BaseModel):
    district: str = Field(default="গাজীপুর (AEZ-28)", min_length=1, max_length=100)
    crop: str = Field(..., min_length=1, max_length=120)
    disease: str = Field(..., min_length=1, max_length=160)
    severity: str = Field(default="মাঝারি", max_length=64)
    confidence: int = Field(default=85, ge=0, le=100)
    latitude: Optional[float] = Field(default=None, ge=-90, le=90)
    longitude: Optional[float] = Field(default=None, ge=-180, le=180)
    advisory_bn: Optional[str] = Field(default=None)


class OutbreakItemResponse(BaseModel):
    id: int
    district: str
    crop: str
    disease: str
    severity: str
    confidence: int
    distance_km: float
    direction: str
    reported_count: int
    advisory_bn: str
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    reported_at: datetime

    model_config = ConfigDict(from_attributes=True)


class OutbreakListResponse(BaseModel):
    district: str
    aez: str
    center_latitude: float
    center_longitude: float
    radius_km: float
    total: int
    outbreaks: list[OutbreakItemResponse]


# -------------------- AgriBazar Schemas --------------------


class BazarPriceItem(BaseModel):
    crop_key: str
    crop_name_bn: str
    unit_bn: str
    wholesale_price_bdt: int
    local_haat_price_bdt: int
    spread_bdt: int
    trend_direction: Literal["up", "down", "stable"]
    trend_percent: float
    trend_label_bn: str
    recommendation_action: Literal["sell", "hold"]
    sell_hold_advice_bn: str
    market_source: str


class BazarPricesResponse(BaseModel):
    district: str
    aez: str
    updated_at: datetime
    source: str
    prices: list[BazarPriceItem]


# -------------------- Pest Radar Endpoints --------------------


@router.get("/radar/outbreaks", response_model=OutbreakListResponse)
def get_radar_outbreaks(
    district: str = Query(default="গাজীপুর (AEZ-28)", description="District name/AEZ"),
    radius_km: float = Query(default=5.0, gt=0, le=500, description="Radius in kilometers"),
    db: Session = Depends(get_db),
) -> OutbreakListResponse:
    """List anonymized community pest outbreaks within radius_km using Haversine distance."""
    meta = _resolve_district(district)
    all_rows = db.query(PestOutbreak).order_by(PestOutbreak.id.desc()).all()

    matched: list[OutbreakItemResponse] = []
    for row in all_rows:
        if row.latitude is not None and row.longitude is not None:
            dist_km = haversine_km(meta.latitude, meta.longitude, row.latitude, row.longitude)
            direction = _bearing_direction_bn(
                meta.latitude, meta.longitude, row.latitude, row.longitude
            )
        elif row.district == meta.canonical_name:
            dist_km = float(row.distance_km)
            direction = row.direction
        else:
            continue

        if dist_km <= radius_km:
            matched.append(
                OutbreakItemResponse(
                    id=row.id,
                    district=row.district,
                    crop=row.crop,
                    disease=row.disease,
                    severity=row.severity,
                    confidence=row.confidence,
                    distance_km=dist_km,
                    direction=direction,
                    reported_count=row.reported_count,
                    advisory_bn=row.advisory_bn,
                    latitude=row.latitude,
                    longitude=row.longitude,
                    reported_at=row.reported_at,
                )
            )

    matched.sort(key=lambda item: item.distance_km)

    return OutbreakListResponse(
        district=meta.canonical_name,
        aez=meta.aez,
        center_latitude=meta.latitude,
        center_longitude=meta.longitude,
        radius_km=radius_km,
        total=len(matched),
        outbreaks=matched,
    )


@router.post(
    "/radar/outbreaks",
    response_model=OutbreakItemResponse,
    status_code=status.HTTP_201_CREATED,
)
def report_radar_outbreak(
    payload: OutbreakCreateRequest,
    db: Session = Depends(get_db),
) -> OutbreakItemResponse:
    """Store an anonymized pest/disease outbreak report in the PestOutbreak table."""
    meta = _resolve_district(payload.district)
    lat = payload.latitude if payload.latitude is not None else round(meta.latitude + 0.015, 5)
    lon = payload.longitude if payload.longitude is not None else round(meta.longitude + 0.012, 5)

    dist_km = haversine_km(meta.latitude, meta.longitude, lat, lon)
    direction = _bearing_direction_bn(meta.latitude, meta.longitude, lat, lon)
    advisory_bn = (
        payload.advisory_bn.strip()
        if payload.advisory_bn and payload.advisory_bn.strip()
        else (
            f"{meta.canonical_name} এলাকায় {payload.crop}-এ {payload.disease} শনাক্ত হয়েছে। "
            "আগাম সতর্কতা হিসেবে আক্রান্ত পাতা পরীক্ষা করুন এবং প্রয়োজনে SAAO-এর পরামর্শ নিন।"
        )
    )

    outbreak = PestOutbreak(
        district=meta.canonical_name,
        crop=payload.crop.strip(),
        disease=payload.disease.strip(),
        severity=payload.severity.strip() or "মাঝারি",
        confidence=payload.confidence,
        distance_km=dist_km,
        direction=direction,
        reported_count=1,
        advisory_bn=advisory_bn,
        latitude=lat,
        longitude=lon,
        reported_at=datetime.now(timezone.utc),
    )
    db.add(outbreak)
    db.commit()
    db.refresh(outbreak)

    return OutbreakItemResponse.model_validate(outbreak)


# -------------------- AgriBazar (DAM Price Model) --------------------


# District price factors reflecting surplus production vs. urban/border demand
DISTRICT_PRICE_FACTOR: dict[str, float] = {
    "গাজীপুর (AEZ-28)": 1.04,
    "বগুড়া (AEZ-4)": 0.94,
    "যশোর (AEZ-11)": 0.97,
    "সিলেট (AEZ-20)": 1.07,
    "রংপুর (AEZ-3)": 0.92,
    "কুমিল্লা (AEZ-19)": 1.01,
}

BASE_DAM_COMMODITIES: list[dict] = [
    {
        "crop_key": "boro_rice",
        "crop_name_bn": "বোরো ধান (মিনিকেট / BRRI-89)",
        "unit_bn": "টাকা / মণ (৪০ কেজি)",
        "wholesale_base": 1320,
        "haat_base": 1240,
        "trend_direction": "up",
        "trend_percent": 4.2,
        "trend_label_bn": "গত ৭ দিনে +৪.২% ঊর্ধ্বমুখী",
        "recommendation_action": "hold",
        "sell_hold_advice_bn": "ধরে রাখুন (Hold): আর্দ্রতা ১২%-এর নিচে শুকিয়ে সংরক্ষণ করলে আগামী ২–৩ সপ্তাহে মণপ্রতি ৬০–৯০ টাকা বেশি দাম পাওয়ার সম্ভাবনা রয়েছে।",
    },
    {
        "crop_key": "potato",
        "crop_name_bn": "আলু (ডায়মন্ড / BARI Alu-25)",
        "unit_bn": "টাকা / মণ (৪০ কেজি)",
        "wholesale_base": 1180,
        "haat_base": 1090,
        "trend_direction": "up",
        "trend_percent": 6.5,
        "trend_label_bn": "গত ৭ দিনে +৬.৫% ঊর্ধ্বমুখী",
        "recommendation_action": "hold",
        "sell_hold_advice_bn": "ধরে রাখুন (Hold): হিমাগার ও পাইকারি বাজারে চাহিদা বাড়ছে—উৎপাদন অঞ্চলে তাড়াহুড়ো করে কম দামে বিক্রি না করাই লাভজনক।",
    },
    {
        "crop_key": "tomato",
        "crop_name_bn": "টমেটো (হাইব্রিড)",
        "unit_bn": "টাকা / কেজি",
        "wholesale_base": 46,
        "haat_base": 38,
        "trend_direction": "down",
        "trend_percent": -3.1,
        "trend_label_bn": "গত ৭ দিনে -৩.১% নিম্নমুখী",
        "recommendation_action": "sell",
        "sell_hold_advice_bn": "বিক্রি করুন (Sell): পচনশীল ফসল ও বাজারে সরবরাহ বাড়ায় দেরি না করে জেলা পাইকারি আড়তে সরাসরি বিক্রি করা নিরাপদ।",
    },
    {
        "crop_key": "mustard",
        "crop_name_bn": "সরিষা (BARI Sarisha-14)",
        "unit_bn": "টাকা / মণ (৪০ কেজি)",
        "wholesale_base": 3350,
        "haat_base": 3180,
        "trend_direction": "stable",
        "trend_percent": 1.1,
        "trend_label_bn": "গত ৭ দিনে +১.১% স্থিতিশীল",
        "recommendation_action": "sell",
        "sell_hold_advice_bn": "বিক্রি করুন (Sell): মিলগেট ও পাইকারি দর স্থিতিশীল ও লাভজনক পর্যায়ে আছে; শুকনো পরিষ্কার সরিষা সরাসরি পাইকারি বাজারে বিক্রি করতে পারেন।",
    },
]


@router.get("/bazar/prices", response_model=BazarPricesResponse)
def get_bazar_prices(
    district: str = Query(default="গাজীপুর (AEZ-28)", description="District name/AEZ"),
) -> BazarPricesResponse:
    """Return district-adjusted DAM wholesale vs. local haat prices with 7-day trends and Bangla sell/hold advice."""
    meta = _resolve_district(district)
    factor = DISTRICT_PRICE_FACTOR.get(meta.canonical_name, 1.0)

    prices: list[BazarPriceItem] = []
    for item in BASE_DAM_COMMODITIES:
        wholesale = int(round(item["wholesale_base"] * factor))
        local_haat = int(round(item["haat_base"] * factor))
        prices.append(
            BazarPriceItem(
                crop_key=item["crop_key"],
                crop_name_bn=item["crop_name_bn"],
                unit_bn=item["unit_bn"],
                wholesale_price_bdt=wholesale,
                local_haat_price_bdt=local_haat,
                spread_bdt=wholesale - local_haat,
                trend_direction=item["trend_direction"],
                trend_percent=item["trend_percent"],
                trend_label_bn=item["trend_label_bn"],
                recommendation_action=item["recommendation_action"],
                sell_hold_advice_bn=item["sell_hold_advice_bn"],
                market_source=f"DAM {meta.canonical_name} বাজার মনিটরিং মডেল",
            )
        )

    return BazarPricesResponse(
        district=meta.canonical_name,
        aez=meta.aez,
        updated_at=datetime.now(timezone.utc),
        source="Department of Agricultural Marketing (DAM) Regional Model",
        prices=prices,
    )
