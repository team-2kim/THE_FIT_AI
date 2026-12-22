import base64
import json
from io import BytesIO

import httpx
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.main import app

PATH = "/internal/v1/virtual-fittings"
REQUEST_ID = "a1b2c3d4-1111-4111-8111-123456789abc"
AUTH = {"Authorization": "Bearer fitting-token"}


def image_bytes(format="PNG", color="red"):
    out = BytesIO()
    Image.new("RGB", (8, 8), color).save(out, format=format)
    return out.getvalue()


def payload(*categories):
    return {
        "requestId": REQUEST_ID,
        "garments": json.dumps([
            {"productId": index, "garmentCategory": category}
            for index, category in enumerate(categories, start=101)
        ]),
    }


def uploads(person, *garments):
    return [
        ("personImage", ("person.png", person)),
        *(("garmentImage", (f"garment-{index}", data)) for index, data in enumerate(garments)),
    ]


@pytest.fixture
def gemini(monkeypatch):
    monkeypatch.setenv("VIRTUAL_FITTING_SERVICE_TOKEN", "fitting-token")
    monkeypatch.setenv("BODY_ANALYSIS_SERVICE_TOKEN", "body-token")
    monkeypatch.setenv("GEMINI_API_KEY", "gemini-key")
    response = httpx.Response(200, json={
        "candidates": [{"content": {"parts": [{
            "inlineData": {"mimeType": "image/png", "data": base64.b64encode(image_bytes()).decode()},
        }]}}],
    })
    upstream = {"requests": [], "response": response}

    def send(request):
        upstream["requests"].append(request)
        if isinstance(upstream["response"], Exception):
            raise upstream["response"]
        return upstream["response"]

    original_client = httpx.AsyncClient
    monkeypatch.setattr(
        httpx, "AsyncClient",
        lambda **kwargs: original_client(transport=httpx.MockTransport(send), **kwargs),
    )
    return upstream


@pytest.mark.parametrize("categories", [
    ("DRESS",),
    ("TOP", "BOTTOM", "SHOES"),
    ("BOTTOM", "TOP", "SHOES"),
    ("SHOES", "BOTTOM", "TOP"),
    ("OUTER", "BOTTOM"),
    ("SHOES", "OUTER", "BOTTOM", "TOP"),
    ("DRESS", "OUTER", "SHOES"),
])
def test_returns_one_jpeg_from_one_gemini_call(gemini, categories):
    person = image_bytes("PNG")
    garments = [
        image_bytes(fmt, color)
        for fmt, color in zip(("JPEG", "WEBP", "PNG", "PNG"), ("blue", "green", "yellow", "purple"))
    ][:len(categories)]
    response = TestClient(app).post(
        PATH, headers=AUTH, data=payload(*categories), files=uploads(person, *garments),
    )

    assert response.status_code == 200
    assert response.headers["Content-Type"] == "image/jpeg"
    assert response.headers["X-Request-Id"] == REQUEST_ID
    assert response.headers["X-Model-Version"] == "VTO_V1"
    with Image.open(BytesIO(response.content)) as result:
        assert result.format == "JPEG"
        result.load()

    request, = gemini["requests"]
    assert request.headers["x-goog-api-key"] == "gemini-key"
    assert str(request.url) == (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        "gemini-3.1-flash-image:generateContent"
    )
    body = json.loads(request.content)
    content, = body["contents"]
    parts = content["parts"]
    assert body["generationConfig"] == {
        "responseModalities": ["IMAGE"],
        "imageConfig": {"aspectRatio": "1:1"},
    }
    assert len(parts) == 4 + 2 * len(categories)
    assert "role labels are authoritative" in parts[0]["text"]
    assert "localized clothing edit" in parts[0]["text"]
    assert "never reshape the body" in parts[0]["text"]
    assert "Image 1 [TARGET PERSON]" in parts[1]["text"]
    assert "shoulder width" in parts[1]["text"]
    assert "distance between the feet" in parts[1]["text"]
    assert "aspect ratio, subject scale and placement" in parts[1]["text"]
    assert "changes to the underlying body geometry are not" in parts[1]["text"]
    assert base64.b64decode(parts[2]["inlineData"]["data"]) == person

    roles = {"TOP": "TOP", "BOTTOM": "BOTTOM", "OUTER": "OUTERWEAR",
             "DRESS": "DRESS", "SHOES": "SHOES"}
    for index, (category, garment) in enumerate(zip(categories, garments, strict=True)):
        label = f"Image {index + 2} [{roles[category]}]"
        instruction, image = parts[3 + index * 2:5 + index * 2]
        assert label in instruction["text"]
        assert "Ignore all other garments" in instruction["text"]
        assert "Do not copy the reference model's body shape" in instruction["text"]
        assert base64.b64decode(image["inlineData"]["data"]) == garment
        assert f"{roles[category]} from Image {index + 2}" in parts[-1]["text"]
    assert f"Required items ({len(categories)})" in parts[-1]["text"]
    assert "Do not omit, substitute" in parts[-1]["text"]
    assert "preserve the same body geometry, joint positions, pose" in parts[-1]["text"]
    assert "Return exactly one edited image" in parts[-1]["text"]


@pytest.mark.parametrize(("case", "status", "code"), [
    ("no_token", 401, "INVALID_SERVICE_TOKEN"),
    ("body_token", 403, "VIRTUAL_FITTING_FORBIDDEN"),
    ("json_body", 415, "UNSUPPORTED_MEDIA_TYPE"),
    ("bad_uuid", 400, "INVALID_REQUEST"),
    ("missing_image", 400, "INVALID_REQUEST"),
    ("bad_product_id", 400, "INVALID_REQUEST"),
    ("unknown_category", 422, "UNSUPPORTED_GARMENT_CATEGORY"),
    ("corrupt_image", 400, "INVALID_IMAGE"),
    ("oversize_image", 413, "IMAGE_TOO_LARGE"),
    ("gif", 415, "UNSUPPORTED_MEDIA_TYPE"),
])
def test_rejects_invalid_requests_before_gemini(gemini, case, status, code):
    headers = AUTH.copy()
    data = payload("TOP")
    person = image_bytes()
    garments = [image_bytes()]
    if case == "no_token":
        headers = {}
    elif case == "body_token":
        headers["Authorization"] = "Bearer body-token"
    elif case == "bad_uuid":
        data["requestId"] = "invalid"
    elif case == "missing_image":
        garments = []
    elif case == "bad_product_id":
        data["garments"] = '[{"productId":true,"garmentCategory":"TOP"}]'
    elif case == "unknown_category":
        data = payload("HAT")
    elif case == "corrupt_image":
        person = b"invalid image"
    elif case == "oversize_image":
        person = b"x" * (10 * 1024 * 1024 + 1)
    elif case == "gif":
        person = image_bytes("GIF")

    client = TestClient(app)
    if case == "json_body":
        response = client.post(PATH, headers=headers, json=data)
    else:
        response = client.post(PATH, headers=headers, data=data, files=uploads(person, *garments))

    assert response.status_code == status
    assert response.json()["success"] is False
    assert response.json()["error"]["code"] == code
    assert not gemini["requests"]


@pytest.mark.parametrize(("upstream", "status", "code"), [
    (httpx.Response(200, json={}), 500, "VIRTUAL_FITTING_FAILED"),
    (httpx.Response(200, json={"promptFeedback": {"blockReason": "IMAGE_SAFETY"}}), 422, "UNSUITABLE_IMAGE"),
    (httpx.Response(429), 429, "AI_RATE_LIMIT_EXCEEDED"),
    (httpx.Response(503), 503, "VIRTUAL_FITTING_UNAVAILABLE"),
    (httpx.ReadTimeout("timed out"), 504, "VIRTUAL_FITTING_TIMEOUT"),
])
def test_maps_gemini_errors_without_retry(gemini, upstream, status, code):
    gemini["response"] = upstream
    response = TestClient(app).post(
        PATH, headers=AUTH, data=payload("TOP"), files=uploads(image_bytes(), image_bytes()),
    )
    assert response.status_code == status
    assert response.json()["error"]["code"] == code
    assert len(gemini["requests"]) == 1


def test_missing_gemini_key_does_not_fall_back_to_gms(gemini, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("GMS_API_KEY", "unused-gms-key")
    monkeypatch.setattr("app.api.virtual_fittings.dotenv_values", lambda _: {})
    response = TestClient(app).post(
        PATH, headers=AUTH, data=payload("TOP"), files=uploads(image_bytes(), image_bytes()),
    )
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "VIRTUAL_FITTING_UNAVAILABLE"
    assert not gemini["requests"]


@pytest.mark.parametrize(("size", "aspect_ratio"), [
    ((8, 12), "2:3"),
    ((9, 16), "9:16"),
    ((16, 9), "16:9"),
])
def test_gemini_request_preserves_source_aspect_ratio(gemini, size, aspect_ratio):
    person = BytesIO()
    Image.new("RGB", size).save(person, format="PNG")
    response = TestClient(app).post(
        PATH, headers=AUTH, data=payload("TOP"),
        files=uploads(person.getvalue(), image_bytes()),
    )
    assert response.status_code == 200
    request, = gemini["requests"]
    assert json.loads(request.content)["generationConfig"]["imageConfig"] == {
        "aspectRatio": aspect_ratio,
    }
