FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    HF_HOME=/home/arogya/.cache/huggingface

# Tesseract (English + Tamil) for scanned documents and images; poppler for
# pdf2image. Both are free and local.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        tesseract-ocr \
        tesseract-ocr-eng \
        tesseract-ocr-tam \
        poppler-utils \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY pyproject.toml ./
COPY app ./app
COPY data ./data
COPY scripts ./scripts

RUN pip install --no-cache-dir .

RUN useradd --create-home --shell /bin/bash arogya \
    && mkdir -p "$HF_HOME" \
    && chown -R arogya:arogya /app /home/arogya
USER arogya

# Pre-download the local e5 embedding model so the container works offline.
RUN python -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('intfloat/multilingual-e5-small')"

EXPOSE 8001

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8001"]
