# ECG Insight

Explainable ECG interpretation in under 30 seconds — from a phone photo of a print, a PDF, or the raw
signal file a machine exported. Built for the doctor who has the ECG in hand and no cardiologist at 2 a.m.

**Decision support only. It does not diagnose, and a clinician stays responsible for every read.**

---

## What it does

| Stage | What happens |
|---|---|
| Ingest | JPG/PNG, PDF (scanned or digital), phone photo, WFDB (`.hea`/`.dat`, zipped or loose), EDF, CSV, MUSE-style XML |
| Quality gate | Blur, glare, crop, lead-off, noise and paper-grid checks; a recording too poor to read is **rejected**, not guessed at |
| Digitise | Grid detection → deskew → px/mm from grid-line spacing → lead-row/column segmentation → continuity trace extraction → mV at 25 mm/s, 10 mm/mV |
| Analyse | Pan–Tompkins R peaks, median beat, PR/QRS/QT (tangent method) with Bazett/Fridericia/Framingham/Hodges, axis, ST at J+60, per-lead morphology, rhythm, LVH |
| Explain | Rule engine (STEMI, Wellens, de Winter, hyperacute T, long QT, AV block, pause, BBB, LVH, low voltage, hyperkalaemia, AF, axis, Q waves, T inversion, R progression, pericarditis, Brugada) + PTB-XL superclass model, each finding tied to leads, beats and a plain-language *why* |
| Report | Red-flag banner, measurements, findings with confidence, differential, next steps, PDF, signed 24 h share link |

Every number in the report carries its provenance: how the paper was calibrated, which lead the QT came
from, how many beats supported it, and how much to trust a digitised photo (`fidelity`).

## Quick start

```bash
# backend (Python 3.12)
python -m venv .venv && . .venv/bin/activate
pip install -r backend/requirements.txt
cd backend && uvicorn app.main:app --host 127.0.0.1 --port 8000

# frontend (Node 20+)
cd frontend && npm ci && npm run dev     # http://localhost:3000
```

`next.config.ts` rewrites `/api/backend/*` to `http://127.0.0.1:8000/api/*`, so the browser only ever
talks to one origin. `/api/sample` serves a bundled real PTB-XL record (00001) so the app can be tried
without a file.

Tests: `pip install -r backend/requirements-dev.txt` once, then
`.venv/bin/python -m unittest discover -s backend/tests -v`. `test_security.py` pins the middleware
contract: hardening headers on every API response, `no-store` on clinical routes, and a 429 with
`Retry-After` once the analyse budget is spent.

## Deploying it publicly

The app ships as two containers (FastAPI API + Next.js web) with a `fly.toml`
for each; see [docs/deployment.md](docs/deployment.md) for the exact commands,
the env vars that matter in production, and the operating limits (single worker,
in-memory reports, per-IP rate limits).

```bash
( cd backend  && flyctl deploy --remote-only )
( cd frontend && flyctl deploy --remote-only )
```

## Repository layout

```
backend/app/
  main.py                 FastAPI: /api/analyze, /api/report, /api/report/{id}/pdf, /api/share, /api/shared
  types.py                ECGRecord + Calibration — the one contract every source speaks
  pipeline/ingest.py      format sniffing and normalisation to 12-lead mV
  pipeline/image_ecg.py   paper → signal (grid evidence, deskew, pitch, lead segmentation, trace extraction)
  pipeline/analysis.py    measurements on a common time base
  pipeline/features.py    139 features shared by training and serving
  pipeline/rules.py       the clinical rule engine + bilingual finding text
  pipeline/report.py      payload assembly, differential, ML probabilities
  pipeline/pdf.py         reportlab PDF (English; the UI is bilingual)
  pipeline/deid.py        filename/PHI redaction
  models/                 ecg_superclass.joblib + model_card.json
frontend/
  app/page.tsx            single-page state machine: idle → processing → report
  app/r/[token]/page.tsx  read-only shared report
  components/             hero, upload, processing timeline, waveform canvas, report
  lib/i18n.tsx            EN/HI, lib/theme.tsx light/dark
ml/                       feature build, GBM training, CNN experiment, digitisation + robustness studies
docs/                     problem-solution, design-system, screen-flows, validation
scripts/fetch_ptbxl.sh    dataset download and extraction
```

## Model

Two models were trained on the same PTB-XL folds (train 1–8 = 17,418 records, validation 9 = 2,183,
test 10 = 2,198, scored once). Served model: a **1-D ResNet over the raw 12-lead waveform** exported to
ONNX (CPU, ~8 ms per record), with per-class isotonic calibration and a gradient-boosted feature model
as fallback.

| Superclass | Served CNN (test AUROC) | Feature GBM (test AUROC) |
|---|---|---|
| NORM | **0.941** | 0.931 |
| MI | **0.938** | 0.918 |
| STTC | **0.935** | 0.916 |
| CD | **0.915** | 0.889 |
| HYP | 0.866 | **0.893** |
| **Macro** | **0.919** | **0.909** |

Feature extraction for the GBM imports the *same* `analyze()` + `extract()` the API runs, so that model
is inspectable line by line. Full protocol, calibration (ECE 0.014–0.023), robustness and the
digitisation study: [`docs/validation.md`](docs/validation.md).

## Privacy and safety

- Uploads are processed **in memory**; nothing is written to disk. Reports live in a bounded in-memory TTL
  cache (6 h) so the PDF and a share link can be produced from the same analysis — nothing is persisted across restarts;
- Logs carry a report id, source kind and timings. Never a filename, an image or a patient identifier.
- Filenames are de-identified before they reach the report.
- Deploy behind TLS, set `ECG_SHARE_SECRET`, and run on infrastructure inside your data-protection
  boundary (HIPAA / GDPR / India DPDP all require the operator to own the hosting and retention decisions).
- Poor recordings are rejected with a specific reason rather than silently analysed.
- Every finding prints its evidence and confidence; the disclaimer is in the payload, the UI and the PDF.

### Security checks in this repo

- **CI** (`.github/workflows/security.yml`): strict `npm ci` in `frontend/`, `npm audit --audit-level=high`, and a gitleaks scan on every push/PR to `main`/`develop`.
- **Pre-commit hook** (`scripts/pre-commit-check.sh`): blocks staged `.env`/key/certificate files, AWS and Google API key patterns, private-key headers, and new `eval(` calls. Install it with:
  ```bash
  chmod +x scripts/pre-commit-check.sh
  ln -sf ../../scripts/pre-commit-check.sh .git/hooks/pre-commit
  ```
- **API hardening**: per-client rate limits (60 analyses and 300 other calls per 15 min by default, `ECG_RATE_MAX_ANALYZE` / `ECG_RATE_MAX` / `ECG_RATE_WINDOW_S`), `nosniff`/`DENY`-framing/CSP/permissions-policy response headers, and `Cache-Control: no-store` on every clinical response so reports and share links are never cached by a proxy or browser.
- **Dependencies**: Next 15.5.29 with a `postcss` override, so `npm audit --audit-level=high` reports zero vulnerabilities.

## Known limits

- The API rate limit is per client IP. Behind a reverse proxy that terminates TLS, run uvicorn with `--proxy-headers` so each doctor gets their own budget instead of sharing the proxy's.
- Photo/PDF digitisation is a **beta** path: calibration and per-lead fidelity are measured, and image
  records are flagged with a lower `fidelity` that discounts finding confidence. Digital files should be
  preferred whenever they exist.
- Superclass AUROC is not a diagnosis; ±0.09 macro AUROC around 0.91 is where this model class sits on PTB-XL.
- PTB-XL is a single-centre German cohort at 100 Hz/500 Hz; external validation on the Harvard-Emory ECG
  Database was **not run** here (BDSP access is credentialed). The protocol is written up in
  `docs/validation.md` so it can be executed unchanged.
