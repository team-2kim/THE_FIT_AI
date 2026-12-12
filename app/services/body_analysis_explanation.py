from app.services.body_analysis import BodyAnalysisResult

TYPE_LABELS = {"STRAIGHT": "스트레이트", "WAVE": "웨이브", "NATURAL": "내추럴"}

EVIDENCE_LABELS = {
    ("Q1", "THIN"): "얇은 가슴",
    ("Q1", "THICK"): "두꺼운 가슴",
    ("Q2", "LEVEL"): "거의 수평인 어깨선",
    ("Q2", "SLOPED"): "바깥쪽으로 내려가는 어깨선",
    ("Q3", "BARELY_VISIBLE"): "거의 구분되지 않는 무릎뼈 윤곽",
    ("Q3", "VISIBLE"): "보이는 무릎뼈 윤곽",
    ("Q3", "PROMINENT"): "뚜렷한 무릎뼈 윤곽",
    ("Q4", "BARELY_VISIBLE"): "거의 보이지 않는 쇄골 윤곽",
    ("Q5", "THIN_FLAT"): "얇고 납작한 손등",
    ("Q5", "THICK"): "도톰한 손등",
    ("Q6", "SHORT"): "짧은 목",
    ("Q6", "LONG"): "긴 목",
    ("Q7", "SHORT"): "짧은 허리 구간",
    ("Q7", "LONG"): "긴 허리 구간",
}

HOLD_MESSAGES = {
    "NO_SCORING_EVIDENCE": "선택하신 응답에서 유형을 판단할 근거를 찾기 어려웠어요.",
    "TIE": "두 가지 이상의 유형이 같은 비율로 가장 높아 대표 유형 결정을 보류했어요.",
    "INSUFFICIENT_EXCLUSIVE_EVIDENCE": (
        "가장 높은 유형을 단독으로 뒷받침하는 응답이 두 개 미만이라 "
        "대표 유형 결정을 보류했어요."
    ),
}


def explain_body_analysis(result: BodyAnalysisResult) -> str:
    """Turn an internal analysis result into Korean text for the user."""
    body_type = result.representative_type
    if result.recommended_type:
        label = TYPE_LABELS[result.recommended_type]
        return f"설문에서 {label} 점수가 가장 높아 피팅 유형으로 추천해요. 다른 유형으로도 변경할 수 있어요."

    if body_type is None:
        return HOLD_MESSAGES[result.reason]

    evidence = [
        item.label or EVIDENCE_LABELS[item.question, item.answer]
        for item in result.evidence
        if body_type in item.supported_types
    ]
    return (
        f"설문 응답을 바탕으로 대표 유형을 {TYPE_LABELS[body_type]}로 분류했어요. "
        f"판정에 반영된 응답은 {', '.join(evidence)} 등이에요."
    )
