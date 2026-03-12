# ── Stage 1: builder ──────────────────────────────────────────────────────────
FROM python:3.11-slim AS builder

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt

# ── Stage 2: runtime ──────────────────────────────────────────────────────────
FROM python:3.11-slim

WORKDIR /app

# Copy installed packages from builder
COPY --from=builder /install /usr/local

# Copy application code
COPY . .

# Create necessary directories
RUN mkdir -p logs models/saved data

# Non-root user for security
RUN useradd -m appuser && chown -R appuser:appuser /app
USER appuser

EXPOSE 5000

# Health check
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s \
  CMD python -c "import requests; requests.get('http://localhost:5000/health')" || exit 1

# Train models on startup if not already trained, then launch
CMD ["sh", "-c", \
  "python -m utils.trainer 2>/dev/null || true && \
   gunicorn app:app --bind 0.0.0.0:5000 --workers 2 --timeout 60 --log-level info"]
