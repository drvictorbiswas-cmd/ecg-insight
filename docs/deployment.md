# Deploying ECG Insight publicly

Goal: a permanent HTTPS URL any doctor can open, with no dependency on this chat session. Two containers, one public origin.

```
browser -> ecg-insight-web.fly.dev (Next.js, port 3000)
                 |  rewrites /api/backend/* server-side
                 v
            ecg-insight-api.fly.dev (FastAPI + ONNX, port 8000)
```

The browser only ever talks to the web app, so there is no CORS surface and the API port is never exposed to the page.

## Why Fly.io

* Builds and runs Dockerfiles straight from workspace, no GitHub push needed.
* Two small machines fit Free plan ($5/month, card required).
* Predictable CPU-only pricing, per-second billing, force_https and managed TLS.

Alternatives: Render (RENDER_API_KEY), Google Cloud Run (gcloud run deploy --source .), DigitalOcean App Platform. Nothing Fly-specific except fly.toml files.

## What images contain

| Image | Base | Contents | Size |
|---|---|---|---|
| backend/Dockerfile | python:3.11-slim-bookworm | FastAPI, OpenCV, WFDB, PyMuPDF, ONNX Runtime | ~1.1 GB |
| frontend/Dockerfile | node:22-alpine | Next.js standalone | ~180 MB |

Both run as non-root with HEALTHCHECK. Backend runs exactly one uvicorn worker. Reports and share links live in bounded in-process TTL cache. Do not add workers without moving cache to shared store.

## What I need from you

1. Fly.io account with payment method (Free plan, card required).
2. FLY_API_TOKEN: flyctl auth login, then flyctl tokens create org. Add under Settings -> Project settings -> Secrets. Never paste in chat.

Optional: custom domain + DNS records.

Nothing else required: no database, no object storage, no third-party API keys. Model weights ship in image.

## Deploy

```bash
# 0. CLI
curl -L https://fly.io/install.sh | sh
export FLY_API_TOKEN=...

# 1. API
flyctl apps create ecg-insight-api
cd backend
flyctl deploy --remote-only --ha=false
flyctl secrets set ECG_SHARE_SECRET="$(openssl rand -hex 32)" -a ecg-insight-api
flyctl secrets set ECG_ALLOWED_ORIGINS="https://ecg-insight-web.fly.dev" -a ecg-insight-api

# 2. web
flyctl apps create ecg-insight-web
cd ../frontend
flyctl deploy --remote-only --ha=false

# 3. verify
curl -fsS https://ecg-insight-api.fly.dev/api/health
curl -fsS -o /dev/null -w '%{http_code}\n' https://ecg-insight-web.fly.dev/
```

ECG_API_URL baked at build time. Next.js serialises rewrites() into routes manifest. frontend/fly.toml carries it under build.args.

## Settings in production

| Variable | App | Why |
|---|---|---|
| ECG_SHARE_SECRET | api | HMAC key for share links. Without it dev default used, links forgeable. |
| ECG_ALLOWED_ORIGINS | api | Only if API called directly instead of through web proxy. |
| ECG_RATE_MAX_ANALYZE / ECG_RATE_MAX / ECG_RATE_WINDOW_S | api | Per-client budget (60 analyses / 300 requests per 15 min). |

Both apps in sin (Singapore). Change primary_region in fly.toml.

## Cost

* API, shared-cpu-1x / 1 GB, always on: approx $6.70/mo
* Web, shared-cpu-1x / 512 MB, always on: approx $3.69/mo

Roughly $10-12/month in Singapore. Fits Free plan $5 for demo if API scaled to 512 MB.

## Operating limits

* No persistence. Deploy/crash/stop loses reports and share links. Deliberate (no PHI at rest).
* One machine only. See single-worker note.
* Uploads capped at 40 MB, processed in memory.
* Rate limits per client IP via X-Forwarded-For. Shared hospital NAT spends budget together.
* Decision support only. Public URL does not make output a diagnosis.

## Local smoke test

```bash
cd frontend && ECG_API_URL=http://127.0.0.1:8000 npm run build
PORT=3100 HOSTNAME=0.0.0.0 node .next/standalone/server.js
```
