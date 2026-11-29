"""Minimal ECG Insight backend for local demo."""
from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import List, Optional

from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response

app = FastAPI(title="ECG Insight API (Local Demo)")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Load demo report data
MOCK_PATH = Path(__file__).parent / "out" / "mock.json"
with open(MOCK_PATH) as _f:
    DEMO_REPORT = json.load(_f)

SAMPLES = [
    {"id": "normal_sinus", "mode": "digital", "badge": "NORM", "severity": "normal",
     "title": {"en": "Normal Sinus Rhythm", "hi": "सामान्य साइनस रिदम"},
     "subtitle": {"en": "72 bpm · Clean 12-lead digital signal", "hi": "72 bpm · साफ़ 12-लीड डिजिटल सिग्नल"}},
    {"id": "inferior_stemi", "mode": "digital", "badge": "MI / STEMI", "severity": "critical",
     "title": {"en": "Inferior STEMI + Reciprocal I/aVL", "hi": "इन्फीरियर STEMI + रेसिप्रोकल बदलाव"},
     "subtitle": {"en": "II, III, aVF elevation · Urgent red flag", "hi": "II, III, aVF में ST एलिवेशन"}},
    {"id": "wellens_type_a", "mode": "digital", "badge": "WELLENS", "severity": "critical",
     "title": {"en": "Wellens Type A (Subtle LAD)", "hi": "वेलेंस टाइप-A (सूक्ष्म LAD संकेत)"},
     "subtitle": {"en": "Biphasic V2–V3 T-waves · Easy to miss", "hi": "V2–V3 में बाइफेसिक T-तरंग"}},
    {"id": "long_qt", "mode": "digital", "badge": "LONG QT", "severity": "critical",
     "title": {"en": "Prolonged QTc", "hi": "लंबा QTc अंतराल"},
     "subtitle": {"en": "QTc Fridericia ≥ 470 ms · Arrhythmia risk", "hi": "QTc फ्रिडेरिसिया ≥ 470 ms · अरिदमिया जोखिम"}},
    {"id": "afib_rvr", "mode": "digital", "badge": "AFIB", "severity": "critical",
     "title": {"en": "Atrial Fibrillation with RVR", "hi": "एट्रियल फाइब्रिलेशन (तेज़ वेंट्रिकुलर रिस्पॉन्स)"},
     "subtitle": {"en": "Irregularly irregular · Rate ~150 bpm", "hi": "अनियमित · दर लगभग 150 bpm"}},
    {"id": "photo_skew_glare", "mode": "paper_photo", "badge": "PNG OCR", "severity": "caution",
     "title": {"en": "Photo with Skew & Glare", "hi": "झुकी हुई और चमक वाली फ़ोटो"},
     "subtitle": {"en": "Quality gate passes with glare correction", "hi": "चमक सुधार के साथ गुणवत्ता जांच पास"}},
]


@app.get("/api/health")
def health():
    return {
        "status": "ok",
        "storage_mode": "zero_storage_ephemeral_memory",
        "supported_formats": ["jpg", "jpeg", "png", "pdf", "wfdb(.hea+.dat/.zip)", "edf", "csv", "xml"],
    }


@app.get("/api/samples")
def list_samples():
    return {"samples": SAMPLES}


@app.post("/api/samples/{scenario}/analyze")
def analyze_sample(scenario: str, paper_speed_mm_s: Optional[float] = Query(default=25.0),
                   gain_mm_mv: Optional[float] = Query(default=10.0)):
    valid = {s["id"] for s in SAMPLES}
    if scenario not in valid:
        raise HTTPException(status_code=404, detail=f"Unknown scenario '{scenario}'.")
    return JSONResponse(DEMO_REPORT)


@app.post("/api/analyze")
async def analyze_upload(files: List[UploadFile] = File(...),
                         paper_speed_mm_s: Optional[float] = Form(default=None),
                         gain_mm_mv: Optional[float] = Form(default=None)):
    if not files:
        raise HTTPException(status_code=400, detail="No ECG file provided.")
    # Return demo report for any upload
    return JSONResponse(DEMO_REPORT)


@app.post("/api/report/pdf")
def export_pdf(lang: str = Query(default="en")):
    # Return a simple placeholder PDF response
    pdf_bytes = b"%PDF-1.4\n%ECG Insight Clinical Report (demo)\n%%EOF\n"
    return Response(content=pdf_bytes, media_type="application/pdf",
                    headers={"Content-Disposition": 'attachment; filename="ecg-insight-demo.pdf"'})


@app.post("/api/share")
def create_share_link():
    import secrets
    token = secrets.token_urlsafe(32)
    return {"token": token, "expires_in_hours": 24, "storage_mode": "stateless_demo"}


@app.get("/api/share/{token}")
def read_share_link(token: str):
    return JSONResponse(DEMO_REPORT)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8000)
