"""Pydantic v2 request and response schemas for ANKURA AI."""

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field


# -------------------- Farmer Profile --------------------


class FarmerProfileBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    district: str = Field(..., min_length=1, max_length=100)
    land_size: str = Field(..., min_length=1, max_length=100)
    bigha_count: float = Field(..., gt=0)
    soil_type: str = Field(..., min_length=1, max_length=100)
    primary_crop: str = Field(..., min_length=1, max_length=120)


class FarmerProfileCreate(FarmerProfileBase):
    pass


class FarmerProfileResponse(FarmerProfileBase):
    id: int
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


# -------------------- Pest Outbreak --------------------


class PestOutbreakBase(BaseModel):
    district: str
    crop: str
    disease: str
    severity: str = "মাঝারি"
    confidence: int = Field(default=85, ge=0, le=100)
    distance_km: float = Field(default=2.5, ge=0)
    direction: str = "উত্তর"
    reported_count: int = Field(default=1, ge=1)
    advisory_bn: str
    latitude: Optional[float] = None
    longitude: Optional[float] = None


class PestOutbreakCreate(PestOutbreakBase):
    pass


class PestOutbreakResponse(PestOutbreakBase):
    id: int
    reported_at: datetime

    model_config = ConfigDict(from_attributes=True)


# -------------------- Krishi Khata (Expenses & ROI) --------------------


class ExpenseCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=255, description="খরচের বিবরণ (বাংলা বা ইংরেজি)")
    amount: Optional[float] = Field(
        default=None,
        gt=0,
        description="টাকার পরিমাণ; না দিলে বিবরণ থেকে স্বয়ংক্রিয়ভাবে নির্ণয় করা হবে",
    )
    category: Optional[str] = Field(
        default=None,
        description="ঐচ্ছিক ক্যাটাগরি (না দিলে স্বয়ংক্রিয়ভাবে সার/বীজ/সেচ/যন্ত্র ও শ্রম নির্ধারিত হবে)",
    )
    date_label: Optional[str] = Field(default="আজ", max_length=64)
    farmer_id: Optional[int] = Field(default=None)


class ExpenseResponse(BaseModel):
    id: int
    farmer_id: Optional[int] = None
    title: str
    category: str
    amount: float
    date_label: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class CategoryBreakdownItem(BaseModel):
    category: str
    total_amount: float
    count: int
    share_percent: float


class KhataROISummary(BaseModel):
    bigha_count: float
    total_expense: float
    estimated_gross_revenue: float
    net_estimated_profit: float
    roi_percentage: float
    cost_per_bigha: float
    revenue_per_bigha: float
    profit_status_bn: str
    category_breakdown: list[CategoryBreakdownItem]


class KhataListResponse(BaseModel):
    entries: list[ExpenseResponse]
    summary: KhataROISummary


class KhataCreateResponse(BaseModel):
    entry: ExpenseResponse
    auto_classified: bool
    summary: KhataROISummary


# -------------------- Weather --------------------


class WeatherResponse(BaseModel):
    district: str
    aez: str
    latitude: float
    longitude: float
    temperature_c: float
    humidity_percent: float
    wind_speed_kmh: float
    rain_probability_percent: int
    precipitation_mm: float
    condition_bn: str
    spraying_safe: bool
    spraying_advice_bn: str
    irrigation_advice_bn: str
    unified_alert_bn: str
    is_live: bool
    source: str
    fetched_at: datetime


# -------------------- AgriTube --------------------


class AgriVideoItem(BaseModel):
    id: str
    title: str
    channel: str
    category: str
    duration: str
    thumbnail_url: str
    embed_url: str
    watch_url: str
    source: str


class AgriTubeResponse(BaseModel):
    query: str
    category: str
    total: int
    source: str
    guardrail_passed: bool
    videos: list[AgriVideoItem]


# -------------------- Fertilizer Calculator --------------------


class FertilizerDoseItem(BaseModel):
    key: str
    name_bn: str
    total_kg: float
    per_bigha_kg: float
    split_instruction_bn: str


class FertilizerResponse(BaseModel):
    crop_key: str
    crop_name_bn: str
    bigha: float
    area_decimal: float
    soil_type: str
    soil_factor_note_bn: str
    doses: list[FertilizerDoseItem]
    total_fertilizer_kg: float
    advisory_bn: str
    source: str
