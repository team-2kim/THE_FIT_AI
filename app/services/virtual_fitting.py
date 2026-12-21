
import asyncio
import base64
from io import BytesIO

import httpx
from PIL import Image, ImageOps

from app.services.virtual_fitting_prompt import build_outfit_parts

GMS_MODEL_URL = (
    "https://gms.ssafy.io/gmsapi/generativelanguage.googleapis.com"
    "/v1beta/models/gemini-3.1-flash-image:generateContent"
)
GMS_TIMEOUT_SECONDS = 90

MIME_BY_FORMAT = {
    "JPEG": "image/jpeg",
    "PNG": "image/png",
    "WEBP": "image/webp",
}

GARMENT_ROLES = {
    "TOP": ("top", "top"),
    "BOTTOM": ("bottom", "bottom garment"),
    "OUTER": ("outerwear", "outerwear"),
    "DRESS": ("dress", "dress"),
    "SHOES": ("shoes", "shoes"),
}

IMAGE_ERRORS = (
    OSError,
    ValueError,
    SyntaxError,
    Image.DecompressionBombError,
)

SUPPORTED_ASPECT_RATIOS = (
    "1:1",
    "2:3",
    "3:2",
    "3:4",
    "4:3",
    "4:5",
    "5:4",
    "9:16",
    "16:9",
    "21:9",
)


class FittingError(Exception):
    """An error code from the virtual fitting API contract."""


def image_part(data: bytes) -> dict:
    try:
        with Image.open(BytesIO(data)) as image:
            if image.format == "MPO":
                image.seek(0)
                output = BytesIO()

                ImageOps.exif_transpose(image).convert("RGB").save(
                    output,
                    format="JPEG",
                    quality=95,
                )

                data = output.getvalue()

        with Image.open(BytesIO(data)) as image:
            mime = MIME_BY_FORMAT.get(image.format)

            if mime is None:
                raise FittingError("UNSUPPORTED_MEDIA_TYPE")

            image.verify()

        with Image.open(BytesIO(data)) as image:
            image.load()

    except IMAGE_ERRORS:
        raise FittingError("INVALID_IMAGE") from None

    return {
        "inlineData": {
            "mimeType": mime,
            "data": base64.b64encode(data).decode("ascii"),
        }
    }


def resolve_aspect_ratio(image: dict) -> str:
    image_data = base64.b64decode(image["inlineData"]["data"])

    with Image.open(BytesIO(image_data)) as source:
        source = ImageOps.exif_transpose(source)
        width, height = source.size

    original_ratio = width / height

    def ratio_difference(ratio: str) -> float:
        w, h = map(int, ratio.split(":"))
        return abs(original_ratio - w / h)

    return min(
        SUPPORTED_ASPECT_RATIOS,
        key=ratio_difference,
    )


async def generate_fitting(
    api_key: str,
    categories: list[str],
    images: list[dict],
) -> bytes:
    parts = build_outfit_parts(
        (GARMENT_ROLES[category] for category in categories),
        images,
    )

    aspect_ratio = await asyncio.to_thread(
        resolve_aspect_ratio, images[0]
    )

    try:
        async with asyncio.timeout(GMS_TIMEOUT_SECONDS):
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(
                    GMS_TIMEOUT_SECONDS,
                    connect=10,
                )
            ) as client:
                response = await client.post(
                    GMS_MODEL_URL,
                    headers={"x-goog-api-key": api_key},
                    json={
                        "contents": [{"parts": parts}],
                        "generationConfig": {
                            "responseModalities": ["IMAGE"],
                            "imageConfig": {
                                "aspectRatio": aspect_ratio,
                            },
                        },
                    },
                )

    except (TimeoutError, httpx.TimeoutException):
        raise FittingError("VIRTUAL_FITTING_TIMEOUT") from None
    except httpx.RequestError:
        raise FittingError("VIRTUAL_FITTING_UNAVAILABLE") from None

    if response.status_code == 429:
        raise FittingError("AI_RATE_LIMIT_EXCEEDED")

    if response.status_code == 504:
        raise FittingError("VIRTUAL_FITTING_TIMEOUT")

    if response.status_code in (401, 403) or response.is_server_error:
        raise FittingError("VIRTUAL_FITTING_UNAVAILABLE")

    if not response.is_success:
        raise FittingError("VIRTUAL_FITTING_FAILED")

    return await asyncio.to_thread(response_jpeg, response)


def response_jpeg(response: httpx.Response) -> bytes:
    try:
        payload = response.json()

        if payload.get("promptFeedback", {}).get("blockReason") in {
            "SAFETY",
            "IMAGE_SAFETY",
            "PROHIBITED_CONTENT",
        }:
            raise FittingError("UNSUITABLE_IMAGE")

        for candidate in payload.get("candidates", []):
            for part in candidate.get("content", {}).get("parts", []):
                image_data = part.get("inlineData")

                if image_data:
                    data = base64.b64decode(
                        image_data["data"],
                        validate=True,
                    )

                    with Image.open(
                        BytesIO(data),
                        formats=list(MIME_BY_FORMAT),
                    ) as image:
                        if image.format == "JPEG":
                            image.load()
                            return data

                        output = BytesIO()

                        ImageOps.exif_transpose(image).convert("RGB").save(
                            output,
                            "JPEG",
                            quality=95,
                        )

                        return output.getvalue()

    except (*IMAGE_ERRORS, AttributeError, KeyError, TypeError):
        raise FittingError("VIRTUAL_FITTING_FAILED") from None

    raise FittingError("VIRTUAL_FITTING_FAILED")
