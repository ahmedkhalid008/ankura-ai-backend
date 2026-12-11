"""Hyperlocal real-time weather router using Open-Meteo API for Bangladeshi AEZ districts."""

from datetime import datetime, timezone
import logging
from typing import NamedTuple

from fastapi import APIRouter, HTTPException, Query
import httpx

from app.schemas import WeatherResponse

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["Weather"])

OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"


class DistrictMeta(NamedTuple):
    canonical_name: str
    aez: str
    latitude: float
    longitude: float


DISTRICTS: dict[str, DistrictMeta] = {
    "গাজীপুর (AEZ-28)": DistrictMeta("গাজীপুর (AEZ-28)", "AEZ-28", 23.9999, 90.4203),
    "বগুড়া (AEZ-4)": DistrictMeta("বগুড়া (AEZ-4)", "AEZ-4", 24.8465, 89.3773),
    "যশোর (AEZ-11)": DistrictMeta("যশোর (AEZ-11)", "AEZ-11", 23.1664, 89.2081),
    "সিলেট (AEZ-20)": DistrictMeta("সিলেট (AEZ-20)", "AEZ-20", 24.8949, 91.8687),
    "রংপুর (AEZ-3)": DistrictMeta("রংপুর (AEZ-3)", "AEZ-3", 25.7439, 89.2752),
    "কুমিল্লা (AEZ-19)": DistrictMeta("কুমিল্লা (AEZ-19)", "AEZ-19", 23.4607, 91.1809),
}

DISTRICT_ALIASES: dict[str, str] = {
    "গাজীপুর": "গাজীপুর (AEZ-28)",
    "gazipur": "গাজীপুর (AEZ-28)",
    "aez-28": "গাজীপুর (AEZ-28)",
    "বগুড়া": "বগুড়া (AEZ-4)",
    "বগুড়া": "বগুড়া (AEZ-4)",
    "bogura": "বগুড়া (AEZ-4)",
    "bogra": "বগুড়া (AEZ-4)",
    "aez-4": "বগুড়া (AEZ-4)",
    "যশোর": "যশোর (AEZ-11)",
    "jashore": "যশোর (AEZ-11)",
    "jessore": "যশোর (AEZ-11)",
    "aez-11": "যশোর (AEZ-11)",
    "সিলেট": "সিলেট (AEZ-20)",
    "sylhet": "সিলেট (AEZ-20)",
    "aez-20": "সিলেট (AEZ-20)",
    "রংপুর": "রংপুর (AEZ-3)",
    "rangpur": "রংপুর (AEZ-3)",
    "aez-3": "রংপুর (AEZ-3)",
    "কুমিল্লা": "কুমিল্লা (AEZ-19)",
    "cumilla": "কুমিল্লা (AEZ-19)",
    "comilla": "কুমিল্লা (AEZ-19)",
    "aez-19": "কুমিল্লা (AEZ-19)",
}


def _resolve_district(raw_district: str) -> DistrictMeta:
    cleaned = raw_district.strip()
    if cleaned in DISTRICTS:
        return DISTRICTS[cleaned]

    lowered = cleaned.lower()
    if lowered in DISTRICT_ALIASES:
        return DISTRICTS[DISTRICT_ALIASES[lowered]]

    for alias, canonical in DISTRICT_ALIASES.items():
        if alias in lowered:
            return DISTRICTS[canonical]

    supported = ", ".join(DISTRICTS.keys())
    raise HTTPException(
        status_code=400,
        detail=f"অসমর্থিত জেলা: '{raw_district}'। অনুমোদিত জেলাসমূহ: {supported}",
    )


def _wmo_code_to_bangla(code: int, precipitation_mm: float, rain_prob: int) -> str:
    if code in (95, 96, 99):
        return "বজ্রসহ ঝড়ো বৃষ্টি"
    if code in (65, 82) or precipitation_mm >= 10.0:
        return "ভারী বৃষ্টি"
    if code in (61, 63, 80, 81) or precipitation_mm > 0.5:
        return "হালকা থেকে মাঝারি বৃষ্টি"
    if code in (51, 53, 55):
        return "গুঁড়ি গুঁড়ি বৃষ্টি"
    if code in (45, 48):
        return "কুয়াশাচ্ছন্ন আবহাওয়া"
    if code in (1, 2, 3) or rain_prob >= 40:
        return "আংশিক মেঘলা আকাশ"
    return "পরিষ্কার ও রৌদ্রোজ্জ্বল"


def _build_bangla_advisory(
    district: str,
    temp_c: float,
    humidity: float,
    wind_kmh: float,
    rain_prob: int,
    precip_mm: float,
) -> tuple[bool, str, str, str]:
    if rain_prob >= 55 or precip_mm >= 2.0:
        spraying_safe = False
        spraying_advice = (
            f"আগামী কয়েক ঘণ্টায় বৃষ্টির সম্ভাবনা {rain_prob}% (বৃষ্টিপাত {precip_mm:.1f} মি.মি.)। "
            "এখন কীটনাশক বা ছত্রাকনাশক স্প্রে করলে ওষুধ ধুয়ে নষ্ট হয়ে যাবে—স্প্রে স্থগিত রাখুন।"
        )
        irrigation_advice = (
            "প্রাকৃতিক বৃষ্টিতে জমির আর্দ্রতা পূরণ হবে—সেচ পাম্প বন্ধ রাখুন এবং নিচু জমির অতিরিক্ত পানি বের হওয়ার নালা পরিষ্কার রাখুন।"
        )
    elif wind_kmh >= 16.0:
        spraying_safe = False
        spraying_advice = (
            f"বাতাসের গতিবেগ ঘণ্টায় {wind_kmh:.1f} কি.মি. হওয়ায় স্প্রে করলে ওষুধ ছড়িয়ে পড়বে (Spray Drift)। "
            "বাতাস কমে এলে ভোর বা বিকেলে স্প্রে করুন।"
        )
        irrigation_advice = (
            f"তাপমাত্রা {temp_c:.1f}°C ও আর্দ্রতা {humidity:.0f}%। মাটির আর্দ্রতা পরীক্ষা করে প্রয়োজনে বিকেলে হালকা সেচ দিন।"
        )
    else:
        spraying_safe = True
        spraying_advice = (
            f"আবহাওয়া স্প্রে করার জন্য অনুকূল (বৃষ্টি সম্ভাবনা {rain_prob}%, বাতাস {wind_kmh:.1f} কি.মি./ঘ.)। "
            "সকাল ৮টা–১১টা অথবা বিকেল ৪টার পর অনুমোদিত মাত্রায় স্প্রে করতে পারেন।"
        )
        if temp_c >= 32.0 and humidity < 65.0:
            irrigation_advice = (
                f"তাপমাত্রা {temp_c:.1f}°C এবং আর্দ্রতা তুলনামূলক কম ({humidity:.0f}%)। "
                "ফসলের শিকড়ে রস ধরে রাখতে বিকেলে হালকা সেচ দেওয়ার পরামর্শ দেওয়া হচ্ছে।"
            )
        else:
            irrigation_advice = (
                f"{district} অঞ্চলে মাটির বর্তমান আর্দ্রতা ও তাপমাত্রা ({temp_c:.1f}°C) স্বাভাবিক রয়েছে। "
                "জমিতে ২–৩ সে.মি. ছিপছিপে পানি ধরে রাখাই যথেষ্ট (AWD পদ্ধতি অনুসরণ করুন)।"
            )

    if not spraying_safe:
        unified_alert = f"{district} সতর্কতা: {spraying_advice}"
    else:
        unified_alert = f"{district} পরামর্শ: {spraying_advice}"

    return spraying_safe, spraying_advice, irrigation_advice, unified_alert


@router.get("/weather", response_model=WeatherResponse)
async def get_weather(
    district: str = Query(
        default="গাজীপুর (AEZ-28)",
        description="Bangladeshi district with AEZ tag, e.g. 'গাজীপুর (AEZ-28)'",
    )
) -> WeatherResponse:
    """Fetch hyperlocal real-time weather from Open-Meteo with Bangla agri-advisory."""
    meta = _resolve_district(district)

    params = {
        "latitude": meta.latitude,
        "longitude": meta.longitude,
        "current": "temperature_2m,relative_humidity_2m,wind_speed_10m,precipitation,weather_code",
        "hourly": "precipitation_probability",
        "forecast_days": 1,
        "timezone": "Asia/Dhaka",
    }

    temp_c = 28.0
    humidity = 78.0
    wind_kmh = 10.5
    precip_mm = 0.0
    rain_prob = 25
    weather_code = 2
    is_live = False
    source = "Open-Meteo Real-Time API"

    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.get(OPEN_METEO_URL, params=params)
            resp.raise_for_status()
            payload = resp.json()

        current = payload.get("current", {})
        hourly = payload.get("hourly", {})
        probs = hourly.get("precipitation_probability") or []

        temp_c = float(current.get("temperature_2m", temp_c))
        humidity = float(current.get("relative_humidity_2m", humidity))
        wind_kmh = float(current.get("wind_speed_10m", wind_kmh))
        precip_mm = float(current.get("precipitation", precip_mm))
        weather_code = int(current.get("weather_code", weather_code))

        # Use maximum rain probability over the next 6 hours if available
        if probs:
            next_window = [int(p) for p in probs[:6] if p is not None]
            if next_window:
                rain_prob = max(next_window)

        is_live = True
    except Exception as exc:
        logger.warning("Open-Meteo request failed for %s: %s", meta.canonical_name, exc)
        source = "Open-Meteo Fallback (Seasonal Baseline)"

    condition_bn = _wmo_code_to_bangla(weather_code, precip_mm, rain_prob)
    spraying_safe, spraying_advice, irrigation_advice, unified_alert = _build_bangla_advisory(
        district=meta.canonical_name,
        temp_c=temp_c,
        humidity=humidity,
        wind_kmh=wind_kmh,
        rain_prob=rain_prob,
        precip_mm=precip_mm,
    )

    return WeatherResponse(
        district=meta.canonical_name,
        aez=meta.aez,
        latitude=meta.latitude,
        longitude=meta.longitude,
        temperature_c=round(temp_c, 1),
        humidity_percent=round(humidity, 1),
        wind_speed_kmh=round(wind_kmh, 1),
        rain_probability_percent=int(rain_prob),
        precipitation_mm=round(precip_mm, 2),
        condition_bn=condition_bn,
        spraying_safe=spraying_safe,
        spraying_advice_bn=spraying_advice,
        irrigation_advice_bn=irrigation_advice,
        unified_alert_bn=unified_alert,
        is_live=is_live,
        source=source,
        fetched_at=datetime.now(timezone.utc),
    )
