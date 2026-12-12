import logging
import os
from secrets import compare_digest
from uuid import UUID

from dotenv import dotenv_values
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from app.services.body_analysis import ANSWER_TYPES, MAX_SCORES, analyze_body_type
from app.services.body_analysis_v2 import MAX_HALF_POINTS, analyze_body_type_v2
from app.services.gemini_body_analysis_explanation import (
    ENV_FILE,
    generate_body_analysis_explanation,
)

router = APIRouter()
logger = logging.getLogger(__name__)
TAG_CODES = {
    "Q1": dict(THIN="THIN_CHEST", MEDIUM="MEDIUM_CHEST", THICK="THICK_CHEST"),
    "Q2": dict(LEVEL="LEVEL_SHOULDERS", SLOPED="SLOPED_SHOULDERS"),
    "Q3": dict(BARELY_VISIBLE="LESS_VISIBLE_KNEECAPS", VISIBLE="VISIBLE_KNEECAPS",
               PROMINENT="PROMINENT_KNEECAPS"),
    "Q4": dict(BARELY_VISIBLE="LESS_VISIBLE_COLLARBONES",
               PARTLY_VISIBLE="PARTLY_VISIBLE_COLLARBONES",
               PROMINENT="PROMINENT_COLLARBONES"),
    "Q5": dict(THIN_FLAT="THIN_FLAT_HANDS", MEDIUM="MEDIUM_HAND_THICKNESS",
               THICK="THICK_HANDS"),
    "Q6": dict(SHORT="SHORT_NECK", MEDIUM="MEDIUM_NECK", LONG="LONG_NECK"),
    "Q7": dict(SHORT="SHORT_WAIST", MEDIUM="MEDIUM_WAIST", LONG="LONG_WAIST"),
}


def error_response(status, code, message, headers=None):
    return JSONResponse(
        {"success": False, "error": {"code": code, "message": message}},
        status_code=status,
        headers=headers,
    )


@router.post("/internal/v1/body-analyses")
async def analyze(request: Request):
    expected = os.getenv("BODY_ANALYSIS_SERVICE_TOKEN") or dotenv_values(ENV_FILE).get(
        "BODY_ANALYSIS_SERVICE_TOKEN"
    )
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if not expected or scheme.lower() != "bearer" or not compare_digest(
        token.encode(), expected.encode()
    ):
        return error_response(
            401, "INVALID_SERVICE_TOKEN", "서비스 인증 정보가 없거나 유효하지 않습니다.",
            {"WWW-Authenticate": 'Bearer realm="thefit-ai"'},
        )

    if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "application/json":
        return error_response(415, "UNSUPPORTED_MEDIA_TYPE", "Content-Type은 application/json이어야 합니다.")

    try:
        payload = await request.json()
        request_id = payload["requestId"]
        UUID(request_id)
        version = payload["surveyVersion"]
        if type(version) is not int:
            raise ValueError("Invalid version type")
        answers = payload["surveyAnswers"]
    except (ValueError, KeyError, TypeError, AttributeError):
        return error_response(400, "INVALID_REQUEST", "요청 형식 또는 필수 입력값이 올바르지 않습니다.")

    if version not in (1, 2):
        return error_response(409, "SURVEY_VERSION_UNSUPPORTED", "지원하지 않는 체형 설문 버전입니다.")

    if not isinstance(answers, dict):
        return error_response(400, "INVALID_SURVEY_ANSWER", "설문 응답이 올바르지 않습니다.")
    try:
        result = analyze_body_type(answers) if version == 1 else analyze_body_type_v2(answers)
    except ValueError:
        return error_response(400, "INVALID_SURVEY_ANSWER", "설문 응답이 올바르지 않습니다.")

    try:
        analysis_text, fallback = await generate_body_analysis_explanation(result)
        determined = result.representative_type is not None
        hold_reason = None if determined else {"TIE": "TIED_SCORE"}.get(result.reason, result.reason)
        maxima = MAX_SCORES
        selection = {}
        tags = [
            choices[answers[question]]
            for question, choices in TAG_CODES.items()
            if answers[question] in choices
        ] if version == 1 else list(result.tags)
        if version == 2:
            maxima = {kind: points // 2 for kind, points in MAX_HALF_POINTS.items()}
            selection = {
                "recommendedBodyType": result.recommended_type,
                "candidateBodyTypes": list(result.candidate_types),
            }
        return {
            "success": True,
            "data": {
                "requestId": request_id,
                "surveyVersion": version,
                "classificationVersion": f"BODY_RULE_V{version}",
                "classificationStatus": "DETERMINED" if determined else "UNDETERMINED",
                "bodyType": result.representative_type,
                **selection,
                "bodyTags": list(dict.fromkeys(tags)),
                "typeScores": {
                    name: {
                        "score": result.scores[name],
                        "maxScore": maximum,
                        "normalizedScore": round(float(result.ratios[name]), 4),
                        "exclusiveEvidenceCount": result.exclusive_counts[name],
                    }
                    for name, maximum in maxima.items()
                },
                "analysisText": analysis_text,
                "holdReason": hold_reason,
                "explanationSource": "TEMPLATE" if fallback else "GEMINI",
                "fallbackReason": fallback,
            },
        }
    except Exception:
        logger.exception("Body analysis response failed for request %s", request_id)
        return error_response(500, "BODY_ANALYSIS_INTERNAL_ERROR", "체형 분석 처리 중 내부 오류가 발생했습니다.")
