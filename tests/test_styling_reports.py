import json
from io import BytesIO

import httpx
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.api import styling_reports
from app.main import app

PATH = "/internal/v1/styling-reports"
REQUEST_ID = "b2c3d4e5-2222-4222-8222-23456789abcd"
AUTH = {"Authorization": "Bearer report-token"}


@pytest.fixture
def metadata():
    return {
        "requestId": REQUEST_ID,
        "fittingId": 1001,
        "bodyProfile": {
            "classificationVersion": "BODY_RULE_V1",
            "classificationStatus": "DETERMINED",
            "bodyType": "STRAIGHT",
            "bodyTags": ["THICK_CHEST"],
            "analysisText": "설문에서 몸통 두께가 두꺼운 편이라고 응답했습니다.",
        },
        "products": [
            {"productId": 101, "productName": "회색 블라우스", "categoryCode": "SHIRT_BLOUSE",
             "styleCode": "BASIC_MINIMAL", "neckline": "COLLAR"},
        ],
    }


@pytest.fixture
def jpeg():
    with BytesIO() as stream:
        Image.new("RGB", (8, 8), "black").save(stream, format="JPEG")
        return stream.getvalue()


@pytest.fixture
def gemini(monkeypatch):
    monkeypatch.setenv("STYLING_REPORT_SERVICE_TOKEN", "report-token")
    monkeypatch.setenv("BODY_ANALYSIS_SERVICE_TOKEN", "body-token")
    monkeypatch.setenv("GEMINI_API_KEY", "gemini-key")
    report = {
        "summary": "차분한 코디입니다.",
        "productAnalyses": [{
            "productId": 101,
            "suitabilityReason": "단정한 스타일을 연출합니다.",
            "imageObservations": ["회색 블라우스가 보입니다."],
            "surveyEvidenceIds": [],
            "considerations": [],
        }],
        "stylingTips": [],
        "alternativeSuggestions": [],
    }
    upstream = {"requests": [], "response": None, "report": report}

    def send(request):
        upstream["requests"].append(request)
        if isinstance(upstream["response"], Exception):
            raise upstream["response"]
        if upstream["response"] is not None:
            return upstream["response"]
        return httpx.Response(200, json={"candidates": [{
            "finishReason": "STOP",
            "content": {"parts": [{"text": json.dumps(report, ensure_ascii=False)}]},
        }]})

    async_client = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: async_client(transport=httpx.MockTransport(send), **kwargs))
    return upstream


def upload_parts(metadata, image):
    return [
        ("metadata", (None, json.dumps(metadata, ensure_ascii=False), "application/json")),
        ("fittingImage", ("fitting.jpg", image, "image/jpeg")),
    ]


@pytest.mark.parametrize("analysis_type", ["PERSONALIZED", "GENERAL"])
def test_returns_styling_report_from_multipart(gemini, metadata, jpeg, analysis_type):
    if analysis_type == "GENERAL":
        metadata["bodyProfile"].update(classificationStatus="UNDETERMINED", bodyType=None, bodyTags=[])
        response = TestClient(app).post(
            PATH, headers=AUTH, data={"metadata": json.dumps(metadata)}, files=[upload_parts(metadata, jpeg)[1]]
        )
    else:
        response = TestClient(app).post(PATH, headers=AUTH, files=upload_parts(metadata, jpeg))

    assert response.status_code == 200
    assert response.json() == {"success": True, "data": {
        "requestId": REQUEST_ID,
        "fittingId": 1001,
        "reportVersion": "STYLING_REPORT_V1",
        "analysisType": analysis_type,
        "summary": "차분한 코디입니다.",
        "productAnalyses": [{
            "productId": 101, "suitabilityReason": "단정한 스타일을 연출합니다.",
            "designElements": ["넥라인: COLLAR"], "considerations": [],
        }],
        "stylingTips": [],
        "alternativeSuggestions": [],
        "modelVersion": "GEMINI_V1",
    }}
    request, = gemini["requests"]
    payload = json.loads(request.content)
    prompt = payload["systemInstruction"]["parts"][0]["text"]
    assert "LANGUAGE REQUIREMENT (mandatory for both PERSONALIZED and GENERAL)" in prompt
    assert "every user-facing natural-language value in Korean (ko-KR)" in prompt
    assert "summary, suitabilityReason, imageObservations, considerations, stylingTips, and alternativeSuggestions" in prompt
    assert "Keep the JSON keys, productId, and surveyEvidenceIds unchanged" in prompt
    inputs = json.loads(payload["contents"][0]["parts"][1]["text"])
    assert ("bodyProfile" in inputs) == (analysis_type == "PERSONALIZED")


@pytest.mark.parametrize(("case", "status", "code"), [
    ("no_token", 401, "INVALID_SERVICE_TOKEN"),
    ("other_token", 403, "STYLING_REPORT_FORBIDDEN"),
    ("missing_image", 400, "INVALID_REQUEST"),
    ("invalid_profile", 422, "INVALID_BODY_PROFILE"),
    ("duplicate_product", 422, "INVALID_PRODUCT_DATA"),
    ("invalid_image", 400, "INVALID_IMAGE"),
    ("wrong_image_type", 415, "UNSUPPORTED_MEDIA_TYPE"),
    ("large_image", 413, "IMAGE_TOO_LARGE"),
])
def test_rejects_invalid_input_before_generation(gemini, metadata, jpeg, monkeypatch, case, status, code):
    headers = AUTH.copy()
    if case == "no_token":
        headers.clear()
    elif case == "other_token":
        headers["Authorization"] = "Bearer body-token"
    elif case == "invalid_profile":
        metadata["bodyProfile"].update(classificationStatus="UNDETERMINED")
    elif case == "duplicate_product":
        metadata["products"] *= 2
    elif case == "invalid_image":
        jpeg = b"not a JPEG"
    elif case == "large_image":
        monkeypatch.setattr(styling_reports, "MAX_IMAGE_BYTES", len(jpeg) - 1)
    parts = upload_parts(metadata, jpeg)
    if case == "missing_image":
        parts.pop()
    elif case == "wrong_image_type":
        parts[-1] = ("fittingImage", ("not-jpeg.png", jpeg, "image/png"))

    response = TestClient(app).post(PATH, headers=headers, files=parts)

    assert response.status_code == status
    assert response.json()["success"] is False
    assert response.json()["error"]["code"] == code
    assert not gemini["requests"]


@pytest.mark.parametrize(("upstream", "status", "code"), [
    (httpx.Response(429), 429, "AI_RATE_LIMIT_EXCEEDED"),
    (httpx.ReadTimeout("timed out"), 504, "STYLING_REPORT_TIMEOUT"),
    (None, 500, "INVALID_GENERATED_REPORT"),
])
def test_returns_generation_errors_without_retry(gemini, metadata, jpeg, upstream, status, code):
    gemini["response"] = upstream
    if upstream is None:
        gemini["report"]["productAnalyses"][0]["productId"] = 999
    response = TestClient(app).post(PATH, headers=AUTH, files=upload_parts(metadata, jpeg))

    assert response.status_code == status
    assert response.json()["error"]["code"] == code
    assert len(gemini["requests"]) == 1
