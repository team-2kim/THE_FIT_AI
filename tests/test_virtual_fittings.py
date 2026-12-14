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
def gms(monkeypatch):
    monkeypatch.setenv("VIRTUAL_FITTING_SERVICE_TOKEN", "fitting-token")
    monkeypatch.setenv("BODY_ANALYSIS_SERVICE_TOKEN", "body-token")
    monkeypatch.setenv("GMS_API_KEY", "gms-key")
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


@pytest.mark.parametrize("categories", [("DRESS",), ("TOP", "BOTTOM", "SHOES"), ("OUTER", "BOTTOM")])
def test_returns_one_jpeg_from_one_gms_call(gms, categories):
    person = image_bytes("PNG")
    garments = [image_bytes(fmt, "blue") for fmt in ("JPEG", "WEBP", "PNG")[:len(categories)]]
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

    request, = gms["requests"]
    assert request.headers["x-goog-api-key"] == "gms-key"
    assert request.url.path.endswith("/gemini-3.1-flash-image:generateContent")
    parts = json.loads(request.content)["contents"][0]["parts"]
    for index in range(2, len(categories) + 2):
        assert f"Image {index}:" in parts[0]["text"]
    assert [base64.b64decode(part["inlineData"]["data"]) for part in parts[1:]] == [person, *garments]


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
def test_rejects_invalid_requests_before_gms(gms, case, status, code):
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
    assert not gms["requests"]


@pytest.mark.parametrize(("upstream", "status", "code"), [
    (httpx.Response(200, json={}), 500, "VIRTUAL_FITTING_FAILED"),
    (httpx.Response(200, json={"promptFeedback": {"blockReason": "IMAGE_SAFETY"}}), 422, "UNSUITABLE_IMAGE"),
    (httpx.Response(429), 429, "AI_RATE_LIMIT_EXCEEDED"),
    (httpx.Response(503), 503, "VIRTUAL_FITTING_UNAVAILABLE"),
    (httpx.ReadTimeout("timed out"), 504, "VIRTUAL_FITTING_TIMEOUT"),
])
def test_maps_gms_errors_without_retry(gms, upstream, status, code):
    gms["response"] = upstream
    response = TestClient(app).post(
        PATH, headers=AUTH, data=payload("TOP"), files=uploads(image_bytes(), image_bytes()),
    )
    assert response.status_code == status
    assert response.json()["error"]["code"] == code
    assert len(gms["requests"]) == 1
