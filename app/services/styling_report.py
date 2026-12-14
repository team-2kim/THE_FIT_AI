import asyncio
import base64
import json
from dataclasses import dataclass
from typing import Any, NotRequired, TypedDict

import httpx

from app.schemas.styling_report import AnalysisType, StylingBodyProfile, StylingReportErrorCode, StylingReportMetadata
from app.services.body_analysis import TAG_CODES
from app.services.body_analysis_explanation import EVIDENCE_LABELS
from app.services.body_analysis_v2 import RULES as BODY_RULES_V2
from app.services.gemini_body_analysis_explanation import URL as GEMINI_URL
from app.services.styling_report_prompt import STYLING_REPORT_PROMPT, STYLING_REPORT_SCHEMA

REPORT_TIMEOUT_SECONDS = 40

V1_EVIDENCE = {
    tag: (question, EVIDENCE_LABELS[question, answer])
    for question, choices in TAG_CODES.items()
    for answer, tag in choices.items()
    if (question, answer) in EVIDENCE_LABELS
}
V1_EVIDENCE.update(
    THIN_CHEST=("Q1", "몸통 두께가 얇은 편"),
    THICK_CHEST=("Q1", "몸통 두께가 두꺼운 편"),
)

V2_EVIDENCE = {
    choice.tag: (question, choice.label)
    for question, choices in BODY_RULES_V2.items()
    for choice in choices.values()
}
# Both v2 shoulder slope choices share a tag, so the degree is unavailable here.
V2_EVIDENCE["SLOPED_SHOULDERS"] = ("Q2", "바깥쪽으로 내려가는 어깨선")
EVIDENCE_BY_VERSION = {"BODY_RULE_V1": V1_EVIDENCE, "BODY_RULE_V2": V2_EVIDENCE}


class SurveyEvidence(TypedDict):
    questionId: str
    answerText: str


class ReportModelInput(TypedDict):
    analysisType: AnalysisType
    products: list[dict[str, Any]]
    surveyEvidence: list[SurveyEvidence]
    bodyProfile: NotRequired[dict[str, Any]]


@dataclass(frozen=True)
class GeneratedStylingReport:
    analysis_type: AnalysisType
    report: dict[str, Any]
    survey_evidence: list[SurveyEvidence]


class StylingReportGenerationError(Exception):
    def __init__(self, code: StylingReportErrorCode) -> None:
        super().__init__(code)
        self.code = code


def survey_evidence_for(profile: StylingBodyProfile) -> list[SurveyEvidence]:
    choices = EVIDENCE_BY_VERSION.get(profile.classificationVersion, {})
    return [
        {"questionId": question, "answerText": label}
        for question, label in (choices[tag] for tag in dict.fromkeys(profile.bodyTags) if tag in choices)
    ]


def model_inputs_for(metadata: StylingReportMetadata) -> ReportModelInput:
    profile = metadata.bodyProfile
    inputs: ReportModelInput = {
        "analysisType": "GENERAL",
        "products": [product.model_dump(exclude_none=True) for product in metadata.products],
        "surveyEvidence": [],
    }
    if profile.classificationStatus == "DETERMINED":
        inputs["analysisType"] = "PERSONALIZED"
        inputs["bodyProfile"] = profile.model_dump()
        inputs["surveyEvidence"] = survey_evidence_for(profile)
    return inputs


async def generate_styling_report(
    api_key: str, metadata: StylingReportMetadata, fitting_image: bytes
) -> GeneratedStylingReport:
    if not api_key.strip():
        raise StylingReportGenerationError("STYLING_REPORT_UNAVAILABLE")

    inputs = model_inputs_for(metadata)
    image = {
        "inlineData": {"mimeType": "image/jpeg", "data": base64.b64encode(fitting_image).decode("ascii")}
    }
    try:
        async with asyncio.timeout(REPORT_TIMEOUT_SECONDS), httpx.AsyncClient(
            timeout=httpx.Timeout(REPORT_TIMEOUT_SECONDS, connect=10)
        ) as client:
            response = await client.post(
                GEMINI_URL,
                headers={"x-goog-api-key": api_key},
                json={
                    "systemInstruction": {"parts": [{"text": STYLING_REPORT_PROMPT}]},
                    "contents": [{"parts": [image, {"text": json.dumps(inputs, ensure_ascii=False)}]}],
                    "generationConfig": {
                        "responseMimeType": "application/json",
                        "responseJsonSchema": STYLING_REPORT_SCHEMA,
                        "thinkingConfig": {"thinkingLevel": "MINIMAL"},
                        "maxOutputTokens": 1800,
                    },
                },
            )
    except (TimeoutError, httpx.TimeoutException):
        raise StylingReportGenerationError("STYLING_REPORT_TIMEOUT") from None
    except httpx.RequestError:
        raise StylingReportGenerationError("STYLING_REPORT_UNAVAILABLE") from None

    if response.status_code == 429:
        raise StylingReportGenerationError("AI_RATE_LIMIT_EXCEEDED")
    if response.status_code == 504:
        raise StylingReportGenerationError("STYLING_REPORT_TIMEOUT")
    if response.status_code in (401, 403) or response.is_server_error:
        raise StylingReportGenerationError("STYLING_REPORT_UNAVAILABLE")
    if not response.is_success:
        raise StylingReportGenerationError("STYLING_REPORT_FAILED")

    return GeneratedStylingReport(
        analysis_type=inputs["analysisType"],
        report=parse_generated_report(response),
        survey_evidence=inputs["surveyEvidence"],
    )


def parse_generated_report(response: httpx.Response) -> dict[str, Any]:
    try:
        candidates = response.json().get("candidates", [])
        if not candidates or candidates[0].get("finishReason") != "STOP":
            raise StylingReportGenerationError("STYLING_REPORT_FAILED")
        parts = candidates[0]["content"]["parts"]
        report = json.loads("".join(part.get("text", "") for part in parts if not part.get("thought")))
    except (AttributeError, KeyError, TypeError, ValueError):
        raise StylingReportGenerationError("INVALID_GENERATED_REPORT") from None

    if not isinstance(report, dict):
        raise StylingReportGenerationError("INVALID_GENERATED_REPORT")
    return report
