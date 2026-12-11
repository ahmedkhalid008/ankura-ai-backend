"""AI Crop Doctor router for leaf image disease diagnosis with <70% safety guardrail."""

from typing import Optional

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from pydantic import BaseModel

from app.services.vision_service import vision_service

router = APIRouter(prefix="/api/doctor", tags=["AI Crop Doctor"])

MAX_IMAGE_BYTES = 10 * 1024 * 1024  # 10 MB


class LeafMetricsResponse(BaseModel):
    leaf_coverage_ratio: float
    green_ratio: float
    yellow_chlorosis_ratio: float
    dark_lesion_ratio: float


class CropDiagnosisResponse(BaseModel):
    crop: str
    crop_key: str
    disease: str
    confidence: int
    severity: str
    low_confidence: bool
    organic: str
    chemical_advice: Optional[str] = None
    safety_warning_bn: Optional[str] = None
    source: str
    visual_metrics: LeafMetricsResponse


@router.post("/diagnose", response_model=CropDiagnosisResponse)
async def diagnose_leaf(
    file: UploadFile = File(..., description="Uploaded leaf image (JPG/PNG/WebP)"),
    crop_type: str = Form("rice", description="Crop type: rice, tomato, or potato"),
) -> CropDiagnosisResponse:
    """Analyze an uploaded leaf image for chlorosis/lesions with a strict <70% chemical safety guardrail."""
    image_bytes = await file.read()
    if not image_bytes:
        raise HTTPException(
            status_code=400,
            detail="খালি ফাইল আপলোড করা হয়েছে। অনুগ্রহ করে পাতার একটি স্পষ্ট ছবি আপলোড করুন।",
        )
    if len(image_bytes) > MAX_IMAGE_BYTES:
        raise HTTPException(
            status_code=400,
            detail="ছবির আকার ১০ মেগাবাইটের বেশি হতে পারবে না।",
        )

    try:
        result = vision_service.analyze(image_bytes=image_bytes, crop_type=crop_type)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return CropDiagnosisResponse(
        crop=result.crop_name_bn,
        crop_key=result.crop_key,
        disease=result.disease_bn,
        confidence=result.confidence,
        severity=result.severity_bn,
        low_confidence=result.low_confidence,
        organic=result.organic_advice_bn,
        chemical_advice=result.chemical_advice,
        safety_warning_bn=result.safety_warning_bn,
        source=result.source,
        visual_metrics=LeafMetricsResponse(
            leaf_coverage_ratio=result.metrics.leaf_coverage_ratio,
            green_ratio=result.metrics.green_ratio,
            yellow_chlorosis_ratio=result.metrics.yellow_chlorosis_ratio,
            dark_lesion_ratio=result.metrics.dark_lesion_ratio,
        ),
    )
