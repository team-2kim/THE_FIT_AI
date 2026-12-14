from collections.abc import Mapping
from dataclasses import dataclass
from fractions import Fraction

MAX_SCORES = {"STRAIGHT": 6, "WAVE": 6, "NATURAL": 3}

TAG_CODES = {
    "Q1": dict(THIN="THIN_CHEST", MEDIUM="MEDIUM_CHEST", THICK="THICK_CHEST"),
    "Q2": dict(LEVEL="LEVEL_SHOULDERS", SLOPED="SLOPED_SHOULDERS"),
    "Q3": dict(BARELY_VISIBLE="LESS_VISIBLE_KNEECAPS", VISIBLE="VISIBLE_KNEECAPS",
               PROMINENT="PROMINENT_KNEECAPS"),
    "Q4": dict(BARELY_VISIBLE="LESS_VISIBLE_COLLARBONES",
               PARTLY_VISIBLE="PARTLY_VISIBLE_COLLARBONES",
               PROMINENT="PROMINENT_COLLARBONES"),
    "Q5": dict(THIN_FLAT="THIN_FLAT_HANDS", MEDIUM="MEDIUM_HAND_THICKNESS",
               THICK="THICK_HANDS"),
    "Q6": dict(SHORT="SHORT_NECK", MEDIUM="MEDIUM_NECK", LONG="LONG_NECK"),
    "Q7": dict(SHORT="SHORT_WAIST", MEDIUM="MEDIUM_WAIST", LONG="LONG_WAIST"),
}

# An empty tuple marks a valid choice that awards no points.
ANSWER_TYPES = {
    "Q1": {"THIN": ("WAVE",), "MEDIUM": (), "THICK": ("STRAIGHT",)},
    "Q2": {"LEVEL": ("NATURAL",), "SLOPED": ("WAVE",)},
    "Q3": {
        "BARELY_VISIBLE": ("STRAIGHT",),
        "VISIBLE": ("WAVE",),
        "PROMINENT": ("NATURAL",),
    },
    "Q4": {"BARELY_VISIBLE": ("STRAIGHT",), "PARTLY_VISIBLE": (), "PROMINENT": ()},
    "Q5": {"THIN_FLAT": ("WAVE", "NATURAL"), "MEDIUM": (), "THICK": ("STRAIGHT",)},
    "Q6": {"SHORT": ("STRAIGHT",), "MEDIUM": (), "LONG": ("WAVE",)},
    "Q7": {"SHORT": ("STRAIGHT",), "MEDIUM": (), "LONG": ("WAVE",)},
}


@dataclass(frozen=True)
class Evidence:
    question: str
    answer: str
    supported_types: tuple[str, ...]
    label: str | None = None


@dataclass(frozen=True)
class BodyAnalysisResult:
    representative_type: str | None
    reason: str
    scores: dict[str, int | float]
    ratios: dict[str, Fraction]
    exclusive_counts: dict[str, int]
    evidence: tuple[Evidence, ...]
    recommended_type: str | None = None
    candidate_types: tuple[str, ...] = ()
    tags: tuple[str, ...] = ()


def analyze_body_type(answers: Mapping[str, str]) -> BodyAnalysisResult:
    """Analyze seven internal answer codes. Use UNKNOWN for unsure answers."""
    if answers.keys() != ANSWER_TYPES.keys():
        raise ValueError("Provide exactly one answer for each question Q1 through Q7")

    scores = dict.fromkeys(MAX_SCORES, 0)
    exclusive_counts = dict.fromkeys(MAX_SCORES, 0)
    evidence = []

    for question, choices in ANSWER_TYPES.items():
        answer = answers[question]
        if not isinstance(answer, str) or (answer != "UNKNOWN" and answer not in choices):
            raise ValueError(f"Invalid answer code for {question}")
        supported_types = choices.get(answer, ())
        if supported_types:
            evidence.append(Evidence(question, answer, supported_types))
        for body_type in supported_types:
            scores[body_type] += 1
        if len(supported_types) == 1:
            exclusive_counts[supported_types[0]] += 1

    ratios = {
        body_type: Fraction(scores[body_type], maximum)
        for body_type, maximum in MAX_SCORES.items()
    }
    top_ratio = max(ratios.values())
    leaders = [body_type for body_type, ratio in ratios.items() if ratio == top_ratio]

    representative_type = None
    if not evidence:
        reason = "NO_SCORING_EVIDENCE"
    elif len(leaders) > 1:
        reason = "TIE"
    elif exclusive_counts[leaders[0]] < 2:
        reason = "INSUFFICIENT_EXCLUSIVE_EVIDENCE"
    else:
        representative_type = leaders[0]
        reason = "CLASSIFIED"

    return BodyAnalysisResult(
        representative_type, reason, scores, ratios, exclusive_counts, tuple(evidence)
    )
