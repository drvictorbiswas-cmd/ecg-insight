# ECG Insight — Design System

**Feel:** calm, trustworthy, premium-clinical. Reads like a well-printed journal, behaves like calibrated instrumentation.
Every visual decision below exists to answer one of two questions a doctor has in the first two seconds: *"can I trust this?"* and *"what do I do now?"*

---

## 1. Colour

### 1.1 Clinical semantic scale (the only colours allowed to carry urgency)

| Token | Light | Dark | Meaning | Contrast on `surface` |
|---|---|---|---|---|
| `--clinical-ok` | `#0F7B5F` | `#3DD9A8` | No red flag / normal range | 4.9:1 (L) · 8.4:1 (D) |
| `--clinical-info` | `#1D4ED8` | `#93B4FF` | Informational finding | 6.4:1 · 8.9:1 |
| `--clinical-watch` | `#9A5B00` | `#F5B94D` | Abnormal, routine follow-up | 5.2:1 · 10.1:1 |
| `--clinical-urgent` | `#B4231F` | `#FF8A85` | Time-critical / red flag | 5.9:1 · 7.1:1 |
| `--clinical-unknown` | `#4A5260` | `#B4BDCB` | Low confidence / abstain | 7.7:1 · 8.2:1 |

**Rule — never colour alone.** Every severity is a trio: `icon + text label + colour`. The label is always present in the DOM (`role="status"` for banners), so colour-blind and greyscale-printed users get identical information. The PDF prints the same trio in greyscale.

### 1.2 Brand & surfaces

| Token | Light | Dark | Use |
|---|---|---|---|
| `--bg` | `#F6F7F9` | `#0A0E14` | App background (soft gradient wash, see 1.4) |
| `--surface` | `#FFFFFF` | `#111722` | Cards, panels |
| `--surface-glass` | `rgba(255,255,255,0.72)` | `rgba(23,31,44,0.62)` | Frosted panels (`backdrop-blur: 20px`, 1px inner white 8% border) |
| `--border` | `#E2E6EC` | `#242E3D` | Hairlines, 1px |
| `--text` | `#0D1520` | `#EEF2F7` | Primary text |
| `--text-muted` | `#56606F` | `#9AA6B6` | Secondary, **never below 4.5:1** |
| `--accent` | `#0B6B5B` | `#39D3AE` | Primary action, trace highlight |
| `--accent-soft` | `#E7F4F0` | `#0E2A26` | Accent washed background |
| `--grid-major` | `#E8C9C9` | `#3A2A2E` | ECG 5 mm grid |
| `--grid-minor` | `#F3E1E1` | `#2A2024` | ECG 1 mm grid |
| `--wave` | `#0D1520` | `#E8EEF6` | Digitised waveform |
| `--wave-overlay` | `#0B6B5B` | `#39D3AE` | Extracted-overlay trace |

Accent is a deep clinical teal, not medical blue and not alarm red: it reads as *instrument*, and it leaves red free to mean one thing only.

### 1.3 Data palette (charts, confidence bars, per-lead categories)
`#0B6B5B`, `#3E7CB1`, `#8E6BC8`, `#C08A2E`, `#B2555A`, `#5C7C6F` — max 6 series, all ≥4.5:1 on both themes when used for text; as fills, always paired with a pattern or label.

### 1.4 Gradients & glass
- Page wash: radial `--accent` at 6% top-left over `--bg`, 60% viewport, static (no animated background).
- Glass panel: `--surface-glass` + `backdrop-filter: blur(20px) saturate(140%)` + `box-shadow: 0 1px 0 rgba(255,255,255,.6) inset, 0 18px 48px -24px rgba(9,20,32,.28)`.
- Glass is only used for **floating** layers (upload zone, toolbar, sheet). Content that must be read precisely (report body, measurements) sits on opaque `--surface` — glass over waveforms harms contrast.

---

## 2. Typography

| Role | Family | Size / line / weight | Notes |
|---|---|---|---|
| Display (hero) | `Söhne`→fallback `Inter Tight` | 44/48 (mobile 32/36) · 600 · `-0.02em` | One per screen |
| H1 | Inter Tight | 30/36 · 600 | Report title |
| H2 | Inter | 20/28 · 600 | Section: Measurements, Findings |
| Body | Inter | 15/24 · 400 | 66 characters max measure |
| Clinical value | `IBM Plex Mono` | 14/20 · 500 · `tabular-nums` | Every number: HR, PR, QTc, mV, ms. Monospace = digits don't reflow when they update |
| Caption / label | Inter | 12/16 · 500 · `0.02em` | Units, lead names, timestamps |
| Devanagari | `Noto Sans Devanagari` | mirrors body scale | Hindi must not be a fallback-font accident |

Numerals are **tabular everywhere** so a live-updating QTc never jitters. Units are always attached with a thin space: `420 ms`, `25 mm/s`, `10 mm/mV`, `1.2 mV`.

---

## 3. Spacing, radius, elevation
- 4 px base scale: 4, 8, 12, 16, 24, 32, 48, 64. Card padding 20–24 px; section gap 32 px.
- Radius: `8px` controls, `14px` cards, `20px` sheets/dialogs, `999px` pills and the severity chip.
- Elevation is *directional* (soft, downward, teal-tinted shadow), never a grey blur. Maximum 2 levels: resting card, floating layer.

---

## 4. Motion rules

Motion here is **causal, not decorative**: it shows where data came from and what changed. Tokens:

| Token | Value | Used for |
|---|---|---|
| `--ease-standard` | `cubic-bezier(0.22, 1, 0.36, 1)` | Entrances, layout, reveals |
| `--ease-exit` | `cubic-bezier(0.4, 0, 1, 1)` | Dismissals |
| `--dur-micro` | 200 ms | Hover, press, chip toggle, caliper handle |
| `--dur-base` | 280 ms | Panel swap, lead zoom open, step timeline advance |
| `--dur-page` | 400 ms | Stage transition (upload → processing → report), hero settle |
| `--dur-trace` | 1600 ms, once | Hero ECG draws itself (`pathLength` 0→1), then loops with a 6 s pause |

Rules:
1. **Nothing exceeds 400 ms** except the one-time hero trace and the analysis progress beam (which is honest progress, not decoration).
2. Animate **opacity + transform only** (GPU-safe); never animate `width`, `top`, or box-shadow on scroll.
3. **Reduced motion**: `prefers-reduced-motion` drops to a 0 ms fade; the hero trace renders fully drawn; the scanning beam becomes a static striped border. No information is ever conveyed by motion alone.
4. Exit faster than enter (200 ms vs 280 ms) so the app feels responsive under repeated use.
5. Findings list staggers 40 ms per row, **max 4 rows staggered**, then the rest appear together — a 20-finding report must not take 800 ms to read.
6. No parallax, no autoplaying video, no looping shimmer on real content. Skeletons shimmer only while genuinely loading.

---

## 5. Components

| Component | Contract |
|---|---|
| **Severity banner** | Icon + label + one sentence. `role="status"`, `aria-live="polite"`. Red flag variant is full-width, 96 px tall, sticky at top of report until acknowledged. |
| **Upload zone** | 260 px min-height, drag-hover raises border to accent + 2% accent fill. Accepts drop, paste (`⌘V` from a phone screenshot) and camera capture (`capture="environment"`). Scanning beam sweeps top→bottom over the preview at 1.6 s while hashing/uploading. |
| **Step timeline** | 4 steps: Detect leads → Digitise → Analyse → Report. Each has `pending/running/done/failed` + elapsed ms, and a one-line sub-status ("12 leads found · 25 mm/s · 10 mm/mV"). Failed steps expand into the reason. |
| **Measurement tile** | Label, value in mono, unit, reference range, and a subtle in-range/out-of-range bar. Out-of-range uses icon + colour, not colour alone. |
| **Finding card** | Title, confidence pill, "why" (≤2 lines), lead chips (tap to focus that lead), beat markers (tap to jump), severity rail on the left edge matching `--clinical-*`. |
| **Waveform canvas** | 12-lead stack with 5 mm/1 mm grid, digitised overlay, per-finding highlight. Pointer-drag zoom, wheel/pinch, tap a lead to isolate. 60 fps; DPR-aware; renders at 25 mm/s × 10 mm/mV by default with the *measured* calibration shown in the header. |
| **Caliper** | Two draggable handles on the zoomed lead; reads Δt in ms and ΔmV, plus instantaneous HR (60000/Δt). "Use this measurement" writes it into the report as a clinician override with attribution. |
| **Confidence pill** | 4 bands: High ≥0.80, Moderate 0.60–0.79, Low 0.40–0.59, Abstain <0.40. Band name always spelled out. Calibrated probability shown on long-press / in the PDF appendix. |

---

## 6. Accessibility (WCAG 2.2 AA baseline)
- Text ≥4.5:1, UI boundaries ≥3:1, focus ring `2px --accent` + `2px` offset, never removed.
- Full keyboard path: drop zone is a real `<input type=file>` inside a `<label>`; lead chips are buttons; canvas has an accessible table fallback (per-lead measurements) and arrow-key caliper nudging (±1 px).
- Touch targets ≥44×44 px; the caliper handles have 44 px invisible hit areas.
- Live regions announce pipeline stage and red-flag appearance. `lang` switches to `hi` with the Hindi toggle so screen readers use the right voice.
- Report is fully usable at 320 px width and at 200% zoom (single column, split view becomes stacked with a lead picker).

---

## 7. Layout system
- Mobile-first: 1 column ≤ 640 px, 8-col grid 640–1024, 12-col ≥ 1024. Max content width 1180 px.
- Results split view ≥ 1024 px: waveform (left, 62%) · report (right, 38%, independently scrollable, sticky header). Below 1024 the two become tabs with the *report* first, because the answer comes before the evidence at small sizes.
- Safe-area insets respected on iOS; the upload CTA sits above the home indicator.
