"""
CommentGenerator — Formats all findings into a professional
GitHub PR markdown comment with emojis, tables, and suggestions.
"""

from datetime import datetime


GRADE_EMOJI = {"A": "🏆", "B": "✅", "C": "⚠️", "D": "🔴", "F": "💀"}
SEV_EMOJI   = {"CRITICAL": "🚨", "HIGH": "🔴", "MEDIUM": "🟡", "LOW": "🔵"}


class CommentGenerator:

    def format_comment(
        self,
        score_result:  dict,
        bug_result:    dict,
        sec_result:    dict,
        smell_result:  dict,
        filename:      str = "code",
    ) -> str:
        """Produces a full GitHub markdown comment string."""

        score   = score_result["score"]
        blocked = score_result["blocked"]
        grade   = score_result["grade"]
        bd      = score_result["breakdown"]
        ts      = datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")

        lines = []

        # ── Header ────────────────────────────────────────────────────────────
        status_line = (
            "## 🤖 AI PR Review — ❌ MERGE BLOCKED"
            if blocked else
            "## 🤖 AI PR Review — ✅ Approved"
        )
        lines.append(status_line)
        lines.append(f"> Analysed `{filename}` · {ts}\n")

        # ── Score card ────────────────────────────────────────────────────────
        bar = self._score_bar(score)
        lines.append(f"### {GRADE_EMOJI.get(grade, '')} Quality Score: **{score}/100** (Grade {grade})")
        lines.append(f"`{bar}` {score}%\n")
        lines.append(f"| Dimension | Score |")
        lines.append(f"|-----------|-------|")
        lines.append(f"| 🔐 Security | {bd['security']:.0f}/100 |")
        lines.append(f"| 🐛 Bug Risk | {bd['bugs']:.0f}/100 |")
        lines.append(f"| 🧹 Code Quality | {bd['smells']:.0f}/100 |")
        lines.append("")

        if blocked:
            lines.append(f"> **⛔ This PR cannot be merged** — score {score} is below the required threshold of 70.")
            lines.append("> Fix the CRITICAL and HIGH issues below, then push again.\n")

        # ── Security findings ─────────────────────────────────────────────────
        sec_findings = sec_result.get("findings", [])
        if sec_findings:
            lines.append("### 🔐 Security Issues")
            lines.append("| Severity | Type | Line | Suggestion |")
            lines.append("|----------|------|------|------------|")
            for f in sec_findings:
                e = SEV_EMOJI.get(f["severity"], "")
                ln = f.get("line", "—")
                lines.append(f"| {e} {f['severity']} | `{f['type']}` | {ln} | {f['suggestion']} |")
            lines.append("")

        # ── Bug findings ──────────────────────────────────────────────────────
        bugs = bug_result.get("bugs", [])
        if bugs:
            lines.append(f"### 🐛 Potential Bugs  _(ML confidence: {bug_result['probability']*100:.0f}%)_")
            for b in bugs:
                ln = f"line {b['line']}" if b.get("line") else "—"
                lines.append(f"- **`{b['type']}`** ({ln}): {b['description']}")
            lines.append("")

        # ── Code smells ───────────────────────────────────────────────────────
        smells = smell_result.get("smells", [])
        if smells:
            lines.append("### 🧹 Code Smells")
            # Show top 8 to keep comment concise
            for s in smells[:8]:
                e = SEV_EMOJI.get(s.get("severity", "LOW"), "🔵")
                ln = f"line {s['line']}" if s.get("line") else "—"
                lines.append(f"- {e} **`{s['type']}`** ({ln}): {s['description']}")
            if len(smells) > 8:
                lines.append(f"- _…and {len(smells)-8} more smell(s)._")
            lines.append("")

        # ── Metrics ───────────────────────────────────────────────────────────
        metrics = smell_result.get("metrics", {})
        if metrics:
            lines.append("### 📊 Code Metrics")
            lines.append("| Metric | Value |")
            lines.append("|--------|-------|")
            for k, v in metrics.items():
                lines.append(f"| {k.replace('_', ' ').title()} | {v} |")
            lines.append("")

        # ── Footer ────────────────────────────────────────────────────────────
        lines.append("---")
        lines.append("_Powered by AI PR Reviewer · BTech CSE(AI) Final Year Project_")

        return "\n".join(lines)

    def _score_bar(self, score: int, width: int = 20) -> str:
        filled = round(score / 100 * width)
        return "█" * filled + "░" * (width - filled)
