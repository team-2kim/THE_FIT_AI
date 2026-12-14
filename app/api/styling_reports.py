import json
import logging
import os
from io import BytesIO
from secrets import compare_digest
from typing import Annotated

from dotenv import dotenv_values
from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from PIL import Image
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import FormData, Headers, UploadFile
from starlette.formparsers import MultiPartException
from starlette.requests import ClientDisconnect

from app.api.multipart import CompleteMultipartParser
from app.schemas.styling_report import (
    StylingReportErrorCode,
    StylingReportErrorResponse,
    StylingReportMetadata,
    StylingReportRequest,
    StylingReportResponse,
)
from app.services.gemini_body_analysis_explanation import ENV_FILE
from app.services.styling_report import StylingReportGenerationError, generate_styling_report
from app.services.styling_report_response import assemble_styling_report

router = APIRouter()
logger = logging.getLogger(__name__)
bearer = HTTPBearer(auto_error=False)
MAX_IMAGE_BYTES = 10 * 1024 * 1024
MAX_METADATA_BYTES = 1024 * 1024

ERRORS: dict[StylingReportErrorCode, tuple[int, str]] = {
    "INVALID_REQUEST": (400, "요청 형식 또는 필수 입력값이 올바르지 않습니다."),
    "INVALID_IMAGE": (400, "유효하지 않은 가상 피팅 이미지입니다."),
    "INVALID_SERVICE_TOKEN": (401, "서비스 인증 정보가 없거나 유효하지 않습니다."),
    "STYLING_REPORT_FORBIDDEN": (403, "스타일링 리포트 API를 호출할 권한이 없습니다."),
    "IMAGE_TOO_LARGE": (413, "허용된 이미지 용량을 초과했습니다."),
    "UNSUPPORTED_MEDIA_TYPE": (415, "지원하지 않는 데이터 형식입니다."),
    "INVALID_BODY_PROFILE": (422, "체형 분석 결과가 올바르지 않습니다."),
    "INVALID_PRODUCT_DATA": (422, "상품 정보가 올바르지 않습니다."),
    "AI_RATE_LIMIT_EXCEEDED": (429, "AI API 호출 한도를 초과했습니다."),
    "STYLING_REPORT_FAILED": (500, "스타일링 리포트 생성에 실패했습니다."),
    "INVALID_GENERATED_REPORT": (500, "생성된 스타일링 리포트가 응답 규격을 충족하지 않습니다."),
    "STYLING_REPORT_UNAVAILABLE": (503, "현재 스타일링 리포트를 생성할 수 없습니다."),
    "STYLING_REPORT_TIMEOUT": (504, "스타일링 리포트 응답 제한시간을 초과했습니다."),
}

METADATA_EXAMPLE = json.dumps({
    "requestId": "b2c3d4e5-2222-4222-8222-23456789abcd",
    "fittingId": 1001,
    "bodyProfile": {
        "classificationVersion": "BODY_RULE_V1",
        "classificationStatus": "UNDETERMINED",
        "bodyType": None,
        "bodyTags": [],
        "analysisText": "설문 응답을 바탕으로 대표 체형 판정을 보류했습니다.",
    },
    "products": [
        {"productId": 101, "productName": "회색 블라우스", "categoryCode": "SHIRT_BLOUSE",
         "styleCode": "BASIC_MINIMAL", "neckline": "COLLAR"},
    ],
}, ensure_ascii=False)


class StylingReportRequestError(Exception):
    def __init__(self, code: StylingReportErrorCode) -> None:
        super().__init__(code)
        self.code = code


def media_type(content_type: str | None) -> str:
    return (content_type or "").split(";", 1)[0].strip().lower()


class StylingReportMultipartParser(CompleteMultipartParser):
    def on_part_begin(self) -> None:
        super().on_part_begin()
        self.part_bytes = 0

    def on_headers_finished(self) -> None:
        super().on_headers_finished()
        if self._current_part.field_name == "metadata":
            content_type = media_type(Headers(raw=self._current_part.item_headers).get("content-type"))
            if content_type not in ("", "text/plain", "application/json"):
                raise StylingReportRequestError("UNSUPPORTED_MEDIA_TYPE")

    def on_part_data(self, data: bytes, start: int, end: int) -> None:
        self.part_bytes += end - start
        if self._current_part.field_name == "fittingImage" and self._current_part.file is not None:
            if self.part_bytes > MAX_IMAGE_BYTES:
                raise StylingReportRequestError("IMAGE_TOO_LARGE")
        elif self.part_bytes > MAX_METADATA_BYTES:
            raise StylingReportRequestError("INVALID_REQUEST")
        super().on_part_data(data, start, end)


def validate_metadata(raw: str | bytes) -> StylingReportMetadata:
    try:
        return StylingReportMetadata.model_validate_json(raw)
    except ValidationError as error:
        locations = error.errors(include_input=False, include_context=False, include_url=False)
        if any(not item["loc"] or item["type"] == "missing" or item["loc"][0] in ("requestId", "fittingId")
               for item in locations):
            raise StylingReportRequestError("INVALID_REQUEST") from None
        if any(item["loc"][0] == "bodyProfile" for item in locations):
            raise StylingReportRequestError("INVALID_BODY_PROFILE") from None
        raise StylingReportRequestError("INVALID_PRODUCT_DATA") from None


async def parse_parts(form: FormData) -> StylingReportRequest:
    metadata_parts = form.getlist("metadata")
    images = form.getlist("fittingImage")
    if len(metadata_parts) != 1 or len(images) != 1 or not isinstance(images[0], UploadFile):
        raise StylingReportRequestError("INVALID_REQUEST")
    metadata = metadata_parts[0]
    raw = await metadata.read() if isinstance(metadata, UploadFile) else metadata
    return StylingReportRequest(metadata=validate_metadata(raw), fittingImage=images[0])


def validate_jpeg(data: bytes) -> None:
    try:
        with Image.open(BytesIO(data), formats=["JPEG"]) as image:
            image.verify()
        with Image.open(BytesIO(data), formats=["JPEG"]) as image:
            image.load()
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        raise StylingReportRequestError("INVALID_IMAGE") from None


def authorize(credentials: HTTPAuthorizationCredentials | None, settings: dict[str, str | None]) -> None:
    token = credentials.credentials.encode() if credentials else b""
    expected = os.getenv("STYLING_REPORT_SERVICE_TOKEN") or settings.get("STYLING_REPORT_SERVICE_TOKEN")
    if expected and compare_digest(token, expected.encode()):
        return
    for name in ("BODY_ANALYSIS_SERVICE_TOKEN", "VIRTUAL_FITTING_SERVICE_TOKEN"):
        other = os.getenv(name) or settings.get(name)
        if other and compare_digest(token, other.encode()):
            raise StylingReportRequestError("STYLING_REPORT_FORBIDDEN")
    raise StylingReportRequestError("INVALID_SERVICE_TOKEN")


@router.post(
    "/internal/v1/styling-reports",
    response_model=StylingReportResponse,
    responses={
        status: {
            "description": " / ".join(code for code, (number, _) in ERRORS.items() if number == status),
            "model": StylingReportErrorResponse,
        }
        for status in sorted({number for number, _ in ERRORS.values()})
    },
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "multipart/form-data": {
                    "schema": {
                        "type": "object",
                        "required": ["metadata", "fittingImage"],
                        "properties": {
                            "metadata": {"type": "string", "example": METADATA_EXAMPLE},
                            "fittingImage": {"type": "string", "format": "binary"},
                        },
                    },
                    "encoding": {
                        "metadata": {"contentType": "application/json"},
                        "fittingImage": {"contentType": "image/jpeg"},
                    },
                },
            },
        },
    },
)
async def styling_reports(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> StylingReportResponse | JSONResponse:
    request_id = None
    try:
        settings = dotenv_values(ENV_FILE)
        authorize(credentials, settings)
        if media_type(request.headers.get("content-type")) != "multipart/form-data":
            raise StylingReportRequestError("UNSUPPORTED_MEDIA_TYPE")

        parser = StylingReportMultipartParser(
            request.headers, request.stream(), max_files=2, max_fields=2, max_part_size=MAX_METADATA_BYTES
        )
        try:
            form = await parser.parse()
        except (MultiPartException, ClientDisconnect):
            raise StylingReportRequestError("INVALID_REQUEST") from None
        try:
            parts = await parse_parts(form)
            request_id = parts.metadata.requestId
            if media_type(parts.fittingImage.content_type) != "image/jpeg":
                raise StylingReportRequestError("UNSUPPORTED_MEDIA_TYPE")
            image = await parts.fittingImage.read()
        finally:
            await form.close()

        await run_in_threadpool(validate_jpeg, image)
        api_key = os.getenv("GEMINI_API_KEY") or settings.get("GEMINI_API_KEY") or ""
        generated = await generate_styling_report(api_key, parts.metadata, image)
        return assemble_styling_report(parts.metadata, generated)
    except (StylingReportRequestError, StylingReportGenerationError) as error:
        code = error.code
        if ERRORS[code][0] >= 500:
            logger.warning("Styling report request %s returned %s", request_id, code)
    except Exception as error:
        logger.error("Styling report failed for request %s (%s)", request_id, type(error).__name__)
        code = "STYLING_REPORT_FAILED"

    status, message = ERRORS[code]
    headers = {"WWW-Authenticate": "Bearer"} if status == 401 else None
    return JSONResponse({"success": False, "error": {"code": code, "message": message}}, status, headers)
