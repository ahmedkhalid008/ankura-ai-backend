"""Leaf disease vision analysis service using Pillow and NumPy with pluggable ONNX interface."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import Optional

import numpy as np
from PIL import Image, UnidentifiedImageError


@dataclass(frozen=True)
class LeafMetrics:
    """Extracted color and lesion ratios from a resized 224x224 RGB leaf image."""

    leaf_coverage_ratio: float
    green_ratio: float
    yellow_chlorosis_ratio: float
    dark_lesion_ratio: float


@dataclass(frozen=True)
class VisionDiagnosisResult:
    """Structured output returned by any leaf vision backend."""

    crop_key: str
    crop_name_bn: str
    disease_bn: str
    confidence: int
    severity_bn: str
    low_confidence: bool
    organic_advice_bn: str
    chemical_advice: Optional[str]
    safety_warning_bn: Optional[str]
    source: str
    metrics: LeafMetrics


class BaseLeafVisionBackend(ABC):
    """Abstract interface so a trained MobileNetV3 .onnx model can replace heuristic scoring."""

    @abstractmethod
    def analyze(self, image_bytes: bytes, crop_type: str) -> VisionDiagnosisResult:
        """Analyze raw image bytes and return a structured diagnosis result."""


class ONNXMobileNetV3Backend(BaseLeafVisionBackend):
    """Drop-in interface for a trained MobileNetV3 .onnx crop disease classifier."""

    def __init__(self, model_path: str | Path) -> None:
        self.model_path = Path(model_path)
        if not self.model_path.exists():
            raise FileNotFoundError(
                f"MobileNetV3 ONNX model not found at {self.model_path}. "
                "Provide trained weights or use HeuristicLeafVisionBackend."
            )
        # Example plug-in point when onnxruntime is installed:
        # import onnxruntime as ort
        # self.session = ort.InferenceSession(str(self.model_path))

    def analyze(self, image_bytes: bytes, crop_type: str) -> VisionDiagnosisResult:
        raise NotImplementedError(
            "Plug onnxruntime inference & class label mapping here once .onnx weights are provided."
        )


CROP_ALIASES: dict[str, tuple[str, str]] = {
    "rice": ("rice", "ধান (Rice - Oryza sativa)"),
    "paddy": ("rice", "ধান (Rice - Oryza sativa)"),
    "boro": ("rice", "ধান (Rice - Oryza sativa)"),
    "ধান": ("rice", "ধান (Rice - Oryza sativa)"),
    "tomato": ("tomato", "টমেটো (Tomato)"),
    "টমেটো": ("tomato", "টমেটো (Tomato)"),
    "potato": ("potato", "আলু (Potato)"),
    "আলু": ("potato", "আলু (Potato)"),
}


def _normalize_crop(crop_type: str) -> tuple[str, str]:
    cleaned = crop_type.strip().lower()
    for alias, pair in CROP_ALIASES.items():
        if alias in cleaned:
            return pair
    return ("rice", f"{crop_type.strip() or 'ফসল'} (General Crop)")


def extract_leaf_metrics(image_bytes: bytes) -> LeafMetrics:
    """Decode image via Pillow and compute foliage, chlorosis, and dark lesion ratios via NumPy."""
    try:
        with Image.open(BytesIO(image_bytes)) as img:
            rgb = img.convert("RGB").resize((224, 224), Image.Resampling.BILINEAR)
            arr = np.asarray(rgb, dtype=np.float32) / 255.0
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise ValueError("সঠিক ছবি ফাইল (JPG/PNG/WebP) আপলোড করুন।") from exc

    r = arr[:, :, 0]
    g = arr[:, :, 1]
    b = arr[:, :, 2]

    max_c = np.maximum(np.maximum(r, g), b)
    min_c = np.minimum(np.minimum(r, g), b)
    chroma = max_c - min_c
    luminance = 0.299 * r + 0.587 * g + 0.114 * b

    # Foreground plant tissue mask: exclude near-white background and flat neutral gray/black
    is_leaf = (chroma > 0.08) & (luminance > 0.05) & ~((r > 0.88) & (g > 0.88) & (b > 0.88))
    leaf_pixels = int(np.sum(is_leaf))
    total_pixels = arr.shape[0] * arr.shape[1]
    leaf_coverage_ratio = leaf_pixels / float(total_pixels)

    if leaf_pixels == 0:
        return LeafMetrics(
            leaf_coverage_ratio=0.0,
            green_ratio=0.0,
            yellow_chlorosis_ratio=0.0,
            dark_lesion_ratio=0.0,
        )

    # Healthy chlorophyll-rich green pixels inside leaf region
    is_green = is_leaf & (g > r + 0.03) & (g > b + 0.05) & (g >= 0.20)
    # Chlorosis / yellowing pixels (nitrogen deficiency, BLB yellowing, early blight halo)
    is_yellow = (
        is_leaf
        & (r >= 0.35)
        & (g >= 0.32)
        & (b < 0.32)
        & (np.abs(r - g) <= 0.18)
        & (r >= g - 0.06)
    )
    # Dark brown / necrotic lesion spots
    is_dark_lesion = (
        is_leaf
        & (luminance < 0.38)
        & (r >= b + 0.03)
        & ~is_green
    )

    return LeafMetrics(
        leaf_coverage_ratio=round(leaf_coverage_ratio, 4),
        green_ratio=round(float(np.sum(is_green)) / leaf_pixels, 4),
        yellow_chlorosis_ratio=round(float(np.sum(is_yellow)) / leaf_pixels, 4),
        dark_lesion_ratio=round(float(np.sum(is_dark_lesion)) / leaf_pixels, 4),
    )


class HeuristicLeafVisionBackend(BaseLeafVisionBackend):
    """Deterministic Pillow+NumPy agronomic symptom analyzer with strict <70% safety guardrail."""

    SAAO_WARNING_BN = (
        "সতর্কতা: শনাক্তকরণ কনফিডেন্স ৭০%-এর কম হওয়ায় নিরাপত্তার স্বার্থে কোনো রাসায়নিক বালাইনাশক সুপারিশ করা হয়নি। "
        "অনুগ্রহ করে আক্রান্ত পাতা নিয়ে আপনার নিকটস্থ উপ-সহকারী কৃষি কর্মকর্তা (SAAO)-এর সাথে পরামর্শ করুন।"
    )

    def analyze(self, image_bytes: bytes, crop_type: str) -> VisionDiagnosisResult:
        metrics = extract_leaf_metrics(image_bytes)
        crop_key, crop_name_bn = _normalize_crop(crop_type)

        # If leaf coverage is too low or signal is ambiguous, trigger safety guardrail (<70%)
        if metrics.leaf_coverage_ratio < 0.14 or (
            metrics.green_ratio < 0.15
            and metrics.yellow_chlorosis_ratio < 0.12
            and metrics.dark_lesion_ratio < 0.12
        ):
            confidence = max(35, min(64, int(38 + metrics.leaf_coverage_ratio * 120)))
            return VisionDiagnosisResult(
                crop_key=crop_key,
                crop_name_bn=crop_name_bn,
                disease_bn="অনিশ্চিত লক্ষণ / পর্যাপ্ত পাতার বৈশিষ্ট্য পাওয়া যায়নি (Low Visual Confidence)",
                confidence=confidence,
                severity_bn="অনির্ণীত — স্পষ্ট ছবি প্রয়োজন",
                low_confidence=True,
                organic_advice_bn="দিনের পরিষ্কার আলোতে শুধু আক্রান্ত পাতার কাছ থেকে স্পষ্ট ছবি তুলুন এবং নিকটস্থ উপ-সহকারী কৃষি কর্মকর্তা (SAAO)-কে দেখান।",
                chemical_advice=None,
                safety_warning_bn=self.SAAO_WARNING_BN,
                source="Safety Guardrail Triggered (<70% Confidence)",
                metrics=metrics,
            )

        lesion = metrics.dark_lesion_ratio
        yellow = metrics.yellow_chlorosis_ratio
        green = metrics.green_ratio

        # Healthy leaf check
        if green >= 0.68 and lesion < 0.08 and yellow < 0.10:
            confidence = min(96, int(76 + green * 22))
            return VisionDiagnosisResult(
                crop_key=crop_key,
                crop_name_bn=crop_name_bn,
                disease_bn="সুস্থ পাতা (কোনো বড় রোগের লক্ষণ নেই)",
                confidence=confidence,
                severity_bn="স্বাভাবিক (Healthy)",
                low_confidence=False,
                organic_advice_bn="ফসল সুস্থ আছে। নিয়মিত জমির আগাছা পরিষ্কার রাখুন এবং BARC সুষম সার ব্যবস্থাপনা বজায় রাখুন।",
                chemical_advice=None,
                safety_warning_bn=None,
                source="ANKURA Vision Analyzer (Pillow + NumPy)",
                metrics=metrics,
            )

        # Mild/borderline symptoms -> trigger <70% safety guardrail for uncertain mild stress
        symptom_signal = lesion + yellow
        if symptom_signal < 0.20:
            confidence = int(56 + symptom_signal * 60)  # stays < 68
            return VisionDiagnosisResult(
                crop_key=crop_key,
                crop_name_bn=crop_name_bn,
                disease_bn="প্রাথমিক দাগ বা পুষ্টি ঘাটতির সম্ভাব্য লক্ষণ (Differential)",
                confidence=confidence,
                severity_bn=f"প্রাথমিক (Mild — প্রায় {int(symptom_signal * 100)}% পাতায় পরিবর্তন)",
                low_confidence=True,
                organic_advice_bn="জমির আর্দ্রতা ও গোড়ার অবস্থা পরীক্ষা করুন এবং নিশ্চিত রোগ নির্ণয়ের জন্য উপ-সহকারী কৃষি কর্মকর্তা (SAAO)-এর পরামর্শ নিন।",
                chemical_advice=None,
                safety_warning_bn=self.SAAO_WARNING_BN,
                source="Safety Guardrail Triggered (<70% Confidence)",
                metrics=metrics,
            )

        affected_pct = min(85, max(12, int((lesion + yellow * 0.7) * 100)))
        severity_bn = (
            f"উচ্চ (Severe — প্রায় {affected_pct}% পাতা আক্রান্ত)"
            if affected_pct >= 35
            else f"মাঝারি (Moderate — প্রায় {affected_pct}% পাতা আক্রান্ত)"
        )
        confidence = min(95, max(74, int(70 + symptom_signal * 38)))

        if crop_key == "tomato":
            if lesion >= yellow:
                disease_bn = "নাবি ধ্বসা রোগ (Late Blight)"
                organic_bn = "আক্রান্ত গাছের নিচের পাতা ছাঁটাই করে পুড়িয়ে ফেলুন এবং জমিতে পানি জমতে দেবেন না।"
                chemical_bn = "মেটালাক্সিল + ম্যানকোজেব (২ গ্রাম/লিটার পানিতে মিশিয়ে ৭ দিন পরপর ২ বার বিকেলে স্প্রে করুন)।"
                source = "BARI Vegetable Disease Manual"
            else:
                disease_bn = "আগাম ধ্বসা বা পাতা কোঁকড়ানো (Early Blight / Chlorosis)"
                organic_bn = "নিমের তেল (৫ মি.লি./লিটার) স্প্রে করুন এবং সুষম পটাশ ও জৈব সার প্রয়োগ করুন।"
                chemical_bn = "ম্যানকোজেব (২ গ্রাম/লিটার পানিতে) অথবা আজোক্সিস্ট্রবিন অনুমোদিত মাত্রায় স্প্রে করুন।"
                source = "BARI & DAE Horticulture Guide"
        elif crop_key == "potato":
            if lesion >= yellow:
                disease_bn = "আলুর নাবি ধ্বসা রোগ (Potato Late Blight)"
                organic_bn = "আক্রান্ত পাতা ও ডগা অপসারণ করুন এবং কুয়াশাচ্ছন্ন আবহাওয়ায় সেচ সাময়িক বন্ধ রাখুন।"
                chemical_bn = "সাইমোক্সানিল + ম্যানকোজেব (২ গ্রাম/লিটার পানিতে মিশিয়ে পুরো গাছে স্প্রে করুন)।"
                source = "BARI Tuber Crops Research Manual"
            else:
                disease_bn = "আগাম ধ্বসা / পটাশিয়াম ঘাটতি (Early Blight / K-Deficiency)"
                organic_bn = "জমিতে পর্যাপ্ত জৈব সার ও ছাই প্রয়োগ করুন এবং আগাছা পরিষ্কার রাখুন।"
                chemical_bn = "ইপ্রোডিওন বা ম্যানকোজেব (২ গ্রাম/লিটার পানিতে) বিকেলে স্প্রে করুন।"
                source = "BARI Potato Disease Guide"
        else:
            # Rice default
            if yellow > lesion * 1.15:
                disease_bn = "ব্যাকটেরিয়াল লিফ ব্লাইট (BLB) বা নাইট্রোজেন/পটাশ ঘাটতি"
                organic_bn = "আক্রান্ত জমির পানি ৭ দিনের জন্য শুকিয়ে দিন এবং সুষম পটাশ সার প্রয়োগ করুন।"
                chemical_bn = "কপার হাইড্রক্সাইড বা থায়োফেনেট মিথাইল (কৃষি কর্মকর্তার পরামর্শ অনুযায়ী অনুমোদিত মাত্রায়) স্প্রে করুন।"
                source = "BRRI Rice Knowledge Bank & DAE"
            else:
                disease_bn = "ধানের বাদামি দাগ রোগ (Brown Spot)"
                organic_bn = "আক্রান্ত পাতা সংগ্রহ করে নষ্ট করুন, সুষম জৈব ও পটাশ সার প্রয়োগ করুন এবং আইল পরিষ্কার রাখুন।"
                chemical_bn = "ম্যানকোজেব বা প্রোপিকোনাজল গ্রুপের ছত্রাকনাশক (২ গ্রাম/লিটার বা ১ মি.লি./লিটার পানিতে মিশিয়ে বিকেলে স্প্রে করুন)।"
                source = "BRRI & DAE Plant Protection Guide"

        return VisionDiagnosisResult(
            crop_key=crop_key,
            crop_name_bn=crop_name_bn,
            disease_bn=disease_bn,
            confidence=confidence,
            severity_bn=severity_bn,
            low_confidence=False,
            organic_advice_bn=organic_bn,
            chemical_advice=chemical_bn,
            safety_warning_bn=None,
            source=source,
            metrics=metrics,
        )


vision_service: BaseLeafVisionBackend = HeuristicLeafVisionBackend()
