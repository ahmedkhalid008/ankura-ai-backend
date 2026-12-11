"""Krishi Khata router for persisting farm expenses, auto-classifying Bangla categories, and computing ROI."""

import re
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import ExpenseEntry, FarmerProfile
from app.schemas import (
    CategoryBreakdownItem,
    ExpenseCreate,
    ExpenseResponse,
    KhataCreateResponse,
    KhataListResponse,
    KhataROISummary,
)

router = APIRouter(prefix="/api", tags=["Krishi Khata"])

REVENUE_PER_BIGHA_BDT = 34000.0
DEFAULT_BIGHA_COUNT = 2.0

BANGLA_TO_ASCII_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")

CATEGORY_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "সার",
        (
            "সার",
            "ইউরিয়া",
            "ইউরিয়া",
            "টিএসপি",
            "পটাশ",
            "এমওপি",
            "জিপসাম",
            "জিংক",
            "দস্তা",
            "ডিএপি",
            "কম্পোস্ট",
            "জৈব",
            "urea",
            "tsp",
            "mop",
            "fertilizer",
        ),
    ),
    (
        "বীজ",
        ("বীজ", "চারা", "ধানের চারা", "seed", "seedling"),
    ),
    (
        "সেচ",
        ("সেচ", "পানি", "পাম্প", "মোটর", "নলকূপ", "ডিজেল", "বিদ্যুৎ", "irrigation", "water"),
    ),
    (
        "যন্ত্র ও শ্রম",
        (
            "যন্ত্র",
            "শ্রম",
            "শ্রমিক",
            "মজুরি",
            "কামলা",
            "টিলার",
            "পাওয়ার টিলার",
            "ট্রাক্টর",
            "হারভেস্টার",
            "চাষ",
            "নিড়ানি",
            "ধান কাটা",
            "মাড়াই",
            "tractor",
            "labor",
            "labour",
            "tiller",
            "machine",
        ),
    ),
)

VALID_CATEGORIES = {"সার", "বীজ", "সেচ", "যন্ত্র ও শ্রম", "অন্যান্য কৃষি খরচ"}


def classify_bangla_expense(title: str) -> str:
    """Auto-classify a Bangla/English expense description into standard Krishi Khata categories."""
    lowered = title.lower()
    for category, keywords in CATEGORY_KEYWORDS:
        if any(kw in lowered for kw in keywords):
            return category
    return "অন্যান্য কৃষি খরচ"


def extract_amount_from_text(title: str) -> Optional[float]:
    """Extract numeric BDT amount from Bangla or English numerals in text."""
    normalized = title.translate(BANGLA_TO_ASCII_DIGITS)
    match = re.search(r"(\d+(?:\.\d+)?)", normalized)
    if not match:
        return None
    value = float(match.group(1))
    return value if value > 0 else None


def _resolve_bigha_count(db: Session, bigha: Optional[float], farmer_id: Optional[int]) -> float:
    if bigha is not None and bigha > 0:
        return float(bigha)
    if farmer_id is not None:
        farmer = db.query(FarmerProfile).filter(FarmerProfile.id == farmer_id).first()
        if farmer and farmer.bigha_count > 0:
            return float(farmer.bigha_count)
    first_farmer = db.query(FarmerProfile).order_by(FarmerProfile.id.asc()).first()
    if first_farmer and first_farmer.bigha_count > 0:
        return float(first_farmer.bigha_count)
    return DEFAULT_BIGHA_COUNT


def _compute_roi_summary(entries: list[ExpenseEntry], bigha_count: float) -> KhataROISummary:
    total_expense = round(sum(float(e.amount) for e in entries), 2)
    estimated_gross_revenue = round(bigha_count * REVENUE_PER_BIGHA_BDT, 2)
    net_estimated_profit = round(estimated_gross_revenue - total_expense, 2)
    roi_percentage = (
        round((net_estimated_profit / total_expense) * 100.0, 2) if total_expense > 0 else 0.0
    )
    cost_per_bigha = round(total_expense / bigha_count, 2) if bigha_count > 0 else 0.0

    grouped: dict[str, dict[str, float | int]] = {}
    for entry in entries:
        bucket = grouped.setdefault(entry.category, {"total": 0.0, "count": 0})
        bucket["total"] = float(bucket["total"]) + float(entry.amount)
        bucket["count"] = int(bucket["count"]) + 1

    breakdown = [
        CategoryBreakdownItem(
            category=cat,
            total_amount=round(float(vals["total"]), 2),
            count=int(vals["count"]),
            share_percent=(
                round((float(vals["total"]) / total_expense) * 100.0, 1)
                if total_expense > 0
                else 0.0
            ),
        )
        for cat, vals in sorted(
            grouped.items(), key=lambda item: float(item[1]["total"]), reverse=True
        )
    ]

    if net_estimated_profit >= 0:
        profit_status_bn = f"সম্ভাব্য নিট লাভ {net_estimated_profit:,.0f} টাকা (ROI: {roi_percentage:.1f}%)"
    else:
        profit_status_bn = f"সম্ভাব্য ঘাটতি {abs(net_estimated_profit):,.0f} টাকা — খরচ নিয়ন্ত্রণের পরামর্শ"

    return KhataROISummary(
        bigha_count=bigha_count,
        total_expense=total_expense,
        estimated_gross_revenue=estimated_gross_revenue,
        net_estimated_profit=net_estimated_profit,
        roi_percentage=roi_percentage,
        cost_per_bigha=cost_per_bigha,
        revenue_per_bigha=REVENUE_PER_BIGHA_BDT,
        profit_status_bn=profit_status_bn,
        category_breakdown=breakdown,
    )


@router.get("/khata", response_model=KhataListResponse)
def list_khata_expenses(
    bigha: Optional[float] = Query(default=None, gt=0, description="Land size in bigha for ROI calculation"),
    farmer_id: Optional[int] = Query(default=None, description="Optional farmer profile ID filter"),
    db: Session = Depends(get_db),
) -> KhataListResponse:
    """List persisted Krishi Khata expenses and compute ROI summary metrics."""
    query = db.query(ExpenseEntry)
    if farmer_id is not None:
        query = query.filter(ExpenseEntry.farmer_id == farmer_id)

    entries = query.order_by(ExpenseEntry.id.desc()).all()
    bigha_count = _resolve_bigha_count(db, bigha, farmer_id)
    summary = _compute_roi_summary(entries, bigha_count)

    return KhataListResponse(
        entries=[ExpenseResponse.model_validate(e) for e in entries],
        summary=summary,
    )


@router.post("/khata", response_model=KhataCreateResponse, status_code=status.HTTP_201_CREATED)
def create_khata_expense(
    payload: ExpenseCreate,
    bigha: Optional[float] = Query(default=None, gt=0, description="Optional land size in bigha for ROI"),
    db: Session = Depends(get_db),
) -> KhataCreateResponse:
    """Persist a new Krishi Khata expense entry with Bangla auto-classification and updated ROI."""
    title = payload.title.strip()
    if not title:
        raise HTTPException(
            status_code=400,
            detail="খরচের বিবরণ খালি রাখা যাবে না।",
        )

    amount = payload.amount if payload.amount is not None else extract_amount_from_text(title)
    if amount is None or amount <= 0:
        raise HTTPException(
            status_code=400,
            detail="খরচের সঠিক টাকার পরিমাণ (amount) প্রদান করুন অথবা বিবরণে সংখ্যা উল্লেখ করুন।",
        )

    requested_cat = payload.category.strip() if payload.category else None
    if requested_cat and requested_cat in VALID_CATEGORIES:
        category = requested_cat
        auto_classified = False
    else:
        category = classify_bangla_expense(title)
        auto_classified = True

    entry = ExpenseEntry(
        farmer_id=payload.farmer_id,
        title=title,
        category=category,
        amount=round(float(amount), 2),
        date_label=(payload.date_label or "আজ").strip(),
    )
    db.add(entry)
    db.commit()
    db.refresh(entry)

    all_query = db.query(ExpenseEntry)
    if payload.farmer_id is not None:
        all_query = all_query.filter(ExpenseEntry.farmer_id == payload.farmer_id)
    entries = all_query.order_by(ExpenseEntry.id.desc()).all()

    bigha_count = _resolve_bigha_count(db, bigha, payload.farmer_id)
    summary = _compute_roi_summary(entries, bigha_count)

    return KhataCreateResponse(
        entry=ExpenseResponse.model_validate(entry),
        auto_classified=auto_classified,
        summary=summary,
    )
