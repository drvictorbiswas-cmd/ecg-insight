---
title: ECG Insight
emoji: 🫀
colorFrom: blue
colorTo: indigo
sdk: docker
app_port: 3000
pinned: false
---

# ECG Insight

Universal ECG ingest + explainable analysis — decision support only.

Upload any ECG (photo, scan, PDF, WFDB, EDF, CSV, XML) and get a report with
measurements, findings, a differential, next steps and a downloadable PDF in
under 30 s. A bundled PTB-XL sample is available on the home screen.

Built on PTB-XL (primary) with a CNN (macro AUROC 0.919) served via ONNX plus a
GBM fallback. See the repository for validation details.
