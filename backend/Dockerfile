# ECG Insight API — CPU-only container.
# Single worker on purpose: reports and share links live in a bounded in-process
# TTL cache, so two workers would answer "report not found" across requests.
FROM python:3.11-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PORT=8000

# libglib2.0-0: required by opencv-python-headless; libgomp1: OpenMP for
# onnxruntime and scikit-learn. Nothing else is needed on slim.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libglib2.0-0 libgomp1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY samples ./samples

# Only the exported ONNX graph is served; the training checkpoint is dead weight.
RUN rm -f app/models/ecg_cnn_checkpoint.pt

RUN useradd --create-home --uid 10001 ecg \
    && chown -R ecg:ecg /app
USER ecg

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=25s --retries=3 \
    CMD python -c "import os,urllib.request; urllib.request.urlopen('http://127.0.0.1:%s/api/health' % os.environ.get('PORT', '8000'), timeout=4)"

CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1 --proxy-headers --forwarded-allow-ips=*"]
