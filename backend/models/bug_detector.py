"""
BugDetector — AST-feature-based RandomForest classifier.
Extracts 20 structural code features so the ML signal is real,
not just memorised string patterns.
"""

import os, ast, re, logging, joblib
import numpy as np
from sklearn.ensemble import RandomForestClassifier
from sklearn.preprocessing import StandardScaler

logger = logging.getLogger("bug_detector")
MODEL_PATH  = os.path.join(os.path.dirname(__file__), "saved", "bug_detector.pkl")
SCALER_PATH = os.path.join(os.path.dirname(__file__), "saved", "bug_scaler.pkl")


def extract_features(code: str) -> np.ndarray:
    """Extract 20 numeric features from a code snippet."""
    features = []
    lines = code.splitlines()
    non_empty = [l for l in lines if l.strip()]

    features.append(len(lines))                                                          # 0  total lines
    features.append(len(non_empty))                                                      # 1  non-empty lines
    features.append(np.mean([len(l) for l in non_empty]) if non_empty else 0)           # 2  avg line len
    features.append(max((len(l) for l in lines), default=0))                            # 3  max line len
    comment_lines = sum(1 for l in lines if l.strip().startswith("#"))
    features.append(comment_lines / max(len(lines), 1))                                 # 4  comment ratio
    features.append(len(re.findall(r"\bdef\s+\w+", code)))                              # 5  function defs
    features.append(len(re.findall(r"\bclass\s+\w+", code)))                            # 6  class defs
    features.append(len(re.findall(r"\btry\b", code)))                                  # 7  try blocks
    features.append(len(re.findall(r"except\s*:", code)))                               # 8  bare excepts
    features.append(len(re.findall(r"\b(eval|exec)\s*\(", code)))                       # 9  eval/exec
    features.append(len(re.findall(r"\bprint\s*\(", code)))                             # 10 debug prints
    features.append(len(re.findall(r"\bglobal\s+", code)))                              # 11 global vars
    features.append(len(re.findall(r"(?<!\w)[2-9]\d+(?!\w)", code)))                   # 12 magic numbers

    long_func = 0
    try:
        tree = ast.parse(code)
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                end = getattr(node, "end_lineno", node.lineno)
                if end - node.lineno > 30:
                    long_func += 1
    except SyntaxError:
        pass
    features.append(long_func)                                                           # 13 long functions

    cc = len(re.findall(r"\b(if|elif|for|while|and|or|except|case)\b", code))
    features.append(cc)                                                                  # 14 complexity proxy

    indents = [len(l) - len(l.lstrip()) for l in lines if l.strip()]
    features.append(max(indents, default=0) // 4)                                       # 15 max nesting

    var_names = re.findall(r"\b([a-z_][a-z0-9_]*)\s*=", code)
    features.append(np.mean([len(v) for v in var_names]) if var_names else 0)           # 16 avg var name len
    single = sum(1 for v in var_names if len(v) == 1)
    features.append(single)                                                              # 17 single-char vars
    features.append(len(re.findall(r"\breturn\b", code)))                               # 18 returns
    features.append(len(re.findall(r"\bassert\b", code)))                               # 19 asserts

    return np.array(features, dtype=float)


class BugDetector:
    """Predicts whether a code snippet likely contains bugs."""

    def __init__(self):
        self.model  = None
        self.scaler = StandardScaler()
        self._load_or_init()

    def _load_or_init(self):
        if os.path.exists(MODEL_PATH) and os.path.exists(SCALER_PATH):
            try:
                self.model  = joblib.load(MODEL_PATH)
                self.scaler = joblib.load(SCALER_PATH)
                logger.info("BugDetector: loaded trained model.")
                return
            except Exception as e:
                logger.warning(f"BugDetector load failed: {e}")
        logger.warning("BugDetector: no trained model found, using heuristics only.")

    def train(self, X: np.ndarray, y: np.ndarray):
        self.scaler = StandardScaler()
        X_s = self.scaler.fit_transform(X)
        self.model = RandomForestClassifier(
            n_estimators=200, max_depth=12,
            min_samples_leaf=2, random_state=42, n_jobs=-1
        )
        self.model.fit(X_s, y)
        os.makedirs(os.path.dirname(MODEL_PATH), exist_ok=True)
        joblib.dump(self.model,  MODEL_PATH)
        joblib.dump(self.scaler, SCALER_PATH)
        logger.info("BugDetector: trained and saved.")

    def predict(self, code: str) -> dict:
        features = extract_features(code)
        bugs = self._rule_based_bugs(code)
        if self.model is not None:
            try:
                prob = float(self.model.predict_proba(self.scaler.transform([features]))[0][1])
            except Exception as e:
                logger.error(f"BugDetector predict error: {e}")
                prob = min(1.0, len(bugs) * 0.25)
        else:
            prob = min(1.0, features[9]*0.3 + features[8]*0.15 + features[11]*0.1 + len(bugs)*0.15)
        return {"probability": round(prob, 3), "has_bug": prob > 0.45, "bugs": bugs}

    def _rule_based_bugs(self, code: str) -> list:
        bugs = []
        patterns = [
            (r"\beval\s*\(",      "dangerous_eval",       "eval() executes arbitrary code."),
            (r"\bexec\s*\(",      "dangerous_exec",       "exec() executes arbitrary code."),
            (r"except\s*:",       "bare_except",           "Bare except catches SystemExit too."),
            (r"\bglobal\s+\w+",   "global_variable",      "Global variables hinder testability."),
            (r"==\s*True\b",      "explicit_bool_compare", "Use 'if x:' not 'if x == True:'."),
            (r"==\s*None\b",      "none_compare",          "Use 'is None' not '== None'."),
            (r"\bprint\s*\(",     "debug_print",           "Remove debug prints before merging."),
        ]
        for i, line in enumerate(code.splitlines(), 1):
            for pattern, btype, desc in patterns:
                if re.search(pattern, line):
                    bugs.append({"type": btype, "description": desc, "line": i})
        return bugs
