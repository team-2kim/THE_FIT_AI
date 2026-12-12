from collections.abc import Mapping
from dataclasses import dataclass
from fractions import Fraction

from app.services.body_analysis import BodyAnalysisResult, Evidence, MAX_SCORES

S, W, N = "STRAIGHT", "WAVE", "NATURAL"


@dataclass(frozen=True)
class Choice:
    label: str
    tag: str
    types: tuple[str, ...] = ()
    half_points: int = 2
    group: str | None = None


RULES = {
    "Q1": {
        "SHORT": Choice("짧은 목", "SHORT_NECK", (S,), group="neck"),
        "MEDIUM": Choice("중간 정도인 목 길이", "MEDIUM_NECK"),
        "LONG": Choice("긴 목", "LONG_NECK", (W,), group="neck"),
    },
    "Q2": {
        "LEVEL": Choice("거의 수평인 어깨선", "LEVEL_SHOULDERS", (N,), group="shoulder_slope"),
        "SLIGHTLY_SLOPED": Choice("조금 내려가는 어깨선", "SLOPED_SHOULDERS", (W,), group="shoulder_slope"),
        "CLEARLY_SLOPED": Choice("눈에 띄게 내려가는 어깨선", "SLOPED_SHOULDERS", (W,), group="shoulder_slope"),
    },
    "Q3": {
        "BARELY_VISIBLE": Choice("거의 보이지 않는 쇄골", "LESS_VISIBLE_COLLARBONES", (S,), group="joint_outline"),
        "SLIGHTLY_VISIBLE": Choice("살짝 보이는 쇄골", "PARTLY_VISIBLE_COLLARBONES", (W,), 1),
        "PROMINENT": Choice("뚜렷한 쇄골", "PROMINENT_COLLARBONES", (N,), group="joint_outline"),
    },
    "Q4": {
        "BARELY_FELT": Choice("뼈 끝이 잘 느껴지지 않는 둥근 어깨 끝", "BARELY_FELT_SHOULDER_BONE", (S,), group="joint_outline"),
        "SLIGHTLY_FELT": Choice("살짝 느껴지는 어깨 끝 뼈", "SLIGHTLY_FELT_SHOULDER_BONE"),
        "CLEARLY_FELT": Choice("뚜렷하게 느껴지는 어깨 끝 뼈", "CLEARLY_FELT_SHOULDER_BONE", (N,), group="joint_outline"),
    },
    "Q5": {
        "THICK": Choice("두꺼운 몸통", "THICK_TORSO", (S,), group="torso_thickness"),
        "MEDIUM": Choice("중간 정도인 몸통 두께", "MEDIUM_TORSO"),
        "THIN": Choice("얇은 몸통", "THIN_TORSO", (W,), group="torso_thickness"),
    },
    "Q8": {
        "ROUNDED": Choice("둥글고 볼륨이 있는 팔", "ROUNDED_ARMS", (S,), group="arm_outline"),
        "SLIM_SMOOTH": Choice("가늘고 매끄러운 팔 윤곽", "SLIM_SMOOTH_ARMS", (W,), group="arm_outline"),
        "PROMINENT_JOINTS": Choice("눈에 띄는 팔 관절", "PROMINENT_ARM_JOINTS", (N,), group="joint_outline"),
    },
    "Q9": {
        "THICK": Choice("도톰한 손등", "THICK_HANDS", (S,), group="hand_thickness"),
        "MEDIUM": Choice("중간 정도인 손등 두께", "MEDIUM_HAND_THICKNESS"),
        "THIN_FLAT": Choice("얇고 납작한 손등", "THIN_FLAT_HANDS", (W, N)),
    },
    "Q10": {
        "BARELY_PROMINENT": Choice("거의 튀어나오지 않는 손가락 마디", "BARELY_PROMINENT_KNUCKLES", (S,), group="joint_outline"),
        "SLIGHTLY_PROMINENT": Choice("약간 튀어나온 손가락 마디", "SLIGHTLY_PROMINENT_KNUCKLES"),
        "PROMINENT": Choice("뚜렷하게 튀어나온 손가락 마디", "PROMINENT_KNUCKLES", (N,), group="joint_outline"),
    },
    "Q13": {
        "UPPER": Choice("엉덩이 위쪽 볼륨", "UPPER_HIP_VOLUME"),
        "MIDDLE": Choice("엉덩이 가운데 볼륨", "MIDDLE_HIP_VOLUME"),
        "LOWER": Choice("엉덩이 아래쪽 볼륨", "LOWER_HIP_VOLUME"),
    },
    "Q15": {
        "BARELY_VISIBLE": Choice("거의 구분되지 않는 무릎뼈 윤곽", "LESS_VISIBLE_KNEECAPS", (S,), group="joint_outline"),
        "SLIGHTLY_VISIBLE": Choice("살짝 보이는 무릎뼈 윤곽", "VISIBLE_KNEECAPS", (W,), 1),
        "PROMINENT": Choice("뚜렷한 무릎뼈 윤곽", "PROMINENT_KNEECAPS", (N,), group="joint_outline"),
    },
    "Q17": {
        "FIRM": Choice("탄탄한 위팔 안쪽", "FIRM_UPPER_ARMS", (S,), group="arm_texture"),
        "MEDIUM": Choice("중간 정도인 위팔 안쪽 질감", "MEDIUM_ARM_TEXTURE"),
        "SOFT": Choice("부드럽고 말랑한 위팔 안쪽", "SOFT_UPPER_ARMS", (W,), group="arm_texture"),
    },
    "Q18": {
        "UPPER_BODY": Choice("더 눈에 띄는 상체 볼륨", "UPPER_BODY_VOLUME", (S,), group="volume_distribution"),
        "LOWER_BODY": Choice("더 눈에 띄는 하체 볼륨", "LOWER_BODY_VOLUME", (W,), group="volume_distribution"),
        "BALANCED": Choice("비슷한 상하체 볼륨", "BALANCED_BODY_VOLUME"),
    },
    "Q19": {
        "UPPER_BODY": Choice("체중 증가 시 먼저 달라진 상체", "UPPER_BODY_WEIGHT_GAIN", (S,), 1),
        "LOWER_BODY": Choice("체중 증가 시 먼저 달라진 하체", "LOWER_BODY_WEIGHT_GAIN", (W,), 1),
        "BALANCED": Choice("체중 증가 시 비슷하게 변한 상하체", "BALANCED_WEIGHT_GAIN"),
    },
    "Q20": {
        "UPPER_BODY": Choice("체중 감소 시 먼저 가늘어진 상체", "UPPER_BODY_WEIGHT_LOSS", (S,), 1),
        "LOWER_BODY": Choice("체중 감소 시 먼저 가늘어진 하체", "LOWER_BODY_WEIGHT_LOSS", (W,), 1),
        "BALANCED": Choice("체중 감소 시 비슷하게 변한 상하체", "BALANCED_WEIGHT_LOSS"),
    },
}

MAX_HALF_POINTS = {
    kind: sum(max((choice.half_points for choice in choices.values() if kind in choice.types), default=0)
              for choices in RULES.values())
    for kind in MAX_SCORES
}


def analyze_body_type_v2(answers: Mapping[str, str]) -> BodyAnalysisResult:
    if answers.keys() != RULES.keys():
        raise ValueError("Provide exactly one answer for each v2 question")

    half_points = dict.fromkeys(MAX_SCORES, 0)
    groups = {kind: set() for kind in MAX_SCORES}
    evidence = []
    tags = []
    for question, choices in RULES.items():
        answer = answers[question]
        if answer == "UNKNOWN":
            continue
        if not isinstance(answer, str) or answer not in choices:
            raise ValueError(f"Invalid answer code for {question}")
        choice = choices[answer]
        tags.append(choice.tag)
        if choice.types:
            evidence.append(Evidence(question, answer, choice.types, choice.label))
        for kind in choice.types:
            half_points[kind] += choice.half_points
            if choice.group:
                groups[kind].add(choice.group)

    ratios = {kind: Fraction(points, MAX_HALF_POINTS[kind]) for kind, points in half_points.items()}
    counts = {kind: len(features) for kind, features in groups.items()}
    top = max(ratios.values())
    leaders = tuple(kind for kind, ratio in ratios.items() if ratio == top)
    representative = recommended = None
    candidates = ()
    if not top:
        reason = "NO_SCORING_EVIDENCE"
        candidates = leaders
    elif len(leaders) > 1:
        reason = "TIE"
        candidates = leaders
    elif counts[leaders[0]] < 2:
        reason = "INSUFFICIENT_EXCLUSIVE_EVIDENCE"
        recommended = leaders[0]
    else:
        reason = "CLASSIFIED"
        representative = leaders[0]

    return BodyAnalysisResult(
        representative, reason, {kind: points / 2 for kind, points in half_points.items()},
        ratios, counts, tuple(evidence), recommended, candidates, tuple(dict.fromkeys(tags)),
    )
