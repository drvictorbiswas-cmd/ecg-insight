export type Severity = "critical" | "warning" | "info" | "normal";

export interface Finding {
  id: string;
  title_en: string;
  title_hi: string;
  severity: Severity;
  confidence: number;
  confidence_band: "high" | "moderate" | "low" | "abstain";
  leads: string[];
  beats: number[];
  why_en: string;
  why_hi: string;
  detail_en: string;
  detail_hi: string;
  evidence: Record<string, unknown>;
  actions_en: string[];
  actions_hi: string[];
  source: string;
}

export interface QualityIssue {
  code: string;
  severity: "blocker" | "major" | "minor";
  message_en: string;
  message_hi: string;
  hint_en?: string | null;
}

export interface Measurement {
  hr_bpm: number;
  rr_ms: number | null;
  rr_cv: number;
  pnn50: number;
  pr_ms: number | null;
  qrs_ms: number;
  qt_ms: number;
  qtc_ms: number;
  qtc_formulas: Record<string, number>;
  qt_lead: string | null;
  axis_deg: number | null;
  axis_category: string;
  n_beats: number;
  rhythm: Rhythm;
  per_lead: Record<string, LeadMetrics>;
  lvh: Record<string, number | boolean>;
  noise: Record<string, number>;
}

export interface LeadMetrics {
  r_amp_mv: number;
  s_amp_mv: number;
  q_amp_mv: number;
  q_duration_ms: number;
  st_j_mv: number;
  st60_mv: number;
  t_amp_mv: number;
  t_polarity: "positive" | "negative" | "flat";
  r_peak_time_ms: number;
  rs_ratio: number | null;
  noise_mv: number;
}

export interface Rhythm {
  label: string;
  codes: string[];
  confidence: number;
  irregular: boolean;
  p_waves: boolean;
  ectopic_beats: number;
}

export interface WaveformPayload {
  fs: number;
  duration_s: number;
  lead_order: string[];
  leads: Record<string, (number | null)[]>;
  r_peaks_ms: number[];
  median_beat: {
    t_ms?: number[];
    leads?: Record<string, number[]>;
    qrs_onset_ms: number;
    qrs_offset_ms: number;
  };
  lead_boxes: Record<string, { x: number; y: number; w: number; h: number; coverage: number }>;
  preview_data_url: string | null;
  mm_per_mv: number;
  mm_per_s: number;
  layout: string | null;
}

export interface DifferentialItem {
  label_en: string;
  label_hi: string;
  probability: number;
  band: string;
  basis: "model" | "rule";
  rationale_en: string;
  rationale_hi: string;
}

export interface RedFlag {
  present: boolean;
  level: "critical" | "warning" | "normal";
  title_en: string;
  title_hi: string;
  detail_en: string;
  detail_hi: string;
  finding_ids: string[];
  advice_en: string;
  advice_hi: string;
}

export interface Report {
  id: string;
  created_at: string;
  status: "ok" | "needs_better_recording";
  source: {
    label: string;
    file_hash: string;
    phi_redacted: boolean;
    kind: string;
    duration_s: number;
    sampling_hz: number;
    n_leads: number;
    leads_present: string[];
    leads_missing: string[];
    layout: string | null;
    fidelity: number;
    page: number | null;
    notes: string[];
  };
  quality: {
    score: number;
    accepted: boolean;
    threshold: number;
    issues: QualityIssue[];
    metrics: Record<string, number | string | string[] | Record<string, unknown>>;
    retake_advice: string[];
  };
  calibration: {
    mm_per_mv: number;
    mm_per_s: number;
    px_per_mm: number | null;
    source: string;
    calibration_pulse_mv: number | null;
    notes: string[];
  };
  measurements: Measurement;
  rhythm: Rhythm;
  findings: Finding[];
  red_flag: RedFlag;
  differential: DifferentialItem[];
  next_steps: { en: string; hi: string }[];
  waveform: WaveformPayload;
  beats: { index: number; r_ms: number; rr_ms: number | null; premature: boolean; template_corr: number }[];
  evidence: {
    ruleset_version: string;
    model: { name: string; version: string; trained: boolean; note?: string; metrics?: Record<string, unknown> };
    model_probabilities: Record<string, number>;
    n_features: number;
    provenance_hash: string;
    quality_score: number;
    measurement_provenance: Record<string, string>;
    digitisation: { px_per_mm: number | null; deskew_deg: number | null; lead_boxes: number };
    timings?: Record<string, number>;
  };
  disclaimer: { en: string; hi: string };
}
