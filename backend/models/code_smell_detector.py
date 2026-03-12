"""
CodeSmellDetector — AST-based structural analysis.
Detects: long functions, too many params, deep nesting,
         duplicate logic blocks, bad naming, missing docstrings.
"""

import ast, re, logging
from collections import Counter

logger = logging.getLogger("smell_detector")

SMELL_WEIGHTS = {
    "long_function":      8,
    "too_many_params":    7,
    "deep_nesting":       6,
    "missing_docstring":  4,
    "single_char_var":    3,
    "magic_number":       3,
    "duplicate_block":    5,
    "god_class":          9,
    "long_line":          2,
}


class CodeSmellDetector:
    """
    Detects code smells using AST traversal and regex heuristics.
    No ML needed here — rules are precise enough.
    """

    def analyze(self, code: str) -> dict:
        """
        Returns:
          {
            "smell_score": float 0-100  (higher = more smells),
            "smells": [{"type", "description", "line", "severity"}],
            "metrics": {complexity, max_func_lines, avg_func_lines, ...}
          }
        """
        smells = []
        metrics = {}

        # --- AST analysis ---
        try:
            tree = ast.parse(code)
            smells += self._check_functions(tree, code)
            smells += self._check_classes(tree)
            metrics.update(self._compute_metrics(tree, code))
        except SyntaxError as e:
            smells.append({
                "type": "syntax_error",
                "description": f"Code has a syntax error: {e}",
                "line": getattr(e, "lineno", None),
                "severity": "CRITICAL",
            })

        # --- Regex analysis (works even on non-parseable snippets) ---
        smells += self._check_lines(code)
        smells += self._check_duplicates(code)

        # Compute smell score
        total_weight = sum(
            SMELL_WEIGHTS.get(s["type"], 3) for s in smells
        )
        smell_score = min(100.0, total_weight * 2.5)

        return {
            "smell_score": round(smell_score, 1),
            "smells":      smells,
            "metrics":     metrics,
        }

    # ── AST checks ────────────────────────────────────────────────────────────

    def _check_functions(self, tree: ast.AST, code: str) -> list:
        smells = []
        lines = code.splitlines()

        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue

            start = node.lineno
            end   = getattr(node, "end_lineno", start)
            length = end - start + 1
            name   = node.name

            # Long function
            if length > 40:
                smells.append({
                    "type":        "long_function",
                    "description": f"Function '{name}' is {length} lines — split into smaller functions (max 40).",
                    "line":        start,
                    "severity":    "MEDIUM",
                })

            # Too many parameters
            n_params = len(node.args.args)
            if n_params > 5:
                smells.append({
                    "type":        "too_many_params",
                    "description": f"Function '{name}' has {n_params} params — use a config object or dataclass.",
                    "line":        start,
                    "severity":    "MEDIUM",
                })

            # Missing docstring
            if not (node.body and isinstance(node.body[0], ast.Expr)
                    and isinstance(node.body[0].value, ast.Constant)
                    and isinstance(node.body[0].value.value, str)):
                smells.append({
                    "type":        "missing_docstring",
                    "description": f"Function '{name}' has no docstring.",
                    "line":        start,
                    "severity":    "LOW",
                })

            # Deep nesting (look at indentation of body lines)
            body_lines = lines[start:end]
            max_indent = max(
                (len(l) - len(l.lstrip()) for l in body_lines if l.strip()), default=0
            )
            if max_indent // 4 > 3:
                smells.append({
                    "type":        "deep_nesting",
                    "description": f"Function '{name}' has nesting depth {max_indent//4} — flatten with early returns.",
                    "line":        start,
                    "severity":    "MEDIUM",
                })

        return smells

    def _check_classes(self, tree: ast.AST) -> list:
        smells = []
        for node in ast.walk(tree):
            if not isinstance(node, ast.ClassDef):
                continue
            methods = [n for n in ast.walk(node)
                       if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
            if len(methods) > 15:
                smells.append({
                    "type":        "god_class",
                    "description": f"Class '{node.name}' has {len(methods)} methods — violates Single Responsibility.",
                    "line":        node.lineno,
                    "severity":    "HIGH",
                })
        return smells

    def _compute_metrics(self, tree: ast.AST, code: str) -> dict:
        func_lengths = []
        complexities = []

        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                end = getattr(node, "end_lineno", node.lineno)
                func_lengths.append(end - node.lineno + 1)
                # Cyclomatic complexity proxy
                cc = 1 + sum(
                    1 for n in ast.walk(node)
                    if isinstance(n, (ast.If, ast.For, ast.While,
                                      ast.ExceptHandler, ast.With,
                                      ast.BoolOp))
                )
                complexities.append(cc)

        lines = code.splitlines()
        return {
            "total_lines":     len(lines),
            "function_count":  len(func_lengths),
            "max_func_lines":  max(func_lengths, default=0),
            "avg_func_lines":  round(sum(func_lengths)/len(func_lengths), 1) if func_lengths else 0,
            "avg_complexity":  round(sum(complexities)/len(complexities), 1) if complexities else 0,
            "max_complexity":  max(complexities, default=0),
        }

    # ── Regex / line checks ───────────────────────────────────────────────────

    def _check_lines(self, code: str) -> list:
        smells = []
        for i, line in enumerate(code.splitlines(), 1):
            # Long line
            if len(line) > 100:
                smells.append({
                    "type":        "long_line",
                    "description": f"Line {i} is {len(line)} chars — keep under 100 (PEP 8).",
                    "line":        i,
                    "severity":    "LOW",
                })
            # Magic numbers
            if re.search(r"(?<!\w)[3-9]\d{1,}(?!\w)", line) and "def " not in line:
                smells.append({
                    "type":        "magic_number",
                    "description": f"Magic number on line {i} — extract as a named constant.",
                    "line":        i,
                    "severity":    "LOW",
                })
            # Single-char variables (excluding common loop vars)
            for m in re.finditer(r"\b([a-wyzA-Z])\s*=\s*", line):
                smells.append({
                    "type":        "single_char_var",
                    "description": f"Single-char variable '{m.group(1)}' on line {i} — use a descriptive name.",
                    "line":        i,
                    "severity":    "LOW",
                })
        return smells

    def _check_duplicates(self, code: str) -> list:
        """Simple duplicate-block detector: finds repeated 3-line chunks."""
        smells = []
        lines = [l.strip() for l in code.splitlines() if l.strip()]
        if len(lines) < 6:
            return smells

        chunks = ["\n".join(lines[i:i+3]) for i in range(len(lines)-2)]
        counts = Counter(chunks)
        reported = set()
        for chunk, count in counts.items():
            if count > 1 and chunk not in reported:
                reported.add(chunk)
                smells.append({
                    "type":        "duplicate_block",
                    "description": f"This 3-line block appears {count} times — extract into a helper function.",
                    "line":        None,
                    "severity":    "MEDIUM",
                })
        return smells
