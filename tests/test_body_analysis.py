from fractions import Fraction
from unittest import TestCase

from app.services.body_analysis import analyze_body_type


class BodyAnalysisTest(TestCase):
    def test_documented_examples(self):
        cases = [
            ({"Q1": "THIN", "Q2": "SLOPED", "Q5": "THIN_FLAT"},
             (0, 3, 1), "WAVE", "CLASSIFIED"),
            ({"Q2": "LEVEL", "Q3": "PROMINENT", "Q5": "THIN_FLAT"},
             (0, 1, 3), "NATURAL", "CLASSIFIED"),
            ({"Q5": "THIN_FLAT"},
             (0, 1, 1), None, "INSUFFICIENT_EXCLUSIVE_EVIDENCE"),
            ({"Q1": "THICK", "Q3": "PROMINENT", "Q4": "BARELY_VISIBLE"},
             (2, 0, 1), None, "TIE"),
        ]
        for overrides, scores, body_type, reason in cases:
            with self.subTest(answers=overrides):
                result = analyze_body_type(self.answers(**overrides))
                self.assertEqual(tuple(result.scores.values()), scores)
                self.assertEqual(
                    tuple(result.ratios.values()),
                    tuple(Fraction(score, maximum) for score, maximum in zip(scores, (6, 6, 3))),
                )
                self.assertEqual(result.representative_type, body_type)
                self.assertEqual(result.reason, reason)

    def test_shared_evidence_does_not_count_as_exclusive(self):
        result = analyze_body_type(self.answers(Q5="THIN_FLAT"))
        self.assertEqual(result.exclusive_counts, dict.fromkeys(result.scores, 0))
        self.assertEqual(result.evidence[0].supported_types, ("WAVE", "NATURAL"))

    def test_straight(self):
        result = analyze_body_type(self.answers(Q1="THICK", Q3="BARELY_VISIBLE"))
        self.assertEqual(result.representative_type, "STRAIGHT")
        self.assertEqual(result.exclusive_counts["STRAIGHT"], 2)

    def test_unknown_and_unmapped_answers_award_no_points(self):
        for answers in (self.answers(), self.answers(Q1="MEDIUM", Q4="PROMINENT")):
            with self.subTest(answers=answers):
                result = analyze_body_type(answers)
                self.assertEqual(result.reason, "NO_SCORING_EVIDENCE")
                self.assertIsNone(result.representative_type)
                self.assertFalse(result.evidence)
                self.assertFalse(any(result.scores.values()))

    def test_invalid_input(self):
        incomplete = self.answers()
        del incomplete["Q7"]
        for answers in (incomplete, self.answers(Q8="UNKNOWN"), self.answers(Q1="LONG")):
            with self.subTest(answers=answers), self.assertRaises(ValueError):
                analyze_body_type(answers)

    @staticmethod
    def answers(**overrides):
        return dict.fromkeys(("Q1", "Q2", "Q3", "Q4", "Q5", "Q6", "Q7"), "UNKNOWN") | overrides
