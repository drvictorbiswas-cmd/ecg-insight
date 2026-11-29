# Hugging Face Spaces (Docker SDK) — one free, permanent, shareable URL for the
# whole app: the FastAPI backend and the Next.js frontend run in one container.
# Free tier: 2 vCPU / 16 GB RAM / 50 GB disk, no card required.
#
# Build context is the REPOSITORY ROOT (so backend/, frontend/, deploy/ are all
# available). Push this whole repo to a new HF Space with sdk: docker.

# ---- 1. Build the Next.js frontend (standalone) -----------------------------
FROM node:22-alpine AS fe-build
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
# The proxy target is baked into the routes manifest at build time. Inside the
# container the backend listens on 127.0.0.1:8000, so use that.
ENV ECG_API_URL=http://127.0.0.1:8000
RUN npm run build

# ---- 2. Runtime image: node + python + system libs -------------------------
FROM node:22-bookworm-slim
RUN apt-get update && apt-get install -y --no-install-recommends \
        python3 python3-pip python3-venv \
        libglib2.0-0 libgomp1 libgl1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Backend deps
COPY backend/requirements.txt /app/backend/requirements.txt
RUN pip3 install --no-cache-dir --break-system-packages -r /app/backend/requirements.txt

# Backend source (model weights ship inside the image; drop the training ckpt)
COPY backend/ /app/backend/
RUN rm -f /app/backend/app/models/ecg_cnn_checkpoint.pt

# Frontend standalone output
COPY --from=fe-build /app/frontend/.next/standalone /app/frontend/
COPY --from=fe-build /app/frontend/.next/static /app/frontend/.next/static
COPY --from=fe-build /app/frontend/public /app/frontend/public

COPY deploy/hf-space/start.sh /app/start.sh
RUN chmod +x /app/start.sh

# HF Spaces routes to app_port (see README.md front matter). Next listens there.
ENV PORT=3000
ENV HOSTNAME=0.0.0.0
ENV ECG_RATE_WINDOW_S=900
ENV ECG_RATE_MAX=300
ENV ECG_RATE_MAX_ANALYZE=60

EXPOSE 3000
CMD ["/app/start.sh"]
