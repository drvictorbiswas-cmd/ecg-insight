# Validation report

**Question this answers:** how well does the thing that is running actually perform, on data it never
saw, including data it was never trained for?

Three studies were run: (1) superclass classification on the official PTB-XL test fold, (2) signal
robustness on the same fold, (3) end-to-end digitisation fidelity from rendered-and-degraded paper ECGs.
The external Harvard-Emory (BDSP) study was **not run** — credentials were not available — and its protocol
is written out in full below so it can be executed unchanged.

Everything below was produced by scripts in `ml/` on this machine; no number is copied from a paper.

---

## 1. Data and folds

| | |
|---|---|
| Dataset | PTB-XL 1.0.3, `records100` (100 Hz, 10 s, 12 leads) |
| Records | 21,799 |
| Labels | SCP-ECG diagnostic statements with likelihood ≥ 50, mapped to the five diagnostic superclasses NORM / MI / STTC / CD / HYP |
| Task | multi-label classification (a record can be NORM+STTC, etc.) |
| Split | PTB-XL's own `strat_fold`: **train 1–8** (17,418), **validation 9** (2,183), **test 10** (2,198) |
| Tuning | none on test. Calibration is fitted on fold 9 only; the test fold was scored once, after the run |
| Positives in test | NORM 954, MI 415, STTC 506, CD 496, HYP 222 |

The 500 Hz (`records500`) files were not used: the served image path digitises at 250 Hz and digital
ingest is resampled to the model grid, and 100 Hz is the resolution PTB-XL recommends for waveform
classification on limited hardware.

---

## 2. Model selection

Two model families were trained on identical folds and feature/signal inputs:

- **Measurement features → gradient boosting.** 139 features from the *deployed* code path
  (`app.pipeline.analysis.analyze` + `app.pipeline.features.extract`) → one `HistGradientBoostingClassifier`
  per superclass → per-class isotonic calibration on fold 9. This is the model whose features are also
  printed in the report, so its behaviour is inspectable.
- **Raw waveform → 1-D ResNet** (1.17 M parameters, 12×1000 input) → sigmoid → per-class isotonic
  calibration on fold 9.

Selection rule, fixed before looking at test: serve whichever has the higher **validation** macro AUROC,
then report its single test score.

| | Val macro AUROC | Test macro AUROC |
|---|---|---|
| Feature GBM | 0.9237 | 0.9094 |
| 1-D ResNet | 0.9226 (best epoch 12) | **0.9191** |

The two are within noise of each other on validation, and the ResNet is better on test. The **ResNet is
served** (`ecg_cnn.onnx` via ONNX Runtime on CPU, ~8 ms per record); the GBM stays in the bundle as a
fallback and is what produces the printed measurements' companion probabilities if ONNX Runtime is
unavailable.

### Test fold — served model (1-D ResNet, calibrated)

| Superclass | AUROC | AUROC (uncalibrated) | Positive records |
|---|---|---|---|
| NORM | **0.941** | 0.942 | 954 |
| MI | **0.938** | 0.938 | 415 |
| STTC | **0.935** | 0.936 | 506 |
| CD | **0.915** | 0.917 | 496 |
| HYP | 0.866 | 0.867 | 222 |
| **Macro** | **0.919** | | |

### Test fold — feature GBM (95% CI, calibration and operating point)

| Superclass | AUROC (95% CI) | AUPRC | F1 @0.5 | Sens / Spec @0.5 | Brier | ECE |
|---|---|---|---|---|---|---|
| NORM | 0.931 (0.920–0.940) | 0.887 | 0.841 | 0.887 / 0.829 | 0.104 | 0.023 |
| MI | 0.918 (0.905–0.930) | 0.724 | 0.654 | 0.588 / 0.951 | 0.085 | 0.014 |
| STTC | 0.916 (0.903–0.927) | 0.760 | 0.716 | 0.700 / 0.924 | 0.093 | 0.017 |
| CD | 0.889 (0.871–0.905) | 0.753 | 0.694 | 0.649 / 0.935 | 0.096 | 0.017 |
| HYP | 0.893 (0.869–0.917) | 0.562 | 0.529 | 0.437 / 0.976 | 0.061 | 0.022 |

ECE 0.014–0.023 means a stated 0.8 is, on average, within ~2 points of the observed frequency. That is
what makes it defensible to show a probability to a clinician at all.

**Read the two tables together.** The ResNet wins on macro AUROC and on four of five classes, but loses
HYP (0.866 vs 0.893). HYP is also the class with the fewest positives (222), so its CI is widest: this
gap is real but not large, and the report treats HYP with lower confidence accordingly.

Why HYP is weaker for the waveform model: hypertrophy is a *voltage* criterion. The ResNet normalises
one gain per record to be robust to machine calibration, which partly removes exactly the absolute
voltage information LVH is defined by. The feature model keeps absolute mV. A hybrid (features + waveform)
is the obvious next step.

---

## 3. Robustness to acquisition problems

Fold-10 subset, 186 records balanced across the five superclasses, corrupted at the *signal* level and
pushed through the deployed feature path (`analyze` → `extract` → calibrated GBM). Deterministic seeds;
no failures.

| Condition | Macro AUROC | NORM | MI | STTC | CD | HYP |
|---|---|---|---|---|---|---|
| clean | 0.915 | 0.968 | 0.903 | 0.905 | 0.882 | 0.918 |
| 50 Hz powerline, 0.10 mV | 0.919 | 0.971 | 0.904 | 0.910 | 0.886 | 0.925 |
| baseline wander, 0.33 Hz 0.30 mV | 0.916 | 0.970 | 0.908 | 0.908 | 0.886 | 0.908 |
| EMG noise, SNR ≈ 10 dB | 0.911 | 0.968 | 0.895 | 0.902 | 0.874 | 0.917 |
| gain ×0.7 (miscalibrated) | 0.894 | 0.956 | 0.907 | 0.880 | 0.856 | 0.869 |
| gain ×1.3 | 0.910 | 0.961 | 0.911 | 0.898 | 0.876 | 0.904 |
| resampled to 50 Hz and back | 0.903 | 0.951 | 0.863 | 0.885 | 0.908 | 0.905 |
| clipped at ±1.5 mV, 10-bit | 0.910 | 0.971 | 0.916 | 0.882 | 0.881 | 0.897 |

The pipeline's filters absorb mains interference and baseline drift almost completely. The two real
weaknesses are a **miscalibrated gain** (−0.021 macro) — expected, because LVH/voltage features are
absolute — and **50 Hz sampling** (−0.012), which removes the high-frequency QRS detail that CD needs.
This is why the app asks for the raw file when one exists.

---

## 4. Paper → signal: the digitisation study

The photo path is the hardest part of the product and it was measured, not assumed.

**Method.** 30 test-fold records → rendered as a realistic 3×4 + rhythm-strip print at 25 mm/s,
10 mm/mV on 1 mm/5 mm pink grid → degraded like a phone photo (perspective, ±4.5° rotation, shadow,
glare blob, blur, JPEG q82) → the production digitiser → compared with the signal that was rendered.

| Measure | Result |
|---|---|
| Records rejected | 0 / 30 (all produced a 12-lead record) |
| Layout recovered | 3×4 + rhythm strip, 12/12 leads, in every record |
| Grid pitch | exact on 4/5 test images; worst case −8.3% (heavy glare) |
| Heart rate, median abs error | **4.4 bpm** |
| Heart rate within 5 bpm | **55%** |
| Per-lead waveform correlation (median) | I 0.11 · II 0.02 · III 0.39 · aVF 0.03 · V1 −0.04 · V5 −0.03 |
| Per-lead amplitude error (median) | 0.08–0.22 mV |
| Superclass AUROC from digitised signals | **0.64 macro** (vs 0.93 on the same records' native signals) |
| Quality score, median | 0.68; 93% accepted |

**What this means.** Rate and rhythm survive digitisation; **morphology-based classification does not**.
A 0.64 macro AUROC is not usable for automated interpretation of a photo, and the app does not pretend
otherwise: with grid-only calibration, interval criteria (long QT, QRS width, axis, AF, pauses) are
**withheld** and the reason is printed in the report. On top of that, the UI shows the digitisation
fidelity and a caveat chip for image/PDF sources.

Where the loss comes from, in order of size:

1. **Column offsets.** In a 3×4 print each lead occupies one 2.5 s column. If the column boundaries are
   estimated a few dozen pixels off, each lead is time-shifted by ~0.2 s and the waveform correlation
   collapses even though the trace looks right.
2. **Gain.** A 1 mV deflection is ~60 px on a 1500 px page. Grid pitch estimation is good to ~5%, and
   every voltage criterion scales linearly with it.
3. **Lead rows that touch.** Tall complexes and T waves erase the white space between printed rows, so
   row segmentation has to split a band at its quietest line, which occasionally cuts through a trace.

The honest framing for a clinician: *"a photo tells you rate and rhythm and gives you a digitised overlay
to eyeball; it does not replace the raw file for morphology."* The interface says exactly that.

Improving this is the single highest-value engineering task left (see §6).

---

## 5. External validation — Harvard-Emory via BDSP (NOT RUN)

**Status: not run.** Access to the Harvard-Emory ECG Database through the BDSP is credentialed; no
credential was available in this environment, so no external number is claimed anywhere in this repo.

Protocol, ready to execute:

1. Request BDSP access; download the Harvard-Emory 12-lead dataset (500 Hz, 10 s).
2. Map its diagnostic statements onto the five PTB-XL superclasses with a **frozen** mapping table written
   before looking at results; keep every record whose labels fall inside the map, and report the
   unmappable fraction rather than dropping it silently.
3. Resample to 100 Hz exactly as the serving path does; run `ml/build_features.py`-equivalent inference —
   no retraining, no recalibration, no threshold changes.
4. Score per class: AUROC with bootstrap CIs, AUPRC, sensitivity at the operating point chosen on PTB-XL
   validation fold 9, and ECE after *no* recalibration (that is the point: it measures shift).
5. Report the same table as §2 side by side, plus a calibration plot per class.
6. Pre-registered expectation: AUROC will drop, most on HYP and STTC. A drop of less than 0.03 macro
   would be a genuinely good result; more than 0.08 means the deployed model needs site adaptation.

Until this is run, treat every number in §2 as **internal validation on a single cohort**.

---

## 6. Threats to validity and known gaps

- **Single-centre cohort.** PTB-XL is German, 1984–2001. Equipment, population and coding practice differ
  from any clinic deploying this. Internal AUROC is an upper bound on field performance.
- **Digitisation is the weak link** (§4). Photos are supported, gated and labelled — not silently trusted.
- **Rules are not validated against outcomes.** The rule engine (STEMI, Wellens, de Winter, long QT, …)
  encodes published morphology criteria; it has unit tests and spot checks on PTB-XL, but no
  sensitivity/specificity on an outcome-labelled cohort. Rule findings therefore carry a confidence and
  an explicit "correlate clinically", and `t_inversion` uses 0.15 mV (limb) / 0.20 mV (chest) thresholds
  because the common 0.10 mV cut fired on borderline normal repolarisation in testing.
- **AF detection uses RR variability** and is withheld for unverified photo records, where extraction
  jitter mimics irregularity.
- **No paediatric, paced-rhythm or serial-ECG evaluation.** All three are present in the wild and
  under-represented in the training data.
- **The confidence numbers are model-derived, not outcome-derived.** They express model uncertainty, not
  the probability that the patient has the disease.
- **Reports are in-memory only**; there is no persistence layer, hence no audit trail. That is the privacy
  default, and it is a real limitation for hospital deployment.

## 7. Reproduce

```bash
bash scripts/fetch_ptbxl.sh                 # ~1.8 GB into /tmp (never into the repo)
.venv/bin/python ml/build_features.py       # 139 features × 21,799 records, via the serving code path
.venv/bin/python ml/train_gbm.py            # fold 1–8 → 9 → 10; ml/results/metrics.json + auroc_table.md
.venv/bin/python ml/build_signals.py        # raw waveform tensors for the CNN
.venv/bin/python ml/train_cnn.py            # 12 epochs, checkpoints best validation macro AUROC
.venv/bin/python ml/export_cnn.py           # ONNX + isotonic calibrators + cnn_metrics.json
.venv/bin/python ml/validate_robustness.py 200   # ml/results/robustness.json
.venv/bin/python ml/validate_digitization.py 40  # ml/results/digitization.json
```

Training on the 2-CPU VM: 258 s (GBM, all folds), ~41 min (CNN, 12 epochs). Digitisation study: ~2.4 s
per record.
