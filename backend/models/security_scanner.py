"""
SecurityScanner — Pattern-based + ML hybrid security analysis.
Detects OWASP Top-10 style vulnerabilities in Python code snippets.
"""

import os, re, logging, joblib
import numpy as np
from sklearn.ensemble import GradientBoostingClassifier
from sklearn.preprocessing import StandardScaler
from models.bug_detector import extract_features   # reuse feature extractor

logger = logging.getLogger("security_scanner")
MODEL_PATH  = os.path.join(os.path.dirname(__file__), "saved", "sec_model.pkl")
SCALER_PATH = os.path.join(os.path.dirname(__file__), "saved", "sec_scaler.pkl")

# Each rule: (regex, finding_type, severity, suggestion)
SECURITY_RULES = [
    # Injection
    (r"f['\"].*SELECT.*\{",                    "sql_injection",        "CRITICAL",
     "Use parameterized queries: db.execute(sql, (param,))"),
    (r"(execute|query)\s*\(\s*f['\"]",         "sql_injection",        "CRITICAL",
     "Never interpolate user data into SQL strings."),
    (r"(execute|query)\s*\(\s*['\"].*%.*%",    "sql_injection",        "CRITICAL",
     "Use ? or %s placeholders with a separate params tuple."),

    # Hardcoded secrets
    (r"(?i)(password|passwd|pwd|secret|api_key|token)\s*=\s*['\"][^'\"]{4,}['\"]",
     "hardcoded_secret", "CRITICAL",
     "Use os.getenv('SECRET') or a secrets manager — never hardcode credentials."),
    (r"(?i)(aws_access|aws_secret|private_key)\s*=\s*['\"][^'\"]{8,}['\"]",
     "hardcoded_aws_key", "CRITICAL",
     "Rotate this key immediately and store in environment variables."),

    # Command injection
    (r"\bos\.system\s*\(",                     "command_injection",    "HIGH",
     "Use subprocess.run([...], shell=False) instead of os.system()."),
    (r"\bsubprocess\.(call|run|Popen).*shell\s*=\s*True",
     "shell_injection",  "HIGH",
     "Never use shell=True with untrusted input; pass a list instead."),

    # Dangerous functions
    (r"\beval\s*\(",                           "dangerous_eval",       "CRITICAL",
     "eval() on user input leads to Remote Code Execution."),
    (r"\bpickle\.loads?\s*\(",                 "insecure_deserialize", "HIGH",
     "pickle.load on untrusted data allows RCE; use json instead."),
    (r"\byaml\.load\s*\([^,)]*\)",             "insecure_yaml",        "HIGH",
     "Use yaml.safe_load() — yaml.load() can execute arbitrary Python."),

    # Path traversal
    (r"open\s*\(\s*.*\+.*['\"]",              "path_traversal",       "MEDIUM",
     "Validate and sanitize file paths; use pathlib.Path.resolve()."),

    # XSS (in web templates rendered server-side)
    (r"render_template_string\s*\(.*\+",       "xss_risk",             "HIGH",
     "Never concatenate user input into render_template_string()."),
    (r"Markup\s*\(",                            "xss_markup",           "MEDIUM",
     "Only use flask.Markup on trusted, already-escaped content."),

    # Weak crypto
    (r"\bhashlib\.md5\s*\(",                   "weak_hash_md5",        "MEDIUM",
     "MD5 is broken for security — use hashlib.sha256() or bcrypt."),
    (r"\bhashlib\.sha1\s*\(",                  "weak_hash_sha1",       "MEDIUM",
     "SHA-1 is deprecated — use SHA-256 or stronger."),

    # Debug / info leak
    (r"app\.run\s*\(.*debug\s*=\s*True",       "debug_mode_on",        "MEDIUM",
     "Never run Flask with debug=True in production."),
    (r"FLASK_DEBUG\s*=\s*1",                   "debug_env_on",         "MEDIUM",
     "Disable FLASK_DEBUG in production environments."),
]

SEVERITY_SCORE = {"CRITICAL": 40, "HIGH": 25, "MEDIUM": 12, "LOW": 5}


class SecurityScanner:
    """Hybrid security scanner: fast regex rules + ML for unknown patterns."""

    def __init__(self):
        self.model  = None
        self.scaler = StandardScaler()
        self._load_or_init()

    def _load_or_init(self):
        if os.path.exists(MODEL_PATH) and os.path.exists(SCALER_PATH):
            try:
                self.model  = joblib.load(MODEL_PATH)
                self.scaler = joblib.load(SCALER_PATH)
                logger.info("SecurityScanner: loaded trained model.")
                return
            except Exception as e:
                logger.warning(f"SecurityScanner load failed: {e}")
        logger.warning("SecurityScanner: using rule-based mode only.")

    def train(self, X: np.ndarray, y: np.ndarray):
        self.scaler = StandardScaler()
        X_s = self.scaler.fit_transform(X)
        self.model = GradientBoostingClassifier(
            n_estimators=150, max_depth=5,
            learning_rate=0.1, random_state=42
        )
        self.model.fit(X_s, y)
        os.makedirs(os.path.dirname(MODEL_PATH), exist_ok=True)
        joblib.dump(self.model,  MODEL_PATH)
        joblib.dump(self.scaler, SCALER_PATH)
        logger.info("SecurityScanner: trained and saved.")

    def scan(self, code: str) -> dict:
        """
        Returns:
          {
            "risk_score": float 0-100,
            "is_risky": bool,
            "findings": [{"type", "severity", "suggestion", "line"}]
          }
        """
        findings = self._rule_scan(code)
        rule_penalty = sum(SEVERITY_SCORE.get(f["severity"], 0) for f in findings)

        ml_prob = 0.0
        if self.model is not None:
            try:
                feats = extract_features(code)
                ml_prob = float(self.model.predict_proba(
                    self.scaler.transform([feats]))[0][1])
            except Exception as e:
                logger.error(f"SecurityScanner ML error: {e}")

        # Combine rule penalty (0-100) with ML probability
        risk_score = min(100.0, rule_penalty * 0.7 + ml_prob * 30)
        return {
            "risk_score": round(risk_score, 1),
            "is_risky":   risk_score > 20,
            "findings":   findings,
        }

    def _rule_scan(self, code: str) -> list:
        findings = []
        lines = code.splitlines()
        seen = set()
        for i, line in enumerate(lines, 1):
            for pattern, ftype, severity, suggestion in SECURITY_RULES:
                if ftype not in seen and re.search(pattern, line):
                    findings.append({
                        "type":       ftype,
                        "severity":   severity,
                        "suggestion": suggestion,
                        "line":       i,
                    })
                    seen.add(ftype)  # one finding per type to avoid spam
        return findings
