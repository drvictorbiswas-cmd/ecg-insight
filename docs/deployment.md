# Deploying ECG Insight publicly

Goal: a permanent HTTPS URL any doctor can open.

## Why Fly.io

* Builds Dockerfiles straight from workspace.
* Two small machines fit Free plan.
* Predictable CPU-only pricing.

## What images contain

| Image | Base | Contents |
|---|---|---|
| backend | python:3.11-slim | FastAPI, ONNX |
| frontend | node:22-alpine | Next.js |

## Deploy

```bash
flyctl apps create ecg-insight-api
cd backend
flyctl deploy --remote-only --ha=false
```
