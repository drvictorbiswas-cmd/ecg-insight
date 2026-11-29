"""Format sniffing and normalisation to a 12-lead ECGRecord.

Every supported input (JPG/PNG, PDF, WFDB, EDF, CSV, MUSE XML) ends up as the
same :class:`ECGRecord` — a lead-major float array in mV at a known sampling
rate. That is the contract the rest of the pipeline speaks.
"""

from __future__ import annotations

import io
import json
import re
import zipfile
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import wfdb

from ..types import ECGRecord, STANDARD_LEADS, Calibration


def _from_wfdb(content: bytes, filename: str) -> ECGRecord:
    # WFDB ships as a .hea + .dat pair, often zipped. Accept a zip or a loose .hea.
    if filename.lower().endswith(".zip"):
        zf = zipfile.ZipFile(io.BytesIO(content))
        names = zf.namelist()
        hea_name = next((n for n in names if n.lower().endswith(".hea")), None)
        if hea_name is None:
            raise ValueError("ZIP does not contain a .hea header.")
        tmp = Path("/tmp") / "wfdb_in"
        tmp.mkdir(parents=True, exist_ok=True)
        for n in names:
            (tmp / Path(n).name).write_bytes(zf.read(n))
        base = tmp / Path(hea_name).stem
        record = wfdb.rdrecord(str(base))
    else:
        # single .hea uploaded with its .dat alongside? try treating content as hea text
        tmp = Path("/tmp") / "wfdb_in"
        tmp.mkdir(parents=True, exist_ok=True)
        (tmp / "in.hea").write_bytes(content)
        record = wfdb.rdrecord(str(tmp / "in"))
    sig = np.asarray(record.p_signal, dtype=np.float32).T  # (n_leads, n_samples)
    names = [str(n) for n in (record.sig_name or [])]
    # Map WFDB lead names to canonical.
    fs = float(record.fs)
    cal = Calibration(mm_per_mv=10.0, mm_per_s=25.0, source="file-header",
                      px_per_mm=None, notes=["Gain/sweep taken from the WFDB header."])
    meta = {"leads_present": names, "leads_missing": [l for l in STANDARD_LEADS if l not in names],
            "wfdb_comments": list(record.comments or [])}
    # Pad/align to canonical order.
    out = np.full((12, sig.shape[1]), np.nan, dtype=np.float32)
    present = []
    for i, name in enumerate(STANDARD_LEADS):
        if name in names:
            out[i] = sig[names.index(name)]
            present.append(name)
    meta["leads_present"] = present
    meta["leads_missing"] = [l for l in STANDARD_LEADS if l not in present]
    return ECGRecord(signal=out, fs=fs, lead_names=list(STANDARD_LEADS), source="wfdb",
                     calibration=cal, meta=meta, fidelity=1.0)


def _from_edf(content: bytes) -> ECGRecord:
    import pyedflib

    tmp = Path("/tmp") / "edf_in.edf"
    tmp.write_bytes(content)
    f = pyedflib.EdfReader(str(tmp))
    n = f.signals_in_file
    sigs = np.stack([f.readSignal(i) for i in range(n)], axis=0).astype(np.float32)
    labels = [str(f.getLabel(i)) for i in range(n)]
    fs = float(f.getSampleFrequency(0))
    f.close()
    # Map by name; fall back to first 12.
    out = np.full((12, sigs.shape[1]), np.nan, dtype=np.float32)
    present = []
    for i, name in enumerate(STANDARD_LEADS):
        if name in labels:
            out[i] = sigs[labels.index(name)]
            present.append(name)
    if not present:
        for i in range(min(12, sigs.shape[0])):
            out[i] = sigs[i]
            present.append(STANDARD_LEADS[i])
    cal = Calibration(mm_per_mv=10.0, mm_per_s=25.0, source="file-header")
    return ECGRecord(signal=out, fs=fs, lead_names=list(STANDARD_LEADS), source="edf",
                     calibration=cal, meta={"leads_present": present,
                                            "leads_missing": [l for l in STANDARD_LEADS if l not in present]},
                     fidelity=1.0)


def _from_csv(content: bytes) -> ECGRecord:
    import pandas as pd

    text = content.decode("utf-8", errors="replace")
    df = pd.read_csv(io.StringIO(text))
    # Identify lead columns (case-insensitive).
    cols = {c.lower().strip(): c for c in df.columns}
    fs = 500.0
    # sampling rate from a 'time' column if present
    if "time" in cols or "t" in cols:
        tcol = cols.get("time", cols.get("t"))
        t = df[tcol].to_numpy(dtype=float)
        if t.size > 2:
            fs = float(1.0 / np.median(np.diff(t)))
    # lead columns
    out_rows = []
    present = []
    for name in STANDARD_LEADS:
        key = name.lower()
        if key in cols:
            out_rows.append(df[cols[key]].to_numpy(dtype=np.float32))
            present.append(name)
        elif name.lower().replace("v", "v") in cols:
            out_rows.append(df[cols[name.lower()]].to_numpy(dtype=np.float32))
            present.append(name)
    if not out_rows:
        # assume all numeric columns are leads in canonical order
        numeric = [c for c in df.columns if df[c].dtype.kind in "fc"]
        for i, c in enumerate(numeric[:12]):
            out_rows.append(df[c].to_numpy(dtype=np.float32))
            present.append(STANDARD_LEADS[i])
    n = min(len(r) for r in out_rows) if out_rows else 0
    out = np.full((12, n), np.nan, dtype=np.float32)
    for i, name in enumerate(present):
        out[STANDARD_LEADS.index(name), :len(out_rows[i])] = out_rows[i][:n]
    cal = Calibration(mm_per_mv=10.0, mm_per_s=25.0, source="assumed" if "time" not in cols else "file-header")
    return ECGRecord(signal=out, fs=fs, lead_names=list(STANDARD_LEADS), source="csv",
                     calibration=cal, meta={"leads_present": present,
                                            "leads_missing": [l for l in STANDARD_LEADS if l not in present]},
                     fidelity=1.0)


def _from_xml(content: bytes) -> ECGRecord:
    import xml.etree.ElementTree as ET

    root = ET.fromstring(content)
    # MUSE / GE style: <Waveform><LeadData><LeadID> ... <WaveformData>
    leads_data: dict[str, np.ndarray] = {}
    fs = 500.0
    for w in root.iter():
        tag = w.tag.split("}")[-1].lower()
        if tag in ("samplingrate", "samplerate", "frequency"):
            try:
                fs = float(w.text)
            except (TypeError, ValueError):
                pass
    for lead in root.iter():
        tag = lead.tag.split("}")[-1].lower()
        if tag in ("leaddata", "lead"):
            lid = None
            data = None
            for child in lead:
                ctag = child.tag.split("}")[-1].lower()
                if ctag in ("leadid", "leadname", "id"):
                    lid = (child.text or "").strip()
                if ctag in ("waveformdata", "data", "values"):
                    txt = (child.text or "").strip()
                    if txt:
                        parts = re.split(r"[\s,;]+", txt)
                        vals = [float(p) for p in parts if p]
                        data = np.array(vals, dtype=np.float32)
            if lid and data is not None:
                leads_data[lid] = data
    # normalise lead names (MUSE uses "I", "II", ... and "V1" etc.)
    out = np.full((12, 0), np.nan, dtype=np.float32)
    present = []
    if leads_data:
        n = min(len(v) for v in leads_data.values())
        out = np.full((12, n), np.nan, dtype=np.float32)
        for name in STANDARD_LEADS:
            if name in leads_data:
                out[STANDARD_LEADS.index(name), :n] = leads_data[name][:n]
                present.append(name)
            else:
                # try case-insensitive
                for k, v in leads_data.items():
                    if k.strip().upper() == name:
                        out[STANDARD_LEADS.index(name), :n] = v[:n]
                        present.append(name)
                        break
    cal = Calibration(mm_per_mv=10.0, mm_per_s=25.0, source="file-header")
    return ECGRecord(signal=out, fs=fs, lead_names=list(STANDARD_LEADS), source="xml",
                     calibration=cal, meta={"leads_present": present,
                                            "leads_missing": [l for l in STANDARD_LEADS if l not in present]},
                     fidelity=1.0)


def _from_pdf(content: bytes) -> "ECGRecord":
    import fitz  # PyMuPDF

    doc = fitz.open(stream=content, filetype="pdf")
    page = doc[0]
    pix = page.get_pixmap(dpi=200)
    img = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
    if img.shape[2] == 4:
        img = cv2.cvtColor(img, cv2.COLOR_RGBA2BGR)
    elif img.shape[2] == 3:
        img = cv2.cvtColor(img, cv2.COLOR_RGB2BGR)
    doc.close()
    from .image_ecg import ingest_image

    rec = ingest_image(img, "scan.pdf")
    rec.source = "pdf"
    rec.meta["pdf_pages"] = len(doc) if False else 1
    return rec


def _from_image(content: bytes) -> "ECGRecord":
    arr = np.frombuffer(content, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("The image could not be decoded. Use JPG or PNG.")
    from .image_ecg import ingest_image

    return ingest_image(img, "upload")


def ingest(content: bytes, filename: str) -> ECGRecord:
    name = (filename or "").lower()
    if name.endswith(".zip"):
        # peek: wfdb zip?
        try:
            zf = zipfile.ZipFile(io.BytesIO(content))
            if any(n.lower().endswith(".hea") for n in zf.namelist()):
                return _from_wfdb(content, filename)
        except zipfile.BadZipFile:
            pass
    if name.endswith((".hea",)):
        return _from_wfdb(content, filename)
    if name.endswith((".dat",)):
        raise ValueError("Upload the .hea + .dat together as a ZIP.")
    if name.endswith(".edf"):
        return _from_edf(content)
    if name.endswith(".csv"):
        return _from_csv(content)
    if name.endswith(".xml"):
        return _from_xml(content)
    if name.endswith(".pdf"):
        return _from_pdf(content)
    if name.endswith((".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp")):
        return _from_image(content)
    # sniff
    if content[:4] == b"%PDF":
        return _from_pdf(content)
    if content[:2] in (b"\x89P", b"\xff\xd8"):
        return _from_image(content)
    if b"<" in content[:200] and b"Lead" in content[:2000]:
        return _from_xml(content)
    raise ValueError("Unsupported file type. Use JPG/PNG, PDF, WFDB (zipped), EDF, CSV or XML.")
