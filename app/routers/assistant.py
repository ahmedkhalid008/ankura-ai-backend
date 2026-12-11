"""Bangla Agri-Assistant RAG router."""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.services.rag_service import answer_agri_question

router = APIRouter(prefix="/api/assistant", tags=["Bangla Agri-Assistant"])


class AssistantAskRequest(BaseModel):
    question: str = Field(..., min_length=2, description="Bangla or English farming question")
    district: str = Field(default="গাজীপুর (AEZ-28)", description="Farmer district and AEZ")
    soil_type: str = Field(default="দোআঁশ মাটি (Loam)", description="Farmer soil type")
    land_size: str = Field(default="২ বিঘা (৬৬ শতাংশ)", description="Farmer land size")


class RetrievedSourceChunk(BaseModel):
    id: str
    source: str
    topic: str
    score: float


class AssistantAskResponse(BaseModel):
    question: str
    district: str
    soil_type: str
    land_size: str
    answer_bn: str
    mode: str
    sources: list[str]
    retrieved_chunks: list[RetrievedSourceChunk]


@router.post("/ask", response_model=AssistantAskResponse)
async def ask_agri_assistant(payload: AssistantAskRequest) -> AssistantAskResponse:
    """Answer farmer questions in Bangla using BARC/BRRI/DAE RAG and optional Gemini/Groq synthesis."""
    question = payload.question.strip()
    if not question:
        raise HTTPException(
            status_code=400,
            detail="অনুগ্রহ করে আপনার কৃষি বিষয়ক প্রশ্নটি লিখুন।",
        )

    result = await answer_agri_question(
        question=question,
        district=payload.district.strip() or "গাজীপুর (AEZ-28)",
        soil_type=payload.soil_type.strip() or "দোআঁশ মাটি (Loam)",
        land_size=payload.land_size.strip() or "২ বিঘা (৬৬ শতাংশ)",
    )

    return AssistantAskResponse(
        question=question,
        district=payload.district,
        soil_type=payload.soil_type,
        land_size=payload.land_size,
        answer_bn=result.answer_bn,
        mode=result.mode,
        sources=result.sources,
        retrieved_chunks=[
            RetrievedSourceChunk(id=c.id, source=c.source, topic=c.topic, score=c.score)
            for c in result.retrieved_chunks
        ],
    )
