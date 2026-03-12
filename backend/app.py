"""
AI PR Reviewer — Main Flask API
Endpoints:
  POST /webhook  — GitHub PR webhook handler
  POST /analyze  — Direct code analysis (for testing)
  GET  /health   — Health check
  GET  /metrics  — Dashboard metrics
"""

import os, sys, json, hmac, hashlib, logging
from datetime import datetime
from flask import Flask, request, jsonify
from flask_cors import CORS
from dotenv import load_dotenv

load_dotenv()

# ── Logging ───────────────────────────────────────────────────────────────────
os.makedirs("logs", exist_ok=True)
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler("logs/app.log", mode="a"),
    ],
)
logger = logging.getLogger("app")

# ── Imports ───────────────────────────────────────────────────────────────────
from models.bug_detector      import BugDetector
from models.security_scanner  import SecurityScanner
from models.code_smell_detector import CodeSmellDetector
from utils.scorer             import QualityScorer
from utils.commentator        import CommentGenerator

# ── Lazy-init AI pipeline ─────────────────────────────────────────────────────
bug_detector  = BugDetector()
sec_scanner   = SecurityScanner()
smell_detector = CodeSmellDetector()
scorer        = QualityScorer()
commentator   = CommentGenerator()

GITHUB_TOKEN    = os.getenv("GITHUB_TOKEN", "")
WEBHOOK_SECRET  = os.getenv("WEBHOOK_SECRET", "secret").encode()

# ── In-memory metrics store ───────────────────────────────────────────────────
# Replace with SQLite / Redis for production.
_metrics = {
    "prs_analyzed":  0,
    "prs_blocked":   0,
    "total_score":   0,
    "history":       [],   # [{timestamp, score, blocked, pr_url, filename}]
}

# ── App ───────────────────────────────────────────────────────────────────────
app = Flask(__name__)
CORS(app)


# ── Helpers ───────────────────────────────────────────────────────────────────

def _verify_signature(body: bytes, sig_header: str) -> bool:
    """Validate GitHub HMAC-SHA256 webhook signature."""
    if not sig_header or not sig_header.startswith("sha256="):
        return False
    expected = "sha256=" + hmac.new(WEBHOOK_SECRET, body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, sig_header)


def _run_pipeline(code: str, filename: str = "snippet") -> dict:
    """Core analysis pipeline — runs all models on the given code string."""
    bug_result   = bug_detector.predict(code)
    sec_result   = sec_scanner.scan(code)
    smell_result = smell_detector.analyze(code)
    score_result = scorer.calculate_score(bug_result, sec_result, smell_result)
    comment      = commentator.format_comment(
        score_result, bug_result, sec_result, smell_result, filename
    )
    return {
        "score_result":  score_result,
        "bug_result":    bug_result,
        "sec_result":    sec_result,
        "smell_result":  smell_result,
        "comment":       comment,
    }


def _record_metric(score_result: dict, pr_url: str = "", filename: str = ""):
    _metrics["prs_analyzed"] += 1
    _metrics["total_score"]  += score_result["score"]
    if score_result["blocked"]:
        _metrics["prs_blocked"] += 1
    _metrics["history"].append({
        "timestamp": datetime.utcnow().isoformat(),
        "score":     score_result["score"],
        "grade":     score_result["grade"],
        "blocked":   score_result["blocked"],
        "pr_url":    pr_url,
        "filename":  filename,
    })
    # Keep last 500 records in memory
    if len(_metrics["history"]) > 500:
        _metrics["history"] = _metrics["history"][-500:]


# ── Routes ────────────────────────────────────────────────────────────────────

@app.get("/health")
def health():
    return jsonify({
        "status":    "ok",
        "timestamp": datetime.utcnow().isoformat(),
        "models": {
            "bug_detector":  "trained" if bug_detector.model else "heuristic",
            "sec_scanner":   "trained" if sec_scanner.model  else "heuristic",
        },
    })


@app.post("/analyze")
def analyze():
    """
    Direct analysis endpoint — no GitHub token needed.
    Body: {"code": "...", "filename": "optional.py"}
    """
    try:
        body = request.get_json(force=True)
        if not body or "code" not in body:
            return jsonify({"error": "Request body must include 'code' field."}), 400

        code     = str(body["code"])
        filename = str(body.get("filename", "snippet.py"))

        if len(code) > 100_000:
            return jsonify({"error": "Code too large (max 100 KB)."}), 413

        result = _run_pipeline(code, filename)
        sr = result["score_result"]

        _record_metric(sr, filename=filename)
        logger.info(f"/analyze → score={sr['score']} blocked={sr['blocked']}")

        return jsonify({
            "score":        sr["score"],
            "grade":        sr["grade"],
            "blocked":      sr["blocked"],
            "summary":      sr["summary"],
            "breakdown":    sr["breakdown"],
            "issues":       (
                [b["type"] for b in result["bug_result"]["bugs"]] +
                [f["type"] for f in result["sec_result"]["findings"]]
            ),
            "bugs":         result["bug_result"]["bugs"],
            "security":     result["sec_result"]["findings"],
            "smells":       result["smell_result"]["smells"][:10],
            "metrics":      result["smell_result"]["metrics"],
            "comment_md":   result["comment"],
        })

    except Exception as e:
        logger.exception("/analyze error")
        return jsonify({"error": str(e)}), 500


@app.post("/webhook")
def webhook():
    """
    GitHub PR webhook handler.
    Configure in GitHub: Settings → Webhooks → Content-type: application/json
    """
    try:
        sig = request.headers.get("X-Hub-Signature-256", "")
        raw = request.get_data()

        if WEBHOOK_SECRET != b"secret" and not _verify_signature(raw, sig):
            logger.warning("Webhook: invalid signature rejected.")
            return jsonify({"error": "Invalid signature"}), 403

        event = request.headers.get("X-GitHub-Event", "")
        if event != "pull_request":
            return jsonify({"status": f"ignored event: {event}"}), 200

        payload  = request.get_json(force=True)
        action   = payload.get("action", "")
        if action not in ("opened", "synchronize", "reopened"):
            return jsonify({"status": f"ignored action: {action}"}), 200

        repo_name = payload["repository"]["full_name"]
        pr_number = payload["pull_request"]["number"]
        pr_url    = payload["pull_request"]["html_url"]

        logger.info(f"Webhook: PR #{pr_number} {action} on {repo_name}")

        # Fetch files via GitHub API
        if not GITHUB_TOKEN:
            return jsonify({"error": "GITHUB_TOKEN not configured."}), 500

        from utils.github_client import GitHubClient
        gh = GitHubClient(GITHUB_TOKEN)
        files = gh.get_pr_files(repo_name, pr_number)

        if not files:
            return jsonify({"status": "no analysable files"}), 200

        # Analyse each file and aggregate
        all_results = []
        for f in files[:10]:   # cap at 10 files per PR
            if not f["patch"]:
                continue
            result = _run_pipeline(f["patch"], f["filename"])
            all_results.append(result)

        if not all_results:
            return jsonify({"status": "no patch content"}), 200

        # Pick worst score across all files
        worst = min(all_results, key=lambda r: r["score_result"]["score"])
        sr = worst["score_result"]

        # Post comment + set commit status
        gh.post_comment(repo_name, pr_number, worst["comment"])
        gh.update_status(
            repo_name, pr_number,
            state="failure" if sr["blocked"] else "success",
            description=sr["summary"][:140],
        )

        _record_metric(sr, pr_url=pr_url, filename=files[0]["filename"])
        return jsonify({"status": "ok", "score": sr["score"], "blocked": sr["blocked"]})

    except Exception as e:
        logger.exception("/webhook error")
        return jsonify({"error": str(e)}), 500


@app.get("/metrics")
def metrics():
    """Aggregated metrics for the dashboard."""
    analyzed = _metrics["prs_analyzed"]
    avg_score = (
        round(_metrics["total_score"] / analyzed, 1)
        if analyzed else 0
    )
    pass_rate = (
        round((analyzed - _metrics["prs_blocked"]) / analyzed * 100, 1)
        if analyzed else 0
    )
    return jsonify({
        "prs_analyzed":  analyzed,
        "prs_blocked":   _metrics["prs_blocked"],
        "avg_score":     avg_score,
        "pass_rate":     pass_rate,
        "history":       _metrics["history"][-100:],  # last 100 for charts
    })


@app.get("/")
def index():
    return jsonify({"message": "AI PR Reviewer API — see /health, /analyze, /webhook, /metrics"})


# ── Entry point ───────────────────────────────────────────────────────────────
if __name__ == "__main__":
    port = int(os.getenv("PORT", 5000))
    debug = os.getenv("FLASK_ENV", "production") == "development"
    logger.info(f"Starting AI PR Reviewer API on port {port} (debug={debug})")
    app.run(host="0.0.0.0", port=port, debug=debug)
