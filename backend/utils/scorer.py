"""
QualityScorer — Combines Bug, Security, and Smell scores into
a single 0-100 quality score. Weights are configurable via env vars.
"""

import os, logging

logger = logging.getLogger("scorer")

# Configurable weights (must sum to 1.0)
W_SECURITY = float(os.getenv("WEIGHT_SECURITY", 0.45))
W_BUGS     = float(os.getenv("WEIGHT_BUGS",     0.35))
W_SMELLS   = float(os.getenv("WEIGHT_SMELLS",   0.20))
THRESHOLD  = int(os.getenv("QUALITY_THRESHOLD", 70))


class QualityScorer:
    """Weighted aggregation of all model outputs into a 0-100 score."""

    def __init__(self):
        self.threshold = THRESHOLD
        logger.info(f"QualityScorer: threshold={self.threshold}, "
                    f"weights security={W_SECURITY} bugs={W_BUGS} smells={W_SMELLS}")

    def calculate_score(self, bug_result: dict, sec_result: dict, smell_result: dict) -> dict:
        """
        Args:
            bug_result:   output of BugDetector.predict()
            sec_result:   output of SecurityScanner.scan()
            smell_result: output of CodeSmellDetector.analyze()

        Returns:
            {
              "score": int 0-100,
              "blocked": bool,
              "grade": str,
              "breakdown": {security, bugs, smells},
              "summary": str
            }
        """
        # Each sub-score is 0-100 where 100 = clean
        security_sub = max(0.0, 100.0 - sec_result.get("risk_score", 0))
        bug_sub      = max(0.0, 100.0 - bug_result.get("probability", 0) * 100)
        smell_sub    = max(0.0, 100.0 - smell_result.get("smell_score", 0))

        weighted = (
            security_sub * W_SECURITY +
            bug_sub      * W_BUGS     +
            smell_sub    * W_SMELLS
        )
        score   = max(0, min(100, round(weighted)))
        blocked = score < self.threshold
        grade   = self._grade(score)

        total_issues = (
            len(bug_result.get("bugs", [])) +
            len(sec_result.get("findings", [])) +
            len(smell_result.get("smells", []))
        )

        summary = (
            f"Score {score}/100 ({grade}) — "
            f"{total_issues} issue(s) found. "
            + ("❌ Merge BLOCKED." if blocked else "✅ Merge allowed.")
        )

        logger.info(summary)

        return {
            "score":   score,
            "blocked": blocked,
            "grade":   grade,
            "breakdown": {
                "security": round(security_sub, 1),
                "bugs":     round(bug_sub, 1),
                "smells":   round(smell_sub, 1),
            },
            "total_issues": total_issues,
            "summary":  summary,
        }

    def _grade(self, score: int) -> str:
        if score >= 90: return "A"
        if score >= 80: return "B"
        if score >= 70: return "C"
        if score >= 55: return "D"
        return "F"
