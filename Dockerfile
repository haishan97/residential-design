FROM python:3.11-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    DESIGN_DATABASE_PATH=/data/residential-design.db \
    DESIGN_USER_ASSET_PATH=/data/user_assets.json \
    DESIGN_UPDATE_MANIFEST_PATH=/app/dist/update_manifest.json

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends libjpeg62-turbo zlib1g \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-cache-dir .

RUN useradd --create-home --uid 10001 app \
    && mkdir -p /data /app/dist \
    && chown -R app:app /data /app/dist

COPY --chown=app:app docs ./docs
COPY --chown=app:app scripts ./scripts

USER app

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3)"

CMD ["uvicorn", "residential_design.api:app", "--host", "0.0.0.0", "--port", "8000"]
