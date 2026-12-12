"""BARC/BRRI/DAE retrieval-augmented generation (RAG) service for Bangla Agri-Assistant."""

from dataclasses import dataclass
import json
import logging
import os
from pathlib import Path
import re
from typing import Optional

import httpx

logger = logging.getLogger(__name__)

KNOWLEDGE_FILE = Path(__file__).resolve().parents[2] / "data" / "barc_dae_knowledge.json"


@dataclass(frozen=True)
class RetrievedChunk:
    id: str
    source: str
    topic: str
    content_bn: str
    content_en: str
    score: float


@dataclass(frozen=True)
class RagAnswerResult:
    answer_bn: str
    mode: str
    sources: list[str]
    retrieved_chunks: list[RetrievedChunk]


def _load_knowledge_base() -> list[dict]:
    with KNOWLEDGE_FILE.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def _tokenize(text: str) -> list[str]:
    return [t for t in re.split(r"[\s,।?!;:\"'()\[\]/\-]+", text.lower()) if len(t) >= 2]


def retrieve_top_chunks(
    question: str,
    district: str = "",
    soil_type: str = "",
    land_size: str = "",
    top_k: int = 3,
) -> list[RetrievedChunk]:
    """Score and retrieve top matching BARC/BRRI/DAE agronomic chunks."""
    chunks = _load_knowledge_base()
    combined_query = f"{question} {district} {soil_type} {land_size}".lower()
    query_tokens = set(_tokenize(combined_query))
    question_lower = question.lower()

    scored: list[RetrievedChunk] = []
    for item in chunks:
        score = 0.0
        keywords = [str(k).lower() for k in item.get("keywords", [])]
        crops = [str(c).lower() for c in item.get("crops", [])]
        topic = str(item.get("topic", "")).lower()
        content_bn = str(item.get("content_bn", ""))
        content_en = str(item.get("content_en", ""))

        for kw in keywords:
            if kw in question_lower:
                score += 4.0
            elif kw in combined_query:
                score += 1.5

        for crop in crops:
            if crop in question_lower:
                score += 3.0

        doc_tokens = set(_tokenize(f"{topic} {content_bn} {content_en}"))
        overlap = len(query_tokens & doc_tokens)
        score += overlap * 0.8

        scored.append(
            RetrievedChunk(
                id=str(item["id"]),
                source=str(item["source"]),
                topic=str(item["topic"]),
                content_bn=content_bn,
                content_en=content_en,
                score=round(score, 2),
            )
        )

    scored.sort(key=lambda c: c.score, reverse=True)
    top = [c for c in scored if c.score > 0][:top_k]
    if not top:
        top = scored[:top_k]
    return top


async def _synthesize_with_gemini(
    api_key: str,
    question: str,
    district: str,
    soil_type: str,
    land_size: str,
    chunks: list[RetrievedChunk],
) -> Optional[str]:
    context_block = "\n".join(
        f"- [{c.source}] {c.topic}: {c.content_bn}" for c in chunks
    )
    prompt = (
        "তুমি ANKURA AI-এর অভিজ্ঞ বাংলাদেশি কৃষি পরামর্শদাতা। নিচের BARC/BRRI/DAE রেফারেন্স তথ্য "
        "এবং বাংলাদেশের প্রমিত কৃষি জ্ঞান ব্যবহার করে কৃষকের সুনির্দিষ্ট প্রশ্নের সরাসরি, বাস্তবসম্মত ও "
        "সহজ বাংলায় উত্তর দাও। প্রতিটি প্রশ্নের জন্য আলাদা ও প্রাসঙ্গিক পরামর্শ দাও—একই সাধারণ উত্তর "
        "পুনরাবৃত্তি করবে না। বালাইনাশক ব্যবহারের ক্ষেত্রে স্থানীয় উপ-সহকারী কৃষি কর্মকর্তার (SAAO) পরামর্শ "
        "নেওয়ার কথা সংক্ষেপে উল্লেখ করো।\n\n"
        f"কৃষকের প্রোফাইল: জেলা={district}, মাটির ধরন={soil_type}, জমির পরিমাণ={land_size}\n"
        f"কৃষকের প্রশ্ন: {question}\n\n"
        f"BARC/BRRI/DAE রেফারেন্স তথ্য:\n{context_block}"
    )
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.4, "maxOutputTokens": 1200},
    }
    models_to_try = ("gemini-flash-latest", "gemini-2.5-flash")
    async with httpx.AsyncClient(timeout=20.0) as client:
        for model in models_to_try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
            try:
                resp = await client.post(url, json=payload)
                if resp.status_code != 200:
                    print(f"[GEMINI ERROR] model={model} status={resp.status_code} body={resp.text[:300]}", flush=True)
                    continue
                data = resp.json()
                parts = (
                    data.get("candidates", [{}])[0]
                    .get("content", {})
                    .get("parts", [])
                )
                text = "".join(p.get("text", "") for p in parts if "text" in p).strip()
                if text:
                    print(f"[GEMINI OK] model={model} chars={len(text)}", flush=True)
                    return text
            except Exception as exc:
                print(f"[GEMINI EXCEPTION] model={model} err={exc}", flush=True)
    return None


async def answer_agri_question(
    question: str,
    district: str,
    soil_type: str,
    land_size: str,
) -> RagAnswerResult:
    """Retrieve matching BARC/DAE chunks and generate grounded Bangla guidance."""
    chunks = retrieve_top_chunks(
        question=question,
        district=district,
        soil_type=soil_type,
        land_size=land_size,
        top_k=3,
    )
    sources = list(dict.fromkeys(c.source for c in chunks))

    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not gemini_key:
        print("[GEMINI WARN] GEMINI_API_KEY is empty in environment!", flush=True)

    if gemini_key:
        synthesized = await _synthesize_with_gemini(
            gemini_key, question, district, soil_type, land_size, chunks
        )
        if synthesized:
            return RagAnswerResult(
                answer_bn=synthesized,
                mode="Gemini LLM + BARC/DAE RAG",
                sources=sources,
                retrieved_chunks=chunks,
            )

    primary = chunks[0]
    secondary_note = (
        f" এছাড়া {chunks[1].topic}: {chunks[1].content_bn}"
        if len(chunks) > 1 and chunks[1].score >= 2.0
        else ""
    )
    soil_tip = ""
    if "বেলে" in soil_type or "sandy" in soil_type.lower():
        soil_tip = " আপনার বেলে দোআঁশ মাটিতে সার ও পানি দ্রুত চুইয়ে যায় বলে কিস্তিতে সার ও নিয়মিত হালকা সেচ দিন।"
    elif "এঁটেল" in soil_type or "clay" in soil_type.lower():
        soil_tip = " আপনার এঁটেল মাটিতে পানি জমে থাকার ঝুঁকি থাকায় অতিরিক্ত পানি নিষ্কাশনের নালা পরিষ্কার রাখুন।"

    answer_bn = (
        f"আপনার {district} অঞ্চলের {soil_type} ও {land_size} জমির প্রেক্ষিতে ({primary.topic}): "
        f"{primary.content_bn}{secondary_note}{soil_tip} "
        f"[সূত্র: {', '.join(sources)}]"
    )

    return RagAnswerResult(
        answer_bn=answer_bn,
        mode="Deterministic BARC/BRRI/DAE RAG",
        sources=sources,
        retrieved_chunks=chunks,
    )