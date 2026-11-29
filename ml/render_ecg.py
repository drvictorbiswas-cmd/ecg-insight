"""Render a digital 12-lead ECG onto realistic ECG paper, then degrade it like a phone photo.

This exists so the image pipeline can be measured against a known ground truth
instead of being declared "working". The renderer reproduces the things that
actually break digitisation in the ward: perspective, rotation, glare, shadow,
blur, JPEG artefacts and a large 5 mm grid.
"""

from __future__ import annotations

import numpy as np
import cv2

MM = 8.0  # pixels per millimetre at render time
PAPER_MM = (250, 185)  # width, height (A4-ish landscape)
PAPER = (int(PAPER_MM[0] * MM), int(PAPER_MM[1] * MM))

LAYOUT = [["I", "aVR", "V1", "V4"], ["II", "aVL", "V2", "V5"], ["III", "aVF", "V3", "V6"]]


def render_paper(signals: dict[str, np.ndarray], fs: float, duration: float = 10.0) -> np.ndarray:
    """Draw a 3×4 + rhythm strip print at 25 mm/s, 10 mm/mV."""
    w, h = PAPER
    img = np.full((h, w, 3), 252, dtype=np.uint8)

    # 1 mm minor grid, 5 mm major grid (classic pink paper)
    minor = (214, 226, 240)   # BGR of a soft pink line
    major = (196, 202, 226)
    for x in range(0, w, int(MM)):
        img[:, x] = minor
    for y in range(0, h, int(MM)):
        img[y, :] = minor
    for x in range(0, w, int(5 * MM)):
        img[:, x] = major
    for y in range(0, h, int(5 * MM)):
        img[y, :] = major

    ink = (44, 40, 38)
    cell_w = int(62.5 * MM)   # 2.5 s at 25 mm/s
    row_h = int(40 * MM)
    top = int(12 * MM)
    amp_px = 10.0 * MM        # 1 mV = 10 mm
    px_per_s = 25.0 * MM

    def draw_trace(lead: str, x0: int, y0: int, ww: int, hh: int, t0: float, t1: float) -> None:
        sig = signals.get(lead)
        if sig is None:
            return
        n = len(sig)
        dur = n / fs
        i0 = int(np.clip(t0 / dur, 0, 1) * (n - 1))
        i1 = int(np.clip(t1 / dur, 0, 1) * (n - 1))
        if i1 <= i0:
            return
        base = y0 + hh // 2
        pts = []
        for i in range(i0, i1 + 1):
            v = float(sig[i])
            x = x0 + int((i - i0) / max(1, (i1 - i0)) * ww)
            y = base - int(np.clip(v, -2.5, 2.5) * amp_px)
            pts.append((x, y))
        for a, b in zip(pts[:-1], pts[1:]):
            cv2.line(img, a, b, ink, 2, cv2.LINE_AA)

    for r, row in enumerate(LAYOUT):
        y0 = top + r * row_h
        cv2.line(img, (int(8 * MM), y0), (int(8 * MM) + 4 * cell_w, y0), major, 1)
        for c, lead in enumerate(row):
            x0 = int(8 * MM) + c * cell_w
            cv2.putText(img, lead, (x0 + 4, y0 + 16), cv2.FONT_HERSHEY_SIMPLEX, 0.5, ink, 1, cv2.LINE_AA)
            draw_trace(lead, x0, y0, cell_w, row_h, c * (duration / 4), (c + 1) * (duration / 4))
        cv2.line(img, (int(8 * MM), y0 + row_h), (int(8 * MM) + 4 * cell_w, y0 + row_h), major, 1)

    # rhythm strip + calibration pulse
    ry = top + 3 * row_h + int(6 * MM)
    cv2.putText(img, "II", (int(8 * MM) + 4, ry + 16), cv2.FONT_HERSHEY_SIMPLEX, 0.5, ink, 1, cv2.LINE_AA)
    draw_trace("II", int(8 * MM), ry, 4 * cell_w, int(30 * MM), 0, duration)
    px0, px1 = int(2 * MM), int(4 * MM)
    py = ry + int(15 * MM)
    cv2.rectangle(img, (px0, py - int(10 * MM)), (px1, py), ink, 2)

    # header text (deliberately includes PHI-like content to prove redaction)
    cv2.putText(img, "12-LEAD ECG   25 mm/s   10 mm/mV", (int(8 * MM), int(8 * MM)), cv2.FONT_HERSHEY_SIMPLEX, 0.55, ink, 1, cv2.LINE_AA)
    cv2.putText(img, "Patient: R Kumar  MRN 88213456   2026-11-24", (int(120 * MM), int(8 * MM)), cv2.FONT_HERSHEY_SIMPLEX, 0.45, ink, 1, cv2.LINE_AA)
    return img


def degrade(img: np.ndarray, seed: int, heavy: bool = False) -> np.ndarray:
    """Turn the print into a phone photo: rotate, warp, glare, shadow, blur, JPEG."""
    rng = np.random.default_rng(seed)
    h, w = img.shape[:2]
    out = img.copy()

    # perspective
    k = 0.035 if heavy else 0.018
    src = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
    dst = src + rng.uniform(-k, k, size=src.shape).astype(np.float32) * np.array([w, h], dtype=np.float32)
    m = cv2.getPerspectiveTransform(src, dst)
    out = cv2.warpPerspective(out, m, (w, h), borderMode=cv2.BORDER_REPLICATE)

    # rotation
    angle = float(rng.uniform(-4.5, 4.5) * (1.6 if heavy else 1.0))
    rm = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
    out = cv2.warpAffine(out, rm, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)

    # uneven illumination (shadow from hand/phone)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    cx, cy = rng.uniform(0.2, 0.8) * w, rng.uniform(0.2, 0.8) * h
    radius = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2)
    shade = 1.0 - (0.22 if heavy else 0.12) * np.clip(1 - radius / (0.75 * max(w, h)), 0, 1)
    out = np.clip(out.astype(np.float32) * shade[..., None], 0, 255).astype(np.uint8)

    # glare blob
    gx, gy = rng.uniform(0.15, 0.85) * w, rng.uniform(0.15, 0.85) * h
    glare = np.zeros((h, w), dtype=np.float32)
    cv2.ellipse(glare, (int(gx), int(gy)), (int(w * (0.14 if heavy else 0.09)), int(h * 0.10)), 0, 0, 360, 1.0, -1)
    glare = cv2.GaussianBlur(glare, (0, 0), sigmaX=w * 0.02)
    out = np.clip(out.astype(np.float32) + glare[..., None] * 120, 0, 255).astype(np.uint8)

    # focus blur + sensor noise
    if heavy:
        out = cv2.GaussianBlur(out, (0, 0), 1.5)
    out = np.clip(out.astype(np.float32) + rng.normal(0, 3.5, out.shape), 0, 255).astype(np.uint8)
    ok, buf = cv2.imencode(".jpg", out, [int(cv2.IMWRITE_JPEG_QUALITY), 68 if heavy else 82])
    return cv2.imdecode(buf, cv2.IMREAD_COLOR)
