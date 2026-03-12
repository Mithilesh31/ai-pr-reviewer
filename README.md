# ⬡ AI PR Reviewer
### Intelligent Code Quality Gate for CI/CD Pipelines
> B.Tech CSE (AI) — 6th Semester Project

![Python](https://img.shields.io/badge/Python-3.11-blue?style=flat-square)
![Flask](https://img.shields.io/badge/Flask-3.0-green?style=flat-square)
![scikit-learn](https://img.shields.io/badge/scikit--learn-1.3-orange?style=flat-square)
![Docker](https://img.shields.io/badge/Docker-ready-blue?style=flat-square)

---

## What It Does

When a Pull Request is opened on GitHub:

1. **GitHub sends a webhook** → your Flask API
2. **AI analyses the changed files** for bugs, security vulnerabilities, and code smells
3. **Calculates a quality score** (0–100) using a weighted ensemble of 3 models
4. **Posts a detailed comment** on the PR with findings, line numbers, and fix suggestions
5. **Blocks the merge** if score < 70 by setting a failed commit status

---

## Architecture

```
GitHub PR ──webhook──▶ Flask API (port 5000)
                            │
              ┌─────────────┼──────────────┐
              ▼             ▼              ▼
        BugDetector   SecurityScanner  SmellDetector
        RandomForest  GradientBoosting  AST Rules
        (20 features) (17 OWASP rules)  (8 checks)
              │             │              │
              └─────────────┼──────────────┘
                            ▼
                      QualityScorer
                    (weighted 35/45/20)
                            │
                 ┌──────────┴──────────┐
                 ▼                     ▼
          PR Comment             Commit Status
         (Markdown)          (success/failure)
                 
Dashboard (port 5001) ◀── /metrics endpoint
```

---

## Quick Start (Docker — Recommended)

### 1. Clone and configure
```bash
git clone https://github.com/YOUR_USERNAME/ai-pr-reviewer.git
cd ai-pr-reviewer
cp .env.example .env
# Edit .env — add your GITHUB_TOKEN
```

### 2. Start everything
```bash
docker-compose up --build
```
This automatically:
- Builds the backend image
- Trains ML models on synthetic data (takes ~30 seconds)
- Starts the API on port 5000
- Starts the dashboard on port 5001

### 3. Open the dashboard
```
http://localhost:5001/dashboard
```

### 4. Test the API
```bash
# Test with good code (should PASS)
curl -X POST http://localhost:5000/analyze \
  -H "Content-Type: application/json" \
  -d '{
    "code": "def add(a, b):\n    \"\"\"Return sum.\"\"\"\n    return a + b",
    "filename": "math.py"
  }'

# Test with bad code (should BLOCK)
curl -X POST http://localhost:5000/analyze \
  -H "Content-Type: application/json" \
  -d '{
    "code": "def login():\n    password = \"admin123\"\n    eval(user_input)",
    "filename": "auth.py"
  }'
# Expected: {"score": 15, "blocked": true, "issues": ["hardcoded_secret","dangerous_eval"]}
```

---

## Local Setup (Without Docker)

```bash
# 1. Create virtual environment
cd backend
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate

# 2. Install dependencies
pip install -r requirements.txt

# 3. Configure environment
cp ../.env.example ../.env
# Edit .env with your values

# 4. Train models
python -m utils.trainer

# 5. Start backend
python app.py
# API runs on http://localhost:5000

# 6. In a new terminal — start dashboard
cd ../frontend
pip install flask flask-cors requests python-dotenv
python dashboard.py
# Dashboard runs on http://localhost:5001/dashboard
```

---

## GitHub Webhook Setup

### Step 1 — Expose your local server
```bash
# Install ngrok: https://ngrok.com/download
ngrok http 5000
# Copy the HTTPS URL: e.g. https://abc123.ngrok.io
```

### Step 2 — Configure webhook on GitHub
1. Go to your repo → Settings → Webhooks → Add webhook
2. **Payload URL:** `https://abc123.ngrok.io/webhook`
3. **Content type:** `application/json`
4. **Secret:** same value as `WEBHOOK_SECRET` in your `.env`
5. **Events:** Select "Pull requests"
6. Click "Add webhook"

### Step 3 — Open a PR and watch it work!
Create a branch, make some changes, open a PR — the bot will comment automatically.

---

## GitHub Actions (CI/CD Integration)

The `.github/workflows/ai-review.yml` file is already included.

**Setup:**
1. Push this repo to GitHub
2. Go to Settings → Secrets → Actions
3. Add secret: `GITHUB_TOKEN` (your personal access token)
4. Open any PR — the action runs automatically

The action:
- Installs dependencies
- Trains models
- Analyses all changed `.py` files
- Posts a review comment
- **Fails the CI check** if score < 70 (blocks merge via branch protection)

---

## Running Tests

```bash
cd backend
pytest ../tests/test_pipeline.py -v

# With coverage report
pytest ../tests/test_pipeline.py -v --cov=. --cov-report=html
open htmlcov/index.html
```

Expected output:
```
tests/test_pipeline.py::test_extract_features_shape       PASSED
tests/test_pipeline.py::TestBugDetector::test_detects_eval PASSED
tests/test_pipeline.py::TestSecurityScanner::test_detects_sql_injection PASSED
...
25 passed in 4.2s
```

---

## API Documentation

### `GET /health`
Returns system status and model states.
```json
{
  "status": "ok",
  "timestamp": "2024-01-15T10:30:00",
  "models": {
    "bug_detector": "trained",
    "sec_scanner": "trained"
  }
}
```

### `POST /analyze`
Analyse a code snippet directly.

**Request:**
```json
{
  "code": "def example():\n    password = 'admin'\n    eval(x)",
  "filename": "auth.py"
}
```

**Response:**
```json
{
  "score": 18,
  "grade": "F",
  "blocked": true,
  "summary": "Score 18/100 (F) — 3 issue(s). ❌ Merge BLOCKED.",
  "breakdown": { "security": 20.0, "bugs": 5.0, "smells": 60.0 },
  "issues": ["hardcoded_secret", "dangerous_eval"],
  "security": [{"type": "hardcoded_secret", "severity": "CRITICAL", ...}],
  "bugs":     [{"type": "dangerous_eval", "line": 3, ...}],
  "smells":   [...],
  "metrics":  {"total_lines": 3, "function_count": 1, ...},
  "comment_md": "## 🤖 AI PR Review — ❌ MERGE BLOCKED\n..."
}
```

### `POST /webhook`
GitHub webhook endpoint. Signature-verified.

### `GET /metrics`
Dashboard metrics (PRs analyzed, scores, history).

---

## Project Structure

```
ai-pr-reviewer/
├── backend/
│   ├── app.py                      # Main Flask API
│   ├── requirements.txt
│   ├── models/
│   │   ├── bug_detector.py         # RandomForest — 20 AST features
│   │   ├── security_scanner.py     # GradientBoosting + OWASP rules
│   │   ├── code_smell_detector.py  # AST traversal rules
│   │   └── saved/                  # Trained .pkl files (gitignored)
│   ├── utils/
│   │   ├── scorer.py               # Weighted score aggregator
│   │   ├── commentator.py          # Markdown comment formatter
│   │   ├── github_client.py        # PyGithub wrapper
│   │   └── trainer.py              # Synthetic data + model training
│   └── data/
│       └── training_data.json      # 2000 generated samples
├── frontend/
│   ├── dashboard.py                # Flask dashboard app
│   ├── templates/index.html        # Dark theme dashboard UI
│   └── static/style.css            # Circuit Noir CSS
├── tests/
│   └── test_pipeline.py            # 25 pytest tests
├── .github/workflows/
│   └── ai-review.yml               # GitHub Actions CI gate
├── Dockerfile
├── docker-compose.yml
├── .env.example
├── .gitignore
└── README.md
```

---

## Viva / Presentation Tips

**Likely questions and answers:**

**Q: Why RandomForest and not a transformer?**
> Transformers need GPU and large datasets. Our features are structural (AST-based), not semantic — RandomForest achieves 85%+ accuracy on our feature set while running in <50ms on CPU.

**Q: How is the "AI" part real and not just regex?**
> We extract 20 numerical features from the AST (cyclomatic complexity, nesting depth, param count, etc.) and train a supervised model on labeled examples. The ML model generalises to unseen patterns the regex can't catch.

**Q: What if someone bypasses the quality gate?**
> GitHub branch protection rules can be configured to require the `AI PR Reviewer` status check, making it impossible to merge without a passing score.

**Q: How is this different from pylint/flake8?**
> Linters check style rules. Our system predicts bug probability and security risk using trained ML models, provides context-aware suggestions, integrates directly into the PR workflow, and enforces a quantitative merge gate.

---

## Tech Stack

| Component | Technology |
|-----------|-----------|
| API | Flask 3.0 + Gunicorn |
| ML | scikit-learn (RandomForest, GradientBoosting) |
| GitHub Integration | PyGithub |
| Dashboard | Flask + Plotly.js |
| CI/CD | GitHub Actions |
| Containerisation | Docker + Docker Compose |
| Testing | pytest + pytest-cov |

---

*Built for B.Tech CSE (AI) — 6th Semester CI/CD Project*
