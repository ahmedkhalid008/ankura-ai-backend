"""Hyperlocal real-time weather router with Open-Meteo primary, wttr.in fallback, and TTL cache."""

from datetime import datetime, timezone
import logging
import time
from typing import NamedTuple

from fastapi import APIRouter, HTTPException, Query
import httpx

from app.schemas import WeatherResponse

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["Weather"])

OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"
WTTR_URL_TEMPLATE = "https://wttr.in/{lat},{lon}?format=j1"

CACHE_TTL_SECONDS = 15 * 60  # 15 minutes
OPEN_METEO_TIMEOUT_SECONDS = 8.0
WTTR_TIMEOUT_SECONDS = 5.0

# Lightweight in-memory TTL cache keyed by canonical district name:
# {district: (monotonic_expires_at, WeatherResponse)}
_WEATHER_CACHE: dict[str, tuple[float, WeatherResponse]] = {}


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


def _get_cached_weather(district_key: str) -> WeatherResponse | None:
    entry = _WEATHER_CACHE.get(district_key)
    if entry is None:
        return None
    expires_at, cached = entry
    if time.monotonic() >= expires_at:
        _WEATHER_CACHE.pop(district_key, None)
        return None
    return cached.model_copy(update={"source": f"cache ({cached.source})"})


def _set_cached_weather(district_key: str, response: WeatherResponse) -> None:
    _WEATHER_CACHE[district_key] = (time.monotonic() + CACHE_TTL_SECONDS, response)


def _wwo_code_to_wmo(wwo_code: int) -> int:
    """Map common WorldWeatherOnline (wttr.in) condition codes to WMO codes."""
    if wwo_code in (200, 386, 389, 392, 395):
        return 95
    if wwo_code in (305, 308, 359):
        return 65
    if wwo_code in (293, 296, 299, 302, 353, 356):
        return 61
    if wwo_code in (176, 263, 266, 281, 284):
        return 51
    if wwo_code in (143, 248, 260):
        return 45
    if wwo_code == 113:
        return 0
    if wwo_code in (116, 119, 122):
        return 2
    return 2


async def _fetch_open_meteo(meta: DistrictMeta) -> tuple[float, float, float, float, int, int]:
    params = {
        "latitude": meta.latitude,
        "longitude": meta.longitude,
        "current": "temperature_2m,relative_humidity_2m,wind_speed_10m,precipitation,weather_code",
        "hourly": "precipitation_probability",
        "forecast_days": 1,
        "timezone": "Asia/Dhaka",
    }

    async with httpx.AsyncClient(timeout=OPEN_METEO_TIMEOUT_SECONDS) as client:
        resp = await client.get(OPEN_METEO_URL, params=params)
        resp.raise_for_status()
        payload = resp.json()

    current = payload.get("current")
    if not isinstance(current, dict):
        raise ValueError("Missing 'current' object in Open-Meteo response")

    temp_c = float(current["temperature_2m"])
    humidity = float(current["relative_humidity_2m"])
    wind_kmh = float(current["wind_speed_10m"])
    precip_mm = float(current.get("precipitation", 0.0))
    weather_code = int(current.get("weather_code", 2))

    rain_prob = 25
    hourly = payload.get("hourly") or {}
    probs = hourly.get("precipitation_probability") or []
    if probs:
        next_window = [int(p) for p in probs[:6] if p is not None]
        if next_window:
            rain_prob = max(next_window)

    return temp_c, humidity, wind_kmh, precip_mm, rain_prob, weather_code


async def _fetch_wttr(meta: DistrictMeta) -> tuple[float, float, float, float, int, int]:
    url = WTTR_URL_TEMPLATE.format(lat=meta.latitude, lon=meta.longitude)

    async with httpx.AsyncClient(timeout=WTTR_TIMEOUT_SECONDS, follow_redirects=True) as client:
        resp = await client.get(url, headers={"Accept": "application/json"})
        resp.raise_for_status()
        payload = resp.json()

    conditions = payload.get("current_condition")
    if not conditions or not isinstance(conditions, list):
        raise ValueError("Missing 'current_condition' list in wttr.in response")

    current = conditions[0]
    temp_c = float(current["temp_C"])
    humidity = float(current["humidity"])
    wind_kmh = float(current["windspeedKmph"])
    precip_mm = float(current["precipMM"])

    raw_code = current.get("weatherCode")
    weather_code = _wwo_code_to_wmo(int(raw_code)) if raw_code is not None else 2

    # Estimate upcoming rain probability from wttr.in hourly forecast when available
    rain_prob: int | None = None
    weather_days = payload.get("weather") or []
    if weather_days and isinstance(weather_days[0], dict):
        hourly = weather_days[0].get("hourly") or []
        chances: list[int] = []
        for entry in hourly[:4]:
            raw_chance = entry.get("chanceofrain")
            if raw_chance is not None:
                try:
                    chances.append(int(raw_chance))
                except (TypeError, ValueError):
                    pass
        if chances:
            rain_prob = max(chances)

    if rain_prob is None:
        if precip_mm >= 1.0:
            rain_prob = 70
        elif precip_mm > 0.0:
            rain_prob = 35
        else:
            rain_prob = 15

    return temp_c, humidity, wind_kmh, precip_mm, rain_prob, weather_code


@router.get("/weather", response_model=WeatherResponse)
async def get_weather(
    district: str = Query(
        default="গাজীপুর (AEZ-28)",
        description="Bangladeshi district with AEZ tag, e.g. 'গাজীপুর (AEZ-28)'",
    )
) -> WeatherResponse:
    """Fetch hyperlocal weather with 15-min TTL cache, Open-Meteo primary, and wttr.in fallback."""
    meta = _resolve_district(district)

    cached = _get_cached_weather(meta.canonical_name)
    if cached is not None:
        logger.info("Weather for %s served from %s", meta.canonical_name, cached.source)
        return cached

    temp_c = 28.0
    humidity = 78.0
    wind_kmh = 10.5
    precip_mm = 0.0
    rain_prob = 25
    weather_code = 2
    is_live = False
    source = "fallback"

    try:
        temp_c, humidity, wind_kmh, precip_mm, rain_prob, weather_code = await _fetch_open_meteo(meta)
        is_live = True
        source = "open-meteo"
        logger.info("Weather for %s fetched from open-meteo", meta.canonical_name)
    except httpx.HTTPStatusError as exc:
        logger.warning(
            "Open-Meteo returned HTTP %s for %s; falling back to wttr.in",
            exc.response.status_code,
            meta.canonical_name,
        )
    except Exception as exc:
        logger.warning(
            "Open-Meteo request failed for %s: %s; falling back to wttr.in",
            meta.canonical_name,
            exc,
        )

    if not is_live:
        try:
            temp_c, humidity, wind_kmh, precip_mm, rain_prob, weather_code = await _fetch_wttr(meta)
            is_live = True
            source = "wttr.in"
            logger.info("Weather for %s fetched from wttr.in", meta.canonical_name)
        except Exception as exc:
            logger.warning(
                "wttr.in fallback failed for %s: %s; using static seasonal baseline",
                meta.canonical_name,
                exc,
            )
            source = "fallback (seasonal baseline)"

    condition_bn = _wmo_code_to_bangla(weather_code, precip_mm, rain_prob)
    spraying_safe, spraying_advice, irrigation_advice, unified_alert = _build_bangla_advisory(
        district=meta.canonical_name,
        temp_c=temp_c,
        humidity=humidity,
        wind_kmh=wind_kmh,
        rain_prob=rain_prob,
        precip_mm=precip_mm,
    )

    response = WeatherResponse(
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

    if is_live:
        _set_cached_weather(meta.canonical_name, response)

    return response
