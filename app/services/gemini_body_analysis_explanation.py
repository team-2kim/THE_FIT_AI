import asyncio
import logging
import os
import re
from pathlib import Path

import httpx
from dotenv import dotenv_values

from app.services.body_analysis import BodyAnalysisResult
from app.services.body_analysis_explanation import (
    EVIDENCE_LABELS,
    TYPE_LABELS,
    explain_body_analysis,
)

logger = logging.getLogger(__name__)
ENV_FILE = Path(__file__).resolve().parents[2] / ".env"
MODEL = "gemini-3.1-flash-lite"
URL = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent"


async def generate_body_analysis_explanation(result: BodyAnalysisResult) -> tuple[str, str | None]:
    fallback = explain_body_analysis(result)
    body_type = result.representative_type
    if body_type is None:
        return fallback, "ANALYSIS_UNDETERMINED"

    api_key = os.getenv("GEMINI_API_KEY") or dotenv_values(ENV_FILE).get("GEMINI_API_KEY")
    if not api_key:
        return fallback, "GENERATION_FAILED"

    evidence = [
        item.label or EVIDENCE_LABELS[item.question, item.answer]
        for item in result.evidence
        if body_type in item.supported_types
    ]
    prompt = (
        "아래 설문 응답이 대표 유형 판정에 어떻게 반영됐는지 한국어 존댓말 한 문장으로 설명하세요. "
        "대표 유형은 확정된 값입니다. 설문에서 선택한 응답임을 명시하고, "
        "제공된 근거를 빠짐없이 사용하세요. 개별 응답을 전체 체형, 키, 체중으로 일반화하지 마세요. "
        "새로운 신체 특징, 스타일 추천, "
        "성별에 관한 표현을 추가하지 마세요. 유형과 각 근거의 표현을 입력 그대로 포함하고 설명 문장만 출력하세요.\n"
        f"대표 유형: {TYPE_LABELS[body_type]}\n"
        f"설문 근거: {', '.join(evidence)}"
    )
    try:
        async with asyncio.timeout(5), httpx.AsyncClient(timeout=5) as client:
            response = await client.post(
                URL,
                headers={"x-goog-api-key": api_key},
                json={
                    "contents": [{"parts": [{"text": prompt}]}],
                    "generationConfig": {"maxOutputTokens": 256},
                },
            )
        response.raise_for_status()
        candidates = response.json().get("candidates", [])
        if not candidates or candidates[0].get("finishReason") != "STOP":
            return fallback, "GENERATION_FAILED"
        parts = candidates[0].get("content", {}).get("parts", [])
        explanation = "".join(
            part.get("text", "") for part in parts if not part.get("thought")
        ).strip()
    except (TimeoutError, httpx.TimeoutException):
        return fallback, "GENERATION_TIMEOUT"
    except (httpx.HTTPError, ValueError, AttributeError, TypeError) as error:
        logger.warning("Gemini explanation unavailable (%s)", type(error).__name__)
        return fallback, "GENERATION_FAILED"

    if not explanation:
        return fallback, "GENERATION_FAILED"

    mentioned_types = {label for label in TYPE_LABELS.values() if label in explanation}
    if (
        mentioned_types != {TYPE_LABELS[body_type]}
        or any(label not in explanation for label in evidence)
        or not re.fullmatch(r"[^.!?。！？\r\n]+[.。]?", explanation)
    ):
        return fallback, "INVALID_GENERATED_TEXT"
    return explanation, None


def explain_body_analysis_with_gemini(result: BodyAnalysisResult) -> str:
    explanation, _ = asyncio.run(generate_body_analysis_explanation(result))
    return explanation
