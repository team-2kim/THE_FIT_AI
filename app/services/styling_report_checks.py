import re
from collections import Counter


MATERIAL_NAMES = {
    "벨벳": r"벨벳|벨로아|velvet|velour",
    "면": r"순면|코튼|cotton|(?<![가-힣])면(?=\s*(?:소재|원단|혼방|이나|과|으로|[0-9]|원피스|셔츠|티셔츠|바지|팬츠|$))",
    "울": r"모직|wool|(?<![가-힣])울(?=\s*(?:소재|원단|혼방|코트|니트|[0-9]|$))",
    "가죽": r"가죽|leather",
    "인조가죽": r"인조\s*가죽|합성\s*가죽|페이크\s*레더|faux\s+leather|synthetic\s+leather",
    "스웨이드": r"스웨이드|suede",
    "실크": r"실크|견직물|silk",
    "린넨": r"린넨|리넨|linen",
    "폴리에스터": r"폴리에스테르|폴리에스터|폴리(?=\s*(?:소재|원단|혼방|[0-9]|$))|polyester",
    "나일론": r"나일론|nylon",
    "레이온": r"레이온|비스코스|rayon|viscose",
    "캐시미어": r"캐시미어|캐시미르|cashmere",
    "아크릴": r"아크릴|acrylic",
    "스판덱스": r"스판덱스|엘라스테인|spandex|elastane",
    "코듀로이": r"코듀로이|골덴|corduroy",
    "데님": r"데님|denim",
    "새틴": r"새틴|사틴|satin",
    "시폰": r"시폰|쉬폰|chiffon",
}

MATERIAL_PATTERNS = {
    name: re.compile(rf"(?<![A-Za-z])(?:{pattern})(?![A-Za-z])", re.IGNORECASE)
    for name, pattern in MATERIAL_NAMES.items()
}
NON_ASSERTION = re.compile(r"^\s*(?:(?:소재|원단)?\s*(?:인지|여부|입니까|인가요)|처럼\s*보이|(?:소재|원단)?\s*[가이]\s*아니)")
CURRENT_ITEM = re.compile(r"현재\s*(?:착용|상품|선택)|이\s+(?:상품|원피스|코트|바지|로퍼|블라우스)")
MATERIAL_PREMISE = re.compile(r"(?:소재|원단)\s*(?:특성상|특유의)")


def recognized_materials(text):
    found = {name for name, pattern in MATERIAL_PATTERNS.items() if pattern.search(text)}
    if "인조가죽" in found:
        # The longer term wins when the words "가죽" or "leather" are part of that term.
        remaining = MATERIAL_PATTERNS["인조가죽"].sub("", text)
        if not MATERIAL_PATTERNS["가죽"].search(remaining):
            found.discard("가죽")
    return found


def current_item_context(text):
    if "대신" in text:
        return text.partition("대신")[0]
    if CURRENT_ITEM.search(text) or MATERIAL_PREMISE.search(text):
        return text.partition(",")[0]
    return ""


def check_material_claims(generated, products):
    allowed = {
        product["productId"]: recognized_materials(product.get("material") or "")
        for product in products
    }
    all_allowed = set().union(*allowed.values())
    issues = []

    def check(text, field, allowed_materials, product_id=None, claim_context=None):
        context = text if claim_context is None else claim_context
        for material in sorted(recognized_materials(context) - allowed_materials):
            mentions = MATERIAL_PATTERNS[material].finditer(context)
            if all(NON_ASSERTION.match(context[mention.end():]) for mention in mentions):
                continue
            issues.append({
                "productId": product_id,
                "field": field,
                "material": material,
                "text": text,
            })

    summary_id = products[0]["productId"] if len(products) == 1 else None
    check(generated["summary"], "summary", all_allowed, summary_id)
    for analysis in generated["productAnalyses"]:
        product_id = analysis["productId"]
        check(analysis["suitabilityReason"], "suitabilityReason", allowed[product_id], product_id)
        for field in ("imageObservations", "considerations"):
            for index, text in enumerate(analysis[field]):
                check(text, f"{field}[{index}]", allowed[product_id], product_id)

    for field in ("stylingTips", "alternativeSuggestions"):
        for index, text in enumerate(generated[field]):
            check(text, f"{field}[{index}]", all_allowed, summary_id, current_item_context(text))

    return {"passed": not issues, "issues": issues}


def check_survey_evidence(analyses, survey_evidence, analysis_type):
    answers = {item["questionId"]: item["answerText"] for item in survey_evidence}
    issues = []
    citations = []
    for analysis in analyses:
        product_id = analysis["productId"]
        evidence_ids = analysis["surveyEvidenceIds"]
        quotes = [
            curly or straight
            for curly, straight in re.findall(r'“([^”]+)”|"([^"]+)"', analysis["suitabilityReason"])
        ]
        if not evidence_ids and not quotes:
            continue

        expected_quotes = [answers.get(question_id) for question_id in evidence_ids]
        citations.append({"productId": product_id, "questionIds": evidence_ids, "quotes": quotes})
        if analysis_type == "GENERAL":
            issues.append(f"Product {product_id}: general analysis must not cite survey evidence.")
        elif (
            len(set(evidence_ids)) != len(evidence_ids)
            or None in expected_quotes
            or Counter(quotes) != Counter(expected_quotes)
        ):
            issues.append(f"Product {product_id}: survey quotes do not match the declared answer IDs.")

    if analysis_type == "PERSONALIZED" and not citations:
        issues.append("No personalized survey quote was found.")
    return {"passed": not issues, "citations": citations, "issues": issues}
