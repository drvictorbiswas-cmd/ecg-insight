# ECG Insight — Screen Flows

Five screens. Upload → report is **3 taps** (attach · confirm · open report), and 1 tap on desktop (drop file → report).

---

## Flow 0 — Landing (`/`)

```
┌──────────────────────────────────────────────────────────────┐
│  ECG Insight            EN | हिं        ◐ Light/Dark   Safety │
│                                                              │
│   Read any ECG.                    ┌───────────────────────┐ │
│   In 24 seconds.                   │  ╭─╮    ╭─╮   ╭─╮     │ │  ← hero: ECG trace
│   Photo, scan, PDF or raw          │ ╱   ╲__╱   ╲_╱   ╲    │ │    draws itself
│   signal — with the evidence.      │╱                     ╲  │ │    (1600 ms, once)
│                                    └───────────────────────┘ │
│   [ Analyse an ECG ]  ▸ What it can / cannot do              │
│                                                              │
│   ┌───────────── frosted drag-drop zone ──────────────────┐  │
│   │   Drop an ECG here, paste, or take a photo            │  │
│   │   JPG · PNG · PDF · WFDB · EDF · CSV · XML            │  │
│   │   [ Choose file ]  [ Use camera ]                     │  │
│   └───────────────────────────────────────────────────────┘  │
│   🔒 Nothing is stored. Decision support, not a diagnosis.   │
└──────────────────────────────────────────────────────────────┘
```
- Tap 1 = choose/capture file. On selection the file is staged, not uploaded.
- Validation is immediate and local: type, size, and (for images) a client-side dimension check; wrong file → inline error, focus returns to the input.

## Flow 1 — Confirm (`/` staged state)

```
┌──────────── staged file card ─────────────┐
│ [thumb]  ecg_ward_0842.jpg    2.1 MB      │
│          1200×1600 · looks like a photo   │
│  ▸ Add context (optional, 1 line)         │
│  [ Change ]                    [ Analyse ]│  ← Tap 2
└───────────────────────────────────────────┘
```
Optional context (age band, sex, chest pain, QT drugs) sharpens the differential; skipping it never blocks analysis.

## Flow 2 — Processing (same route, replaces content)

```
Detecting leads      ✓  412 ms   12 leads · 25 mm/s · 10 mm/mV
Digitising           ✓  980 ms   4 812 samples/lead · grid pitch 4.1 px/mm
Analysing            ●  1.3 s    743 features · 5 superclasses · 38 rules
Building report      ○  —        ──────────────────────────────
[scanning beam over the ECG preview]     Skeleton: measurements being filled in
```
- Skeleton loaders mirror the final layout exactly (no layout shift on arrival).
- Each step shows measured facts, not generic spinners — this is the trust-building moment.
- If a step fails: the step turns red with an icon, a plain-language reason, and a **Retry** / **Use different file** action. A hard failure never discards the uploaded file.

## Flow 3 — Report (`/report/[id]`)

Desktop ≥1024 px:
```
┌─ ⛔ URGENT  Possible acute inferior injury pattern · V2–V4 hyperacute T  [Acknowledge] ┐
├───────────────────────────────────┬──────────────────────────────────────────────────┤
│  Original (collapsible, 34%)      │  HR 78 bpm   PR 168 ms   QRS 96 ms   QTc 431 ms  │
│  ┌─────────────────────────────┐  │  Axis +62°   ─────────────────────────────────── │
│  │ paper / digitised overlay   │  │  FINDINGS                                        │
│  │ [grid] [overlay] [highlight]│  │  ● Inferior ST elevation     High · II III aVF    │
│  └─────────────────────────────┘  │    "ST is 1.4 mm high 60 ms after QRS…" [see beats]│
│  Lead:  II  III  aVF  V2 ▾        │  ● Hyperacute T, V2–V4        Moderate · V2 V3 V4 │
│  ┌─────────────────────────────┐  │  ● Sinus rhythm               High    · II        │
│  │  Ⅱ zoomed  ◀── 168 ms ──▶   │  │  DIFFERENTIAL / NEXT STEPS                        │
│  │  caliper: 168 ms · 0.12 mV  │  │  …                                                │
│  └─────────────────────────────┘  │  [ Download PDF ]  [ Share link ]  [ Copy summary ]│
│                                   │  Decision support only · v0.1.0 · model sha 8b2c…  │
└───────────────────────────────────┴──────────────────────────────────────────────────┘
```
- **Tap 3 = "Analyse"** → report opens. Acknowledge, lead chips, caliper and PDF are all *after* the answer; none is required to read it.
- Mobile: report first (measurements + findings), sticky bottom bar with [Waveform] [PDF] [Share]; the lead picker replaces the split view. Caliper works with two taps on the waveform.
- Tapping a lead chip scrolls the waveform to that lead, isolates it, and highlights the beats named by the finding. Tapping a beat marker zooms to that beat.
- Every number is citable: "PR 168 ms · beat 7 of 10 · caliper confirmed".

## Flow 4 — Share & PDF
- **Share**: creates a signed, expiring, revocable link (default 24 h). A modal states exactly what will be shared ("report + digitised waveform, no image, no identifiers") before the link is minted. Copy + QR for ward handover.
- **PDF**: A4, red-flag banner at the top, calibration values, measurements table with reference ranges, findings with lead/beat attribution, differential, next steps, evidence appendix (quality score, model version, AUROC of the model on the PTB-XL test fold), and the safety footer. Greyscale-safe.

---

## Error & edge states (all designed, none is a blank screen)

| State | Screen behaviour |
|---|---|
| Unsupported type | Inline error under the drop zone + list of accepted formats; file rejected before upload |
| Image quality score < 0.45 | Report refuses: quality card with the failing criteria and a re-shoot checklist (fill the frame, avoid flash, flatten the paper, include the calibration pulse) |
| Fewer than 8 leads detected | Partial-read mode: analyses available leads, marks the rest "not readable", and caps confidence at Moderate |
| Lead labels unreadable | Asks the clinician to assign the 12 leads with a 3-tap mapping sheet (I, II, III, aVR/aVL/aVF, V1–V6) |
| No digitsable signal | Clear rejection + "upload the raw file (.dat/.hea, .edf, .csv) if you have it" |
| Rhythm too noisy / leads off | Abstains with a reason; shows what *is* measurable (e.g. rate only) |
| Low confidence on a critical class | Shown as "Cannot exclude — needs clinician review", never hidden |
| Network / server error | Retry with the staged file preserved; offline mode still allows the local device preview |

## Language & theme
- EN / हिं toggle in the header, persisted; `lang` attribute switches; clinical terms keep their English abbreviation with a Hindi gloss on first use (e.g. "QTc (दीर्घीकृत QT)").
- Light/dark follows `prefers-color-scheme` until the user overrides; both themes are contrast-checked (see design system §1).
