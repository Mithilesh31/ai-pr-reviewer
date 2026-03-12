"""
tests/test_pipeline.py — Full pytest test suite.
Run: pytest tests/ -v --cov=backend
"""

import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

import pytest
import numpy as np
from models.bug_detector       import BugDetector, extract_features
from models.security_scanner   import SecurityScanner
from models.code_smell_detector import CodeSmellDetector
from utils.scorer              import QualityScorer
from utils.commentator         import CommentGenerator


# ── Fixtures ──────────────────────────────────────────────────────────────────

CLEAN_CODE = '''
def add_numbers(a: int, b: int) -> int:
    """Return the sum of two integers."""
    if not isinstance(a, int) or not isinstance(b, int):
        raise TypeError("Both arguments must be integers.")
    return a + b
'''

BUGGY_CODE = '''
def authenticate(user, pwd):
    q = f"SELECT * FROM users WHERE name='{user}'"
    result = db.execute(q)
    password = "admin123"
    eval(user_input)
    exec("rm -rf /")
    return result
'''

SMELLY_CODE = '''
def f(a,b,c,d,e,f,g,h,i,j):
    x = 1
    if a:
        if b:
            if c:
                if d:
                    if e:
                        return a+b+c+d+e
    print("debug")
    print("more debug")
    return 0
'''


# ── Feature extraction ────────────────────────────────────────────────────────

def test_extract_features_shape():
    feats = extract_features(CLEAN_CODE)
    assert feats.shape == (20,), "Feature vector must be length 20"

def test_extract_features_no_nan():
    feats = extract_features(BUGGY_CODE)
    assert not np.any(np.isnan(feats)), "Feature vector must not contain NaN"

def test_extract_features_empty_code():
    feats = extract_features("")
    assert feats.shape == (20,)


# ── Bug detector ──────────────────────────────────────────────────────────────

class TestBugDetector:
    def setup_method(self):
        self.bd = BugDetector()

    def test_predict_returns_expected_keys(self):
        result = self.bd.predict(CLEAN_CODE)
        assert "probability" in result
        assert "has_bug"     in result
        assert "bugs"        in result

    def test_probability_range(self):
        result = self.bd.predict(CLEAN_CODE)
        assert 0.0 <= result["probability"] <= 1.0

    def test_detects_eval(self):
        result = self.bd.predict(BUGGY_CODE)
        types = [b["type"] for b in result["bugs"]]
        assert "dangerous_eval" in types

    def test_detects_exec(self):
        result = self.bd.predict(BUGGY_CODE)
        types = [b["type"] for b in result["bugs"]]
        assert "dangerous_exec" in types

    def test_clean_code_low_bugs(self):
        result = self.bd.predict(CLEAN_CODE)
        assert len(result["bugs"]) == 0

    def test_empty_code(self):
        result = self.bd.predict("")
        assert isinstance(result, dict)

    def test_train_predict(self):
        """Train a tiny model and verify predict still works."""
        X = np.array([extract_features(CLEAN_CODE), extract_features(BUGGY_CODE)])
        y = np.array([0, 1])
        self.bd.train(X, y)
        result = self.bd.predict(BUGGY_CODE)
        assert 0.0 <= result["probability"] <= 1.0


# ── Security scanner ──────────────────────────────────────────────────────────

class TestSecurityScanner:
    def setup_method(self):
        self.ss = SecurityScanner()

    def test_scan_returns_expected_keys(self):
        result = self.ss.scan(BUGGY_CODE)
        assert "risk_score"  in result
        assert "is_risky"    in result
        assert "findings"    in result

    def test_risk_score_range(self):
        result = self.ss.scan(BUGGY_CODE)
        assert 0.0 <= result["risk_score"] <= 100.0

    def test_detects_sql_injection(self):
        code = "q = f\"SELECT * FROM users WHERE name='{user}'\"\ndb.execute(q)"
        result = self.ss.scan(code)
        types = [f["type"] for f in result["findings"]]
        assert "sql_injection" in types

    def test_detects_hardcoded_secret(self):
        code = 'password = "supersecret123"\napi_key = "abc456def"'
        result = self.ss.scan(code)
        types = [f["type"] for f in result["findings"]]
        assert "hardcoded_secret" in types

    def test_clean_code_low_risk(self):
        result = self.ss.scan(CLEAN_CODE)
        assert result["risk_score"] < 20

    def test_severity_values(self):
        result = self.ss.scan(BUGGY_CODE)
        valid = {"CRITICAL", "HIGH", "MEDIUM", "LOW"}
        for f in result["findings"]:
            assert f["severity"] in valid


# ── Code smell detector ───────────────────────────────────────────────────────

class TestCodeSmellDetector:
    def setup_method(self):
        self.cd = CodeSmellDetector()

    def test_analyze_returns_expected_keys(self):
        result = self.cd.analyze(SMELLY_CODE)
        assert "smell_score" in result
        assert "smells"      in result
        assert "metrics"     in result

    def test_smell_score_range(self):
        result = self.cd.analyze(SMELLY_CODE)
        assert 0.0 <= result["smell_score"] <= 100.0

    def test_detects_too_many_params(self):
        result = self.cd.analyze(SMELLY_CODE)
        types = [s["type"] for s in result["smells"]]
        assert "too_many_params" in types

    def test_detects_deep_nesting(self):
        result = self.cd.analyze(SMELLY_CODE)
        types = [s["type"] for s in result["smells"]]
        assert "deep_nesting" in types

    def test_clean_code_low_smells(self):
        result = self.cd.analyze(CLEAN_CODE)
        assert result["smell_score"] < 30

    def test_syntax_error_handled(self):
        result = self.cd.analyze("def broken(:\n    pass")
        assert isinstance(result, dict)
        types = [s["type"] for s in result["smells"]]
        assert "syntax_error" in types


# ── Scorer ────────────────────────────────────────────────────────────────────

class TestQualityScorer:
    def setup_method(self):
        self.scorer = QualityScorer()
        self.bd = BugDetector()
        self.ss = SecurityScanner()
        self.cd = CodeSmellDetector()

    def test_score_range(self):
        br = self.bd.predict(CLEAN_CODE)
        sr = self.ss.scan(CLEAN_CODE)
        cr = self.cd.analyze(CLEAN_CODE)
        result = self.scorer.calculate_score(br, sr, cr)
        assert 0 <= result["score"] <= 100

    def test_clean_code_passes(self):
        br = self.bd.predict(CLEAN_CODE)
        sr = self.ss.scan(CLEAN_CODE)
        cr = self.cd.analyze(CLEAN_CODE)
        result = self.scorer.calculate_score(br, sr, cr)
        assert not result["blocked"], f"Clean code should not be blocked, got score={result['score']}"

    def test_buggy_code_may_block(self):
        br = self.bd.predict(BUGGY_CODE)
        sr = self.ss.scan(BUGGY_CODE)
        cr = self.cd.analyze(BUGGY_CODE)
        result = self.scorer.calculate_score(br, sr, cr)
        # Buggy code with SQL injection + eval + hardcoded secrets should be blocked
        assert result["blocked"], f"Buggy code should be blocked, got score={result['score']}"

    def test_grade_values(self):
        br = self.bd.predict(CLEAN_CODE)
        sr = self.ss.scan(CLEAN_CODE)
        cr = self.cd.analyze(CLEAN_CODE)
        result = self.scorer.calculate_score(br, sr, cr)
        assert result["grade"] in {"A", "B", "C", "D", "F"}

    def test_breakdown_present(self):
        br = self.bd.predict(CLEAN_CODE)
        sr = self.ss.scan(CLEAN_CODE)
        cr = self.cd.analyze(CLEAN_CODE)
        result = self.scorer.calculate_score(br, sr, cr)
        assert "security" in result["breakdown"]
        assert "bugs"     in result["breakdown"]
        assert "smells"   in result["breakdown"]


# ── Comment generator ─────────────────────────────────────────────────────────

class TestCommentGenerator:
    def setup_method(self):
        self.cg = CommentGenerator()
        bd = BugDetector()
        ss = SecurityScanner()
        cd = CodeSmellDetector()
        sc = QualityScorer()
        self.br = bd.predict(BUGGY_CODE)
        self.sr = ss.scan(BUGGY_CODE)
        self.cr = cd.analyze(BUGGY_CODE)
        self.score_r = sc.calculate_score(self.br, self.sr, self.cr)

    def test_comment_is_string(self):
        comment = self.cg.format_comment(self.score_r, self.br, self.sr, self.cr)
        assert isinstance(comment, str)
        assert len(comment) > 100

    def test_comment_contains_score(self):
        comment = self.cg.format_comment(self.score_r, self.br, self.sr, self.cr)
        assert str(self.score_r["score"]) in comment

    def test_comment_contains_grade(self):
        comment = self.cg.format_comment(self.score_r, self.br, self.sr, self.cr)
        assert self.score_r["grade"] in comment

    def test_blocked_comment_mentions_blocked(self):
        comment = self.cg.format_comment(self.score_r, self.br, self.sr, self.cr)
        if self.score_r["blocked"]:
            assert "BLOCKED" in comment.upper()


# ── End-to-end ────────────────────────────────────────────────────────────────

class TestEndToEnd:
    def test_full_pipeline_clean_code(self):
        bd = BugDetector()
        ss = SecurityScanner()
        cd = CodeSmellDetector()
        sc = QualityScorer()
        cg = CommentGenerator()

        br = bd.predict(CLEAN_CODE)
        sr = ss.scan(CLEAN_CODE)
        cr = cd.analyze(CLEAN_CODE)
        score_r = sc.calculate_score(br, sr, cr)
        comment = cg.format_comment(score_r, br, sr, cr, "clean.py")

        assert 0 <= score_r["score"] <= 100
        assert score_r["grade"] in {"A","B","C","D","F"}
        assert isinstance(comment, str)

    def test_full_pipeline_buggy_code(self):
        bd = BugDetector()
        ss = SecurityScanner()
        cd = CodeSmellDetector()
        sc = QualityScorer()
        cg = CommentGenerator()

        br = bd.predict(BUGGY_CODE)
        sr = ss.scan(BUGGY_CODE)
        cr = cd.analyze(BUGGY_CODE)
        score_r = sc.calculate_score(br, sr, cr)
        comment = cg.format_comment(score_r, br, sr, cr, "buggy.py")

        assert score_r["score"] < 70
        assert score_r["blocked"] is True
        assert "BLOCKED" in comment.upper()

    def test_flask_analyze_endpoint(self):
        """Integration test against the Flask app directly."""
        import sys
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))
        from app import app
        client = app.test_client()

        resp = client.post("/analyze",
                           json={"code": BUGGY_CODE, "filename": "test.py"},
                           content_type="application/json")
        assert resp.status_code == 200
        data = resp.get_json()
        assert "score"   in data
        assert "blocked" in data
        assert "issues"  in data
        assert data["score"] < 70

    def test_flask_health_endpoint(self):
        from app import app
        client = app.test_client()
        resp = client.get("/health")
        assert resp.status_code == 200
        data = resp.get_json()
        assert data["status"] == "ok"

    def test_flask_rejects_missing_code(self):
        from app import app
        client = app.test_client()
        resp = client.post("/analyze", json={}, content_type="application/json")
        assert resp.status_code == 400
