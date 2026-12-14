import json
import logging
import os
from pathlib import Path
from secrets import compare_digest
from typing import Annotated, Literal
from uuid import UUID

from dotenv import dotenv_values
from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import FormData, UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser
from starlette.requests import ClientDisconnect

from app.services.virtual_fitting import FittingError, GARMENT_ROLES, generate_fitting, image_part

router = APIRouter()
logger = logging.getLogger(__name__)
bearer = HTTPBearer(auto_error=False)
ENV_FILE = Path(__file__).resolve().parents[2] / ".env"
MAX_IMAGE_BYTES = 10 * 1024 * 1024
MODEL_VERSION = "VTO_V1"

ERRORS = {
    "INVALID_REQUEST": (400, "요청 형식 또는 필수 입력값이 올바르지 않습니다."),
    "INVALID_IMAGE": (400, "유효하지 않은 이미지입니다."),
    "INVALID_SERVICE_TOKEN": (401, "서비스 인증 정보가 없거나 유효하지 않습니다."),
    "VIRTUAL_FITTING_FORBIDDEN": (403, "가상 피팅 API를 호출할 권한이 없습니다."),
    "IMAGE_TOO_LARGE": (413, "허용된 이미지 용량을 초과했습니다."),
    "UNSUPPORTED_MEDIA_TYPE": (415, "지원하지 않는 데이터 형식입니다."),
    "UNSUPPORTED_GARMENT_CATEGORY": (422, "가상 피팅을 지원하지 않는 의류 카테고리입니다."),
    "UNSUITABLE_IMAGE": (422, "가상 피팅 처리가 불가능한 이미지입니다."),
    "AI_RATE_LIMIT_EXCEEDED": (429, "AI 모델 호출 한도를 초과했습니다."),
    "VIRTUAL_FITTING_FAILED": (500, "가상 착용 이미지 생성에 실패했습니다."),
    "VIRTUAL_FITTING_UNAVAILABLE": (503, "현재 가상 피팅을 처리할 수 없습니다."),
    "VIRTUAL_FITTING_TIMEOUT": (504, "가상 피팅 응답 제한시간을 초과했습니다."),
}


class ErrorDetail(BaseModel):
    code: str
    message: str


class ErrorResponse(BaseModel):
    success: Literal[False]
    error: ErrorDetail


class FittingMultipartParser(MultiPartParser):
    def on_part_begin(self) -> None:
        super().on_part_begin()
        self.file_bytes = 0

    def on_part_data(self, data: bytes, start: int, end: int) -> None:
        if self._current_part.file is not None:
            self.file_bytes += end - start
            if self.file_bytes > MAX_IMAGE_BYTES:
                raise FittingError("IMAGE_TOO_LARGE")
        super().on_part_data(data, start, end)

    def on_end(self) -> None:
        self.complete = True

    async def parse(self) -> FormData:
        self.complete = False
        form = await super().parse()
        if not self.complete:
            await form.close()
            raise MultiPartException("Incomplete multipart body.")
        return form


def parse_fields(form: FormData) -> tuple[str, list[str], list[UploadFile]]:
    request_ids = form.getlist("requestId")
    garments_fields = form.getlist("garments")
    people = form.getlist("personImage")
    if (
        len(request_ids) != 1 or not isinstance(request_ids[0], str)
        or len(garments_fields) != 1 or not isinstance(garments_fields[0], str)
        or len(people) != 1 or not isinstance(people[0], UploadFile)
    ):
        raise FittingError("INVALID_REQUEST")
    request_id = request_ids[0]
    try:
        if str(UUID(request_id)) != request_id.lower():
            raise ValueError("Non-canonical UUID")
        garments = json.loads(garments_fields[0])
    except (ValueError, RecursionError):
        raise FittingError("INVALID_REQUEST") from None

    files = form.getlist("garmentImage")
    if not isinstance(garments, list) or not garments or len(garments) != len(files):
        raise FittingError("INVALID_REQUEST")
    if not all(isinstance(file, UploadFile) for file in files):
        raise FittingError("INVALID_REQUEST")

    categories = []
    for garment in garments:
        if not isinstance(garment, dict):
            raise FittingError("INVALID_REQUEST")
        product_id = garment.get("productId")
        category = garment.get("garmentCategory")
        if type(product_id) is not int or not 1 <= product_id <= 2**63 - 1 or not isinstance(category, str):
            raise FittingError("INVALID_REQUEST")
        if category not in GARMENT_ROLES:
            raise FittingError("UNSUPPORTED_GARMENT_CATEGORY")
        categories.append(category)
    return request_id, categories, [*people, *files]


@router.post(
    "/internal/v1/virtual-fittings",
    response_class=Response,
    responses={
        200: {
            "description": "가상 피팅 완료",
            "content": {"image/jpeg": {"schema": {"type": "string", "format": "binary"}}},
            "headers": {
                "X-Request-Id": {"schema": {"type": "string", "format": "uuid"}},
                "X-Model-Version": {"schema": {"type": "string", "example": MODEL_VERSION}},
            },
        },
        **{
            status: {
                "description": " / ".join(code for code, (number, _) in ERRORS.items() if number == status),
                "model": ErrorResponse,
            }
            for status in sorted({number for number, _ in ERRORS.values()})
        },
    },
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "multipart/form-data": {
                    "schema": {
                        "type": "object",
                        "required": ["requestId", "personImage", "garments", "garmentImage"],
                        "properties": {
                            "requestId": {"type": "string", "format": "uuid"},
                            "personImage": {"type": "string", "format": "binary"},
                            "garments": {
                                "type": "string",
                                "example": '[{"productId":101,"garmentCategory":"TOP"}]',
                            },
                            "garmentImage": {
                                "type": "array",
                                "items": {"type": "string", "format": "binary"},
                            },
                        },
                    },
                },
            },
        },
    },
)
async def virtual_fittings(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> Response:
    request_id = None
    try:
        settings = dotenv_values(ENV_FILE)
        expected = os.getenv("VIRTUAL_FITTING_SERVICE_TOKEN") or settings.get("VIRTUAL_FITTING_SERVICE_TOKEN")
        body_token = os.getenv("BODY_ANALYSIS_SERVICE_TOKEN") or settings.get("BODY_ANALYSIS_SERVICE_TOKEN")
        token = credentials.credentials.encode() if credentials else b""
        if not expected or not compare_digest(token, expected.encode()):
            if body_token and compare_digest(token, body_token.encode()):
                raise FittingError("VIRTUAL_FITTING_FORBIDDEN")
            raise FittingError("INVALID_SERVICE_TOKEN")

        media_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
        if media_type != "multipart/form-data":
            raise FittingError("UNSUPPORTED_MEDIA_TYPE")

        parser = FittingMultipartParser(request.headers, request.stream())
        try:
            form = await parser.parse()
        except (MultiPartException, ClientDisconnect):
            raise FittingError("INVALID_REQUEST") from None
        try:
            request_id, categories, files = parse_fields(form)
            images = [await run_in_threadpool(image_part, await file.read()) for file in files]
        finally:
            await form.close()

        api_key = os.getenv("GMS_API_KEY") or settings.get("GMS_API_KEY")
        if not api_key:
            raise FittingError("VIRTUAL_FITTING_UNAVAILABLE")
        result = await generate_fitting(api_key, categories, images)
        return Response(
            content=result,
            media_type="image/jpeg",
            headers={"X-Request-Id": request_id, "X-Model-Version": MODEL_VERSION},
        )
    except FittingError as error:
        code = str(error)
        if ERRORS[code][0] >= 500:
            logger.warning("Virtual fitting request %s returned %s", request_id, code)
    except Exception as error:
        logger.error("Virtual fitting failed for request %s (%s)", request_id, type(error).__name__)
        code = "VIRTUAL_FITTING_FAILED"

    status, message = ERRORS[code]
    headers = {"WWW-Authenticate": "Bearer"} if status == 401 else None
    return JSONResponse({"success": False, "error": {"code": code, "message": message}}, status, headers)
