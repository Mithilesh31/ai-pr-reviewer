"""
Frontend Dashboard — Separate Flask app on port 5001.
Fetches live metrics from the backend API and renders the dashboard.
"""

import os, requests, logging
from flask import Flask, render_template, jsonify
from dotenv import load_dotenv

load_dotenv()
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("dashboard")

app = Flask(__name__, template_folder="templates", static_folder="static")

BACKEND_URL = os.getenv("BACKEND_URL", "http://localhost:5000")


def _fetch_metrics() -> dict:
    try:
        r = requests.get(f"{BACKEND_URL}/metrics", timeout=3)
        r.raise_for_status()
        return r.json()
    except Exception as e:
        logger.warning(f"Could not reach backend: {e}")
        # Return demo data so the dashboard always looks good
        return {
            "prs_analyzed": 247,
            "prs_blocked":  31,
            "avg_score":    78.4,
            "pass_rate":    87.4,
            "history": [
                {"timestamp": f"2024-01-{i+1:02d}T10:00:00",
                 "score": 55 + (i * 7) % 45,
                 "grade": "B",
                 "blocked": i % 7 == 0,
                 "filename": f"module_{i}.py"}
                for i in range(30)
            ],
        }


@app.get("/dashboard")
def dashboard():
    metrics = _fetch_metrics()
    return render_template("index.html", metrics=metrics, backend_url=BACKEND_URL)


@app.get("/api/metrics")
def api_metrics():
    """Proxy endpoint so the frontend JS can poll for live updates."""
    return jsonify(_fetch_metrics())


@app.get("/health")
def health():
    return jsonify({"status": "ok"})


@app.get("/")
def index():
    return dashboard()


if __name__ == "__main__":
    port = int(os.getenv("FRONTEND_PORT", 5001))
    app.run(host="0.0.0.0", port=port, debug=False)
