import base64
import binascii
import os
from pathlib import Path
from typing import Literal

import httpx
from dotenv import dotenv_values
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, field_validator

router = APIRouter()
ENV_FILE = Path(__file__).resolve().parents[1] / ".env"
MAX_IMAGE_BYTES = 4 * 1024 * 1024


class FittingImage(BaseModel):
    mimeType: Literal["image/jpeg", "image/png", "image/webp"]
    data: str = Field(min_length=4, max_length=4 * ((MAX_IMAGE_BYTES + 2) // 3))

    @field_validator("data")
    @classmethod
    def validate_base64(cls, value: str) -> str:
        try:
            image = base64.b64decode(value, validate=True)
        except (ValueError, binascii.Error):
            raise ValueError("Expected a base64-encoded image") from None
        if not image or len(image) > MAX_IMAGE_BYTES:
            raise ValueError("Image must be between 1 byte and 4 MiB")
        return value


class VirtualTryOnRequest(BaseModel):
    model_config = {"hide_input_in_errors": True}

    personImage: FittingImage
    garmentImage: FittingImage


class VirtualTryOnResponse(BaseModel):
    image: FittingImage


@router.post("/internal/virtual-try-on", response_model=VirtualTryOnResponse)
def generate_virtual_try_on(request: VirtualTryOnRequest):
    api_key = os.getenv("GEMINI_API_KEY") or dotenv_values(ENV_FILE).get("GEMINI_API_KEY")
    if not api_key:
        raise HTTPException(503, "Image generation is unavailable")

    parts = [
        {"text": (
            "Create one photorealistic virtual try-on image. Image 1 is the person. "
            "Image 2 is a clothing reference. Replace only the corresponding garment "
            "on the person in image 1. Preserve their face, body proportions, pose, "
            "background, and other clothing. Preserve the reference garment's color, "
            "pattern, and visible details. If image 2 contains a model, use only their "
            "garment as reference. Return only the edited image."
        )},
        {"inlineData": request.personImage.model_dump()},
        {"inlineData": request.garmentImage.model_dump()},
    ]
    try:
        response = httpx.post(
            "https://generativelanguage.googleapis.com/v1beta/models/"
            "gemini-2.5-flash-image:generateContent",
            headers={"x-goog-api-key": api_key},
            json={
                "contents": [{"parts": parts}],
                "generationConfig": {"responseModalities": ["IMAGE"]},
            },
            timeout=httpx.Timeout(90, connect=5),
        )
        if response.status_code == 429:
            raise HTTPException(503, "Image generation quota is temporarily unavailable")
        response.raise_for_status()
        for candidate in response.json().get("candidates", []):
            for part in candidate.get("content", {}).get("parts", []):
                if "inlineData" in part:
                    return VirtualTryOnResponse(image=FittingImage.model_validate(part["inlineData"]))
    except httpx.TimeoutException:
        raise HTTPException(504, "Image generation timed out") from None
    except (httpx.HTTPError, ValueError, AttributeError, TypeError):
        raise HTTPException(502, "Image generation failed") from None

    raise HTTPException(502, "Image generation returned no image")
