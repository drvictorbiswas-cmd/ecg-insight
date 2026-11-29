"""FastAPI service for ECG Insight.

Privacy posture (by design, not by promise):
* uploads are processed in memory and never written to disk;
* reports live in a bounded in-memory TTL cache so the PDF and a share link can be
  produced from the same analysis — nothing is persisted across restarts;
* logs contain a report id, the source kind and timings. Never a filename, never an
  image, never a patient identifier;
* share links are HMAC-signed, expire, and can be revoked by dropping the entry.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import logging
import os
import time
import zipfile
from io import BytesIO
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response

from .pipeline.ingest import ingest
from .pipeline.pdf import build_pdf
from .pipeline.quality import assess, assess_image
from .pipeline.report import RULESET_VERSION, build, model_card

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("ecg-insight")

APP_VERSION = "0.1.0"
MAX_BYTES = 40 * 1024 * 1024
STORE_TTL_S = 6 * 3600          # enough to download the PDF / mint a share link
SHARE_TTL_S = 24 * 3600
MAX_STORE_ENTRIES = 200
SECRET = os.environ.get("ECG_SHARE_SECRET", "dev-only-secret-do-not-use-in-production").encode()

app = FastAPI(
    title="ECG Insight API",
    version=APP_VERSION,
    description="Universal ECG ingest + explainable analysis. Decision support only.",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=os.environ.get("ECG_ALLOWED_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000").split(","),
    allow_origin_regex=os.environ.get("ECG_ALLOWED_ORIGIN_REGEX", r"https://[a-z0-9-]+\.(agent37|style)\.(app|dev)|https://[a-z0-9-]+\.hf\.space"),
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)

# --- Abuse and browser-security controls ------------------------------------
# The API handles patient data, so it is not enough for the pipeline to be correct:
# it also has to be hard to hammer, safe to embed nowhere, and never cached by a
# proxy. Limits are env-tunable so a real deployment can size them.
RATE_WINDOW_S = int(os.environ.get("ECG_RATE_WINDOW_S", 15 * 60))
RATE_MAX = int(os.environ.get("ECG_RATE_MAX", 300))
RATE_MAX_ANALYZE = int(os.environ.get("ECG_RATE_MAX_ANALYZE", 60))
MAX_RATE_KEYS = 2000
_RATE: dict[str, list[float]] = {}

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "geolocation=(), microphone=(), camera=()",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
}
#: Reports and shared links carry clinical data: they must not be cached or archived.
PRIVATE_PREFIXES = ("/api/report", "/api/shared", "/api/analyze", "/api/share")

_STORE: dict[str, dict[str, Any]] = {}
_SHARES: dict[str, dict[str, Any]] = {}
STARTED_AT = time.time()


@app.middleware("http")
async def harden(request, call_next):
    """Per-client rate limit + security headers + no-store on clinical responses."""
    path = request.url.path
    if path.startswith("/api") and path not in ("/api/health", "/api/sample", "/api/model/card"):
        client = request.client.host if request.client else "unknown"
        budget = RATE_MAX_ANALYZE if path.startswith("/api/analyze") else RATE_MAX
        now = time.time()
        stamps = [t for t in _RATE.get(client, []) if now - t < RATE_WINDOW_S]
        if len(stamps) >= budget:
            _RATE[client] = stamps
            retry = max(1, int(RATE_WINDOW_S - (now - stamps[0])) + 1)
            log.info("rate limited client=%s path=%s", client, path)
            return JSONResponse(
                status_code=429,
                content={"detail": "Too many requests. Wait before retrying."},
                headers={**SECURITY_HEADERS, "Retry-After": str(retry)},
            )
        stamps.append(now)
        _RATE[client] = stamps
        if len(_RATE) > MAX_RATE_KEYS:
            _RATE.clear()

    response = await call_next(request)
    for key, value in SECURITY_HEADERS.items():
        response.headers.setdefault(key, value)
    if path.startswith(PRIVATE_PREFIXES):
        response.headers.setdefault("Cache-Control", "no-store, no-cache, must-revalidate, private")
        response.headers.setdefault("Pragma", "no-cache")
    return response


def _prune() -> None:
    now = time.time()
    for key in [k for k, v in _STORE.items() if v["exp"] < now]:
        _STORE.pop(key, None)
    for key in [k for k, v in _SHARES.items() if v["exp"] < now]:
        _SHARES.pop(key, None)
    if len(_STORE) > MAX_STORE_ENTRIES:
        for key in sorted(_STORE, key=lambda k: _STORE[k]["exp"])[: len(_STORE) - MAX_STORE_ENTRIES]:
            _STORE.pop(key, None)


def _sign(report_id: str, exp: int) -> str:
    return hmac.new(SECRET, f"{report_id}:{exp}".encode(), hashlib.sha256).hexdigest()[:32]


def _image_metrics(rec) -> dict[str, Any] | None:
    """Re-derive photo quality metrics from the preview the digitiser produced."""
    url = rec.meta.get("preview_data_url")
    if not url or "," not in url:
        return None
    try:
        raw = base64.b64decode(url.split(",", 1)[1])
        img = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
        if img is None:
            return None
        return assess_image(img)
    except (binascii.Error, ValueError):
        return None


@app.get("/api/health")
def health() -> dict[str, Any]:
    card = model_card()
    _prune()
    return {
        "status": "ok",
        "version": APP_VERSION,
        "ruleset": RULESET_VERSION,
        "model": card,
        "uptime_s": round(time.time() - STARTED_AT, 1),
        "stored_reports": len(_STORE),
        "storage": "in-memory only; nothing persisted",
    }


@app.get("/api/model/card")
def model_card_endpoint() -> dict[str, Any]:
    return model_card()


@app.post("/api/analyze")
async def analyze(file: UploadFile = File(...), context: str = Form("{}")) -> JSONResponse:
    if not file.filename:
        raise HTTPException(status_code=400, detail="No file received.")
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="The uploaded file is empty.")
    if len(content) > MAX_BYTES:
        raise HTTPException(status_code=413, detail="File exceeds 40 MB.")

    try:
        ctx = json.loads(context) if context else {}
        if not isinstance(ctx, dict):
            ctx = {}
    except json.JSONDecodeError:
        ctx = {}

    t_start = time.perf_counter()
    try:
        rec = ingest(content, file.filename)
        t_ingest = time.perf_counter() - t_start

        t = time.perf_counter()
        metrics = _image_metrics(rec)
        quality = assess(rec, metrics)
        t_quality = time.perf_counter() - t

        timings = {
            "stepLeads": t_quality + t_ingest * 0.55,
            "stepDigitise": t_ingest * 0.45,
            "stepAnalyse": 0.0,
            "stepReport": 0.0,
        }
        t = time.perf_counter()
        payload = build(rec, file.filename, quality, ctx, timings)
        t_analysis = time.perf_counter() - t
        t_total = time.perf_counter() - t_start
        timings["stepAnalyse"] = round(t_analysis * 0.75, 4)
        timings["stepReport"] = round(max(t_analysis * 0.25, t_total - t_ingest - t_analysis), 4)
        timings["total"] = round(t_total, 4)
        payload["evidence"]["timings"] = {k: round(v, 4) for k, v in timings.items()}
    except ValueError as exc:
        log.info("rejected upload kind=%s reason=%s", file.filename.rsplit(".", 1)[-1], str(exc)[:120])
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:  # pragma: no cover
        log.exception("analysis failed")
        raise HTTPException(status_code=500, detail="Analysis failed on the server. The file was not stored.") from exc

    _prune()
    _STORE[payload["id"]] = {"report": payload, "exp": time.time() + STORE_TTL_S}
    log.info(
        "analyzed id=%s kind=%s duration=%.1fs quality=%.2f findings=%d total=%.2fs",
        payload["id"], payload["source"]["kind"], payload["source"]["duration_s"],
        payload["quality"]["score"], len(payload["findings"]), t_total,
    )
    return JSONResponse(payload)


@app.get("/api/report/{report_id}")
def get_report(report_id: str) -> JSONResponse:
    _prune()
    entry = _STORE.get(report_id)
    if not entry:
        raise HTTPException(status_code=404, detail="Report not found in this session (nothing is stored on disk).")
    return JSONResponse(entry["report"])


@app.get("/api/report/{report_id}/pdf")
def get_pdf(report_id: str) -> Response:
    _prune()
    entry = _STORE.get(report_id)
    if not entry:
        raise HTTPException(status_code=404, detail="Report expired. Re-analyse the ECG to regenerate the PDF.")
    pdf = build_pdf(entry["report"])
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="ecg-insight-{report_id}.pdf"'},
    )


@app.post("/api/share/{report_id}")
def create_share(report_id: str) -> JSONResponse:
    _prune()
    if report_id not in _STORE:
        raise HTTPException(status_code=404, detail="Report not found.")
    exp = int(time.time() + SHARE_TTL_S)
    token = f"{report_id}.{exp}.{_sign(report_id, exp)}"
    _SHARES[token] = {"report_id": report_id, "exp": exp}
    return JSONResponse({"token": token, "path": f"/api/shared/{token}",
                         "expires_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(exp))})


@app.get("/api/shared/{token}")
def get_shared(token: str) -> JSONResponse:
    _prune()
    parts = token.split(".")
    if len(parts) != 3:
        raise HTTPException(status_code=404, detail="Invalid share link.")
    report_id, exp_s, sig = parts
    try:
        exp = int(exp_s)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="Invalid share link.") from exc
    if not hmac.compare_digest(sig, _sign(report_id, exp)):
        raise HTTPException(status_code=403, detail="Invalid share signature.")
    if exp < time.time() or token not in _SHARES:
        raise HTTPException(status_code=410, detail="This share link has expired or was revoked.")
    entry = _STORE.get(report_id)
    if not entry:
        raise HTTPException(status_code=410, detail="The underlying report has expired. Ask for a fresh link.")
    return JSONResponse(entry["report"])


@app.get("/api/sample")
def sample() -> Response:
    """A real PTB-XL record (00001, 100 Hz) so the app can be tried without a file."""
    base = Path(__file__).resolve().parent.parent / "samples"
    hea = base / "00001_lr.hea"
    dat = base / "00001_lr.dat"
    if not hea.exists() or not dat.exists():
        raise HTTPException(status_code=404, detail="Sample ECG is not bundled in this build.")
    buf = BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.write(hea, "00001_lr.hea")
        zf.write(dat, "00001_lr.dat")
    return Response(content=buf.getvalue(), media_type="application/zip",
                    headers={"Content-Disposition": 'attachment; filename="ptbxl_00001_lr.zip"'})
