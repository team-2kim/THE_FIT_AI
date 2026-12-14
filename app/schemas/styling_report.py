from typing import Annotated, Literal, Self
from uuid import UUID

from fastapi import UploadFile
from pydantic import BaseModel, Field, StrictStr, StringConstraints, field_validator, model_validator

LongId = Annotated[int, Field(strict=True, gt=0, le=2**63 - 1)]
NonBlankText = Annotated[str, StringConstraints(strict=True, strip_whitespace=True, min_length=1)]
BodyType = Literal["STRAIGHT", "WAVE", "NATURAL"]
ClassificationStatus = Literal["DETERMINED", "UNDETERMINED"]
AnalysisType = Literal["PERSONALIZED", "GENERAL"]


class StylingBodyProfile(BaseModel):
    classificationVersion: NonBlankText
    classificationStatus: ClassificationStatus
    bodyType: BodyType | None
    bodyTags: list[NonBlankText]
    analysisText: NonBlankText

    @model_validator(mode="after")
    def check_classification(self) -> Self:
        if self.classificationStatus == "DETERMINED" and self.bodyType is None:
            raise ValueError("A determined profile requires a body type.")
        if self.classificationStatus == "UNDETERMINED" and (self.bodyType is not None or self.bodyTags):
            raise ValueError("An undetermined profile requires a null body type and empty body tags.")
        return self


class StylingProduct(BaseModel):
    productId: LongId
    productName: NonBlankText
    categoryCode: NonBlankText
    styleCode: NonBlankText
    description: StrictStr | None = None
    fit: StrictStr | None = None
    length: StrictStr | None = None
    neckline: StrictStr | None = None
    material: StrictStr | None = None


class StylingReportMetadata(BaseModel):
    requestId: UUID
    fittingId: LongId
    bodyProfile: StylingBodyProfile
    products: Annotated[list[StylingProduct], Field(min_length=1)]

    @field_validator("products")
    @classmethod
    def check_unique_product_ids(cls, products: list[StylingProduct]) -> list[StylingProduct]:
        if len({product.productId for product in products}) != len(products):
            raise ValueError("Product IDs must be unique.")
        return products


class StylingReportRequest(BaseModel):
    metadata: StylingReportMetadata
    fittingImage: Annotated[
        UploadFile, Field(description="가상 피팅 결과 JPEG 이미지. 최대 10MB.")
    ]


class StylingProductAnalysis(BaseModel):
    productId: LongId
    suitabilityReason: NonBlankText
    designElements: list[NonBlankText]
    considerations: list[NonBlankText]


class StylingReportData(BaseModel):
    requestId: UUID
    fittingId: LongId
    reportVersion: Literal["STYLING_REPORT_V1"]
    analysisType: AnalysisType
    summary: NonBlankText
    productAnalyses: Annotated[list[StylingProductAnalysis], Field(min_length=1)]
    stylingTips: list[NonBlankText]
    alternativeSuggestions: list[NonBlankText]
    modelVersion: NonBlankText


class StylingReportResponse(BaseModel):
    success: Literal[True]
    data: StylingReportData


StylingReportErrorCode = Literal[
    "INVALID_REQUEST",
    "INVALID_IMAGE",
    "INVALID_SERVICE_TOKEN",
    "STYLING_REPORT_FORBIDDEN",
    "IMAGE_TOO_LARGE",
    "UNSUPPORTED_MEDIA_TYPE",
    "INVALID_BODY_PROFILE",
    "INVALID_PRODUCT_DATA",
    "AI_RATE_LIMIT_EXCEEDED",
    "STYLING_REPORT_FAILED",
    "INVALID_GENERATED_REPORT",
    "STYLING_REPORT_UNAVAILABLE",
    "STYLING_REPORT_TIMEOUT",
]


class StylingReportError(BaseModel):
    code: StylingReportErrorCode
    message: NonBlankText


class StylingReportErrorResponse(BaseModel):
    success: Literal[False]
    error: StylingReportError
