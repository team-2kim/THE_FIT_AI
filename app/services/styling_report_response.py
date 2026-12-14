import logging
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.schemas.styling_report import (
    LongId,
    NonBlankText,
    StylingProductAnalysis,
    StylingReportData,
    StylingReportMetadata,
    StylingReportResponse,
)
from app.services.styling_report import GeneratedStylingReport, StylingReportGenerationError
from app.services.styling_report_checks import check_material_claims, check_survey_evidence

logger = logging.getLogger(__name__)

ATTRIBUTE_LABELS = {"fit": "핏", "length": "기장", "neckline": "넥라인", "material": "소재"}


class ModelProductAnalysis(BaseModel):
    model_config = ConfigDict(extra="forbid")

    productId: LongId
    suitabilityReason: NonBlankText
    imageObservations: list[NonBlankText]
    surveyEvidenceIds: list[NonBlankText]
    considerations: list[NonBlankText]


class ModelReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    summary: NonBlankText
    productAnalyses: Annotated[list[ModelProductAnalysis], Field(min_length=1)]
    stylingTips: list[NonBlankText]
    alternativeSuggestions: list[NonBlankText]


def confirmed_design_elements(product: dict) -> list[str]:
    return [
        f"{label}: {value.strip()}"
        for field, label in ATTRIBUTE_LABELS.items()
        if (value := product.get(field)) is not None and value.strip()
    ]


def assemble_styling_report(
    metadata: StylingReportMetadata, generated: GeneratedStylingReport
) -> StylingReportResponse:
    try:
        report = ModelReport.model_validate(generated.report)
    except ValidationError:
        raise StylingReportGenerationError("INVALID_GENERATED_REPORT") from None

    analyses_by_id = {analysis.productId: analysis for analysis in report.productAnalyses}
    requested_ids = {product.productId for product in metadata.products}
    if len(analyses_by_id) != len(report.productAnalyses) or analyses_by_id.keys() != requested_ids:
        raise StylingReportGenerationError("INVALID_GENERATED_REPORT")

    product_data = [product.model_dump(exclude_none=True) for product in metadata.products]
    model_data = report.model_dump()
    survey_check = check_survey_evidence(
        model_data["productAnalyses"], generated.survey_evidence, generated.analysis_type
    )
    material_check = check_material_claims(model_data, product_data)
    if survey_check["issues"]:
        logger.warning("Styling report %s survey evidence issues: %s", metadata.requestId, survey_check["issues"])
    if material_check["issues"]:
        logger.warning(
            "Styling report %s material claim issues: %s",
            metadata.requestId,
            [(issue["productId"], issue["field"], issue["material"]) for issue in material_check["issues"]],
        )

    analyses = []
    for product in product_data:
        analysis = analyses_by_id[product["productId"]]
        analyses.append(
            StylingProductAnalysis(
                productId=analysis.productId,
                suitabilityReason=analysis.suitabilityReason,
                designElements=confirmed_design_elements(product),
                considerations=analysis.considerations,
            )
        )

    return StylingReportResponse(
        success=True,
        data=StylingReportData(
            requestId=metadata.requestId,
            fittingId=metadata.fittingId,
            reportVersion="STYLING_REPORT_V1",
            analysisType=generated.analysis_type,
            summary=report.summary,
            productAnalyses=analyses,
            stylingTips=report.stylingTips,
            alternativeSuggestions=report.alternativeSuggestions,
            modelVersion="GEMINI_V1",
        ),
    )
