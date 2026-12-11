"""Deterministic BARC AEZ smart fertilizer calculator router."""

from typing import NamedTuple

from fastapi import APIRouter, HTTPException, Query

from app.schemas import FertilizerDoseItem, FertilizerResponse

router = APIRouter(prefix="/api", tags=["Fertilizer Calculator"])


class CropDoseProfile(NamedTuple):
    crop_key: str
    crop_name_bn: str
    urea_per_bigha: float
    tsp_per_bigha: float
    mop_per_bigha: float
    gypsum_per_bigha: float
    zinc_per_bigha: float
    advisory_bn: str


# Baseline BARC recommendations per bigha (33 decimal) for Loam soil
BARC_CROP_PROFILES: dict[str, CropDoseProfile] = {
    "boro": CropDoseProfile(
        crop_key="boro",
        crop_name_bn="বোরো ধান (BRRI dhan89)",
        urea_per_bigha=36.0,
        tsp_per_bigha=14.0,
        mop_per_bigha=18.0,
        gypsum_per_bigha=12.0,
        zinc_per_bigha=1.5,
        advisory_bn="BARC গাইডলাইন অনুযায়ী চারা রোপণের ১৫, ৩০ ও ৪৫ দিন পর ইউরিয়া উপরিপ্রয়োগ করুন এবং জমিতে ছিপছিপে পানি রাখুন।",
    ),
    "aman": CropDoseProfile(
        crop_key="aman",
        crop_name_bn="আমন ধান (BRRI dhan87)",
        urea_per_bigha=26.0,
        tsp_per_bigha=10.0,
        mop_per_bigha=14.0,
        gypsum_per_bigha=9.0,
        zinc_per_bigha=1.0,
        advisory_bn="আমন মৌসুমে রোপণের ১৫–২০ দিন পর প্রথম কিস্তি এবং কাইচ থোড় আসার আগে শেষ কিস্তি ইউরিয়া প্রয়োগ করুন।",
    ),
    "aus": CropDoseProfile(
        crop_key="aus",
        crop_name_bn="আউশ ধান (BRRI dhan48)",
        urea_per_bigha=22.0,
        tsp_per_bigha=9.0,
        mop_per_bigha=12.0,
        gypsum_per_bigha=8.0,
        zinc_per_bigha=1.0,
        advisory_bn="আউশ ধানে অতিবৃষ্টি থাকলে পানি নিষ্কাশনের পর ইউরিয়া সার প্রয়োগ করুন।",
    ),
    "potato": CropDoseProfile(
        crop_key="potato",
        crop_name_bn="আলু (BARI Alu-25)",
        urea_per_bigha=42.0,
        tsp_per_bigha=28.0,
        mop_per_bigha=34.0,
        gypsum_per_bigha=15.0,
        zinc_per_bigha=2.0,
        advisory_bn="আলু রোপণের সময় অর্ধেক ইউরিয়া ও পটাশ এবং ৩০–৩৫ দিন পর মাটি তোলার সময় বাকি অর্ধেক সার প্রয়োগ করুন।",
    ),
    "mustard": CropDoseProfile(
        crop_key="mustard",
        crop_name_bn="সরিষা (BARI Sarisha-14)",
        urea_per_bigha=28.0,
        tsp_per_bigha=20.0,
        mop_per_bigha=12.0,
        gypsum_per_bigha=18.0,
        zinc_per_bigha=1.0,
        advisory_bn="সরিষার তেল ও দানা পুষ্ট করতে জিপসাম (সালফার) ও বোরন সময়মতো জমি তৈরির সময় মিশিয়ে দিন।",
    ),
    "wheat": CropDoseProfile(
        crop_key="wheat",
        crop_name_bn="গম (BARI Gom-33)",
        urea_per_bigha=30.0,
        tsp_per_bigha=20.0,
        mop_per_bigha=15.0,
        gypsum_per_bigha=14.0,
        zinc_per_bigha=1.2,
        advisory_bn="গম বপনের ১৭–২১ দিন পর প্রথম সেচের আগে বাকি এক-তৃতীয়াংশ ইউরিয়া উপরিপ্রয়োগ করুন।",
    ),
    "maize": CropDoseProfile(
        crop_key="maize",
        crop_name_bn="ভুট্টা (BARI Hybrid Maize)",
        urea_per_bigha=55.0,
        tsp_per_bigha=30.0,
        mop_per_bigha=26.0,
        gypsum_per_bigha=18.0,
        zinc_per_bigha=2.0,
        advisory_bn="ভুট্টার গাছ হাঁটু সমান হলে এবং মোচা বের হওয়ার আগে যথাক্রমে দ্বিতীয় ও তৃতীয় কিস্তি ইউরিয়া প্রয়োগ করুন।",
    ),
    "tomato": CropDoseProfile(
        crop_key="tomato",
        crop_name_bn="টমেটো (BARI Tomato-14)",
        urea_per_bigha=38.0,
        tsp_per_bigha=26.0,
        mop_per_bigha=24.0,
        gypsum_per_bigha=12.0,
        zinc_per_bigha=1.5,
        advisory_bn="টমেটো চারা রোপণের ২১ ও ৩৫ দিন পর রিং পদ্ধতিতে সার প্রয়োগ করে হালকা সেচ দিন।",
    ),
}

CROP_ALIASES: dict[str, str] = {
    "boro": "boro",
    "বোরো": "boro",
    "বোরো ধান": "boro",
    "rice": "boro",
    "ধান": "boro",
    "aman": "aman",
    "আমন": "aman",
    "আমন ধান": "aman",
    "aus": "aus",
    "আউশ": "aus",
    "আউশ ধান": "aus",
    "potato": "potato",
    "আলু": "potato",
    "mustard": "mustard",
    "সরিষা": "mustard",
    "wheat": "wheat",
    "গম": "wheat",
    "maize": "maize",
    "ভুট্টা": "maize",
    "tomato": "tomato",
    "টমেটো": "tomato",
}

SOIL_ADJUSTMENTS: dict[str, tuple[str, dict[str, float], str]] = {
    "loam": (
        "দোআঁশ মাটি (Loam)",
        {"urea": 1.0, "tsp": 1.0, "mop": 1.0, "gypsum": 1.0, "zinc": 1.0},
        "দোআঁশ মাটির পুষ্টি ধারণক্ষমতা আদর্শ হওয়ায় BARC-এর পূর্ণ সুষম মাত্রা অনুসরণ করা হয়েছে।",
    ),
    "clay": (
        "এঁটেল মাটি (Clay)",
        {"urea": 0.95, "tsp": 1.05, "mop": 0.9, "gypsum": 1.0, "zinc": 1.0},
        "এঁটেল মাটিতে পটাশ ও নাইট্রোজেন ধীরগতিতে মুক্ত হয় এবং ফসফরাস বেশি আবদ্ধ থাকে—তাই টিএসপি সামান্য বাড়ানো ও পটাশ সমন্বয় করা হয়েছে।",
    ),
    "sandy_loam": (
        "বেলে দোআঁশ (Sandy Loam)",
        {"urea": 1.1, "tsp": 1.0, "mop": 1.15, "gypsum": 1.1, "zinc": 1.1},
        "বেলে দোআঁশ মাটিতে সেচ ও বৃষ্টির সাথে সার চুইয়ে নষ্ট হওয়ার প্রবণতা বেশি—তাই ইউরিয়া ও পটাশ ১০–১৫% বেশি এবং কিস্তিতে প্রয়োগের পরামর্শ দেওয়া হলো।",
    ),
}


def _resolve_crop(raw_crop: str) -> CropDoseProfile:
    cleaned = raw_crop.strip().lower()
    if cleaned in BARC_CROP_PROFILES:
        return BARC_CROP_PROFILES[cleaned]
    if cleaned in CROP_ALIASES:
        return BARC_CROP_PROFILES[CROP_ALIASES[cleaned]]
    for alias, key in CROP_ALIASES.items():
        if alias in cleaned:
            return BARC_CROP_PROFILES[key]

    supported = ", ".join(p.crop_name_bn for p in BARC_CROP_PROFILES.values())
    raise HTTPException(
        status_code=400,
        detail=f"অসমর্থিত ফসল: '{raw_crop}'। সমর্থিত ফসল: {supported}",
    )


def _resolve_soil(raw_soil: str) -> tuple[str, dict[str, float], str]:
    lowered = raw_soil.strip().lower()
    if "sandy" in lowered or "বেলে" in lowered:
        return SOIL_ADJUSTMENTS["sandy_loam"]
    if "clay" in lowered or "এঁটেল" in lowered:
        return SOIL_ADJUSTMENTS["clay"]
    return SOIL_ADJUSTMENTS["loam"]


@router.get("/fertilizer", response_model=FertilizerResponse)
def calculate_fertilizer(
    crop: str = Query(default="boro", description="Crop key or Bangla name (e.g. boro, potato, mustard)"),
    bigha: float = Query(default=1.0, gt=0, le=500, description="Land area in bigha (1 bigha = 33 decimal)"),
    soil_type: str = Query(
        default="দোআঁশ মাটি (Loam)",
        description="Soil type: Loam, Clay, or Sandy Loam",
    ),
) -> FertilizerResponse:
    """Compute deterministic BARC AEZ fertilizer doses in kg with Bangla split-application instructions."""
    profile = _resolve_crop(crop)
    canonical_soil, multipliers, soil_note = _resolve_soil(soil_type)

    urea_per_bigha = round(profile.urea_per_bigha * multipliers["urea"], 2)
    tsp_per_bigha = round(profile.tsp_per_bigha * multipliers["tsp"], 2)
    mop_per_bigha = round(profile.mop_per_bigha * multipliers["mop"], 2)
    gypsum_per_bigha = round(profile.gypsum_per_bigha * multipliers["gypsum"], 2)
    zinc_per_bigha = round(profile.zinc_per_bigha * multipliers["zinc"], 2)

    urea_total = round(urea_per_bigha * bigha, 2)
    tsp_total = round(tsp_per_bigha * bigha, 2)
    mop_total = round(mop_per_bigha * bigha, 2)
    gypsum_total = round(gypsum_per_bigha * bigha, 2)
    zinc_total = round(zinc_per_bigha * bigha, 2)

    urea_split = round(urea_total / 3.0, 2)
    mop_basal = round(mop_total * 0.5, 2)
    mop_top = round(mop_total - mop_basal, 2)

    doses = [
        FertilizerDoseItem(
            key="urea",
            name_bn="ইউরিয়া (Urea)",
            total_kg=urea_total,
            per_bigha_kg=urea_per_bigha,
            split_instruction_bn=(
                f"৩ কিস্তিতে ({urea_split} কেজি করে) উপরিপ্রয়োগ: রোপণের ১৫, ৩০ ও ৪৫ দিন পর প্রয়োগ করুন।"
            ),
        ),
        FertilizerDoseItem(
            key="tsp",
            name_bn="টিএসপি (TSP)",
            total_kg=tsp_total,
            per_bigha_kg=tsp_per_bigha,
            split_instruction_bn=(
                f"সম্পূর্ণ {tsp_total} কেজি শেষ চাষের সময় মাটির সাথে ভালোভাবে মিশিয়ে দিন।"
            ),
        ),
        FertilizerDoseItem(
            key="mop",
            name_bn="এমওপি / পটাশ (MoP)",
            total_kg=mop_total,
            per_bigha_kg=mop_per_bigha,
            split_instruction_bn=(
                f"২ কিস্তিতে প্রয়োগ: শেষ চাষে {mop_basal} কেজি এবং রোপণের ৩০–৩৫ দিন পর বাকি {mop_top} কেজি।"
            ),
        ),
        FertilizerDoseItem(
            key="gypsum",
            name_bn="জিপসাম (Gypsum)",
            total_kg=gypsum_total,
            per_bigha_kg=gypsum_per_bigha,
            split_instruction_bn=(
                f"জমি তৈরির শেষ চাষে সম্পূর্ণ {gypsum_total} কেজি প্রয়োগ করুন।"
            ),
        ),
        FertilizerDoseItem(
            key="zinc",
            name_bn="দস্তা / জিংক সালফেট (Zinc)",
            total_kg=zinc_total,
            per_bigha_kg=zinc_per_bigha,
            split_instruction_bn=(
                f"চারা রোপণের আগে {zinc_total} কেজি ছিটিয়ে দিন (টিএসপির সাথে একত্রে মেশাবেন না)।"
            ),
        ),
    ]

    total_fertilizer = round(
        urea_total + tsp_total + mop_total + gypsum_total + zinc_total, 2
    )

    return FertilizerResponse(
        crop_key=profile.crop_key,
        crop_name_bn=profile.crop_name_bn,
        bigha=round(bigha, 2),
        area_decimal=round(bigha * 33.0, 1),
        soil_type=canonical_soil,
        soil_factor_note_bn=soil_note,
        doses=doses,
        total_fertilizer_kg=total_fertilizer,
        advisory_bn=profile.advisory_bn,
        source="BARC Fertilizer Recommendation Guide (AEZ Deterministic Model)",
    )
