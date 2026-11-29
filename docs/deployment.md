# Deploying ECG Insight publicly

Goal: a permanent HTTPS URL any doctor can open, with no dependency on this chat
session. Two containers, one public origin.

```
browser ──▶ ecg-insight-web.fly.dev   (Next.js, port 3000)
                 │  rewrites /api/backend/* server-side
                 ▼
            ecg-insight-api.fly.dev   (FastAPI + ONNX, port 8000)
```

The browser only ever talks to the web app, so there is no CORS surface and the
API port is never exposed to the page.

## Why Fly.io

* It builds and runs our Dockerfiles straight from this workspace — no GitHub
  push, no registry, no CI needed first.
* Two small machines fit the Free plan ($5 of usage/month; card required, no
  hard cap — overage moves to Pay As You Go).
* Predictable CPU-only pricing, per-second billing, `force_https` and managed TLS
  on the `*.fly.dev` hostname, plus custom domains if wanted.

Alternatives if you prefer another vendor: Render (same Dockerfile, `RENDER_API_KEY`),
Google Cloud Run (`gcloud run deploy --source .`), DigitalOcean App Platform
(`.do/app.yaml`). Nothing in the repo is Fly-specific except the two `fly.toml`
files.

## What the two images contain

| Image | Base | Contents | Size driver |
|---|---|---|---|
| `backend/Dockerfile` | `python:3.11-slim-bookworm` | FastAPI, OpenCV headless, WFDB, pyEDFLib, PyMuPDF, ONNX Runtime, ONNX graph (the `.pt` training checkpoint is deleted) | ~1.1 GB |
| `frontend/Dockerfile` | `node:22-alpine` | Next.js standalone server + static assets | ~180 MB |

Both run as a non-root user and expose a `HEALTHCHECK` hitting `/api/health`
(backend) and `/` (frontend).

**The backend runs exactly one uvicorn worker.** Reports and share links live in
a bounded in-process TTL cache; a second worker would answer `404 Report not
found` for a report the first worker created. Do not add workers, and do not run
more than one machine, without first moving that cache to a shared store.

## What I need from you

1. A **Fly.io account** with a payment method on file (Free plan, card required).
2. A **`FLY_API_TOKEN`** so I can deploy without an interactive browser login:

   ```
   flyctl auth login            # once, on your machine
   flyctl tokens create org     # or: flyctl auth token
   ```

   Add it under **Settings → Project settings → Secrets** as `FLY_API_TOKEN`.
   Never paste it into the chat — a value saved there reaches my commands on the
   next turn, and the chat keeps no copy.
