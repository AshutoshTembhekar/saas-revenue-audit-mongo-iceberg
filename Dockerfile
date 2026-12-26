FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# Install Python dependencies
COPY requirements.txt pyproject.toml ./
RUN pip install --upgrade pip \
    && pip install -r requirements.txt pytest

# Copy repository source
COPY scripts/ ./scripts/
COPY iceberg/ ./iceberg/
COPY audits/ ./audits/
COPY tests/ ./tests/
COPY README.md LICENSE ./

# Default command runs the revenue audit checks against the mounted warehouse
CMD ["python", "audits/run_revenue_checks.py"]