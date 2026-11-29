"use client";

import { AnimatePresence, motion } from "framer-motion";
import { useMemo, useState } from "react";
import { useI18n } from "@/lib/i18n";
import type { Finding, Report, Severity } from "@/lib/types";
import { ConfidencePill, SectionTitle, SeverityIcon, severityStyles } from "./chrome";
import { LeadCaliper, OriginalPhoto, TwelveLead } from "./waveform";
import { Spinner } from "./upload";

const REFERENCE: Record<string, { min: number; max: number; unit: string; labelKey: string; domain: [number, number] }> = {
  hr_bpm: { min: 60, max: 100, unit: "bpm", labelKey: "hr", domain: [30, 180] },
  pr_ms: { min: 120, max: 200, unit: "ms", labelKey: "pr", domain: [80, 320] },
  qrs_ms: { min: 60, max: 110, unit: "ms", labelKey: "qrs", domain: [50, 200] },
  qt_ms: { min: 350, max: 450, unit: "ms", labelKey: "qt", domain: [250, 600] },
  qtc_ms: { min: 350, max: 460, unit: "ms", labelKey: "qtc", domain: [300, 560] },
  axis_deg: { min: -30, max: 90, unit: "°", labelKey: "axis", domain: [-120, 220] },
};

function inRange(key: string, value: number): boolean {
  const ref = REFERENCE[key];
  if (!ref) return true;
  return value >= ref.min && value <= ref.max;
}

function MeasureTile({ id, value }: { id: string; value: number | null }) {
  const { t } = useI18n();
  const ref = REFERENCE[id];
  if (!ref) return null;
  if (value === null || Number.isNaN(value)) {
    return (
      <div className="rounded-xl border border-line bg-surface-2 p-2.5">
        <div className="text-[10px] font-medium uppercase tracking-wide text-muted">{t(ref.labelKey)}</div>
        <div className="num mt-1 text-lg font-semibold text-muted">—</div>
        <div className="text-[10px] text-muted">{t("confidenceAbstain")}</div>
      </div>
    );
  }
  const ok = inRange(id, value);
  const [d0, d1] = ref.domain;
  const pct = Math.min(100, Math.max(0, ((value - d0) / (d1 - d0)) * 100));
  const lo = ((ref.min - d0) / (d1 - d0)) * 100;
  const hi = ((ref.max - d0) / (d1 - d0)) * 100;
  return (
    <div className="rounded-xl border border-line bg-surface p-2.5">
      <div className="flex items-center justify-between gap-1">
        <span className="text-[10px] font-medium uppercase tracking-wide text-muted">{t(ref.labelKey)}</span>
        <span className={`inline-flex items-center gap-0.5 text-[10px] font-medium ${ok ? "text-ok" : "text-watch"}`}>
          {ok ? (
            <svg viewBox="0 0 12 12" className="h-2.5 w-2.5" fill="none" aria-hidden="true">
              <path d="m2 6.2 2.4 2.4L10 3.4" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />
            </svg>
          ) : (
            <svg viewBox="0 0 12 12" className="h-2.5 w-2.5" fill="none" aria-hidden="true">
              <path d="M6 2.4v4" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" />
              <circle cx="6" cy="9.2" r="0.8" fill="currentColor" />
            </svg>
          )}
          {ok ? "ref" : "out"}
        </span>
      </div>
      <div className="mt-1 flex items-baseline gap-1">
        <span className="num text-[19px] font-semibold leading-none text-ink">{value.toFixed(0)}</span>
        <span className="text-[10px] text-muted">{ref.unit}</span>
      </div>
      <div className="relative mt-2 h-1 rounded-full bg-line">
        <div className="absolute inset-y-0 rounded-full bg-ok/35" style={{ left: `${lo}%`, width: `${Math.max(0, hi - lo)}%` }} />
        <div
          className={`absolute -top-[3px] h-[7px] w-[7px] -translate-x-1/2 rounded-full border-2 border-surface ${ok ? "bg-ok" : "bg-watch"}`}
          style={{ left: `${pct}%` }}
        />
      </div>
      <div className="mt-1 font-mono text-[9px] text-muted">
        {ref.min}–{ref.max}
      </div>
    </div>
  );
}

function FindingCard({
  finding,
  active,
  onFocus,
  onShowBeats,
}: {
  finding: Finding;
  active: boolean;
  onFocus: () => void;
  onShowBeats: () => void;
}) {
  const { t, pick } = useI18n();
  const style = severityStyles[finding.severity as Severity] ?? severityStyles.info;
  return (
    <motion.li
      layout="position"
      initial={{ opacity: 0, y: 6 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.28, ease: [0.22, 1, 0.36, 1] }}
      className={`relative overflow-hidden rounded-xl border bg-surface p-3 pl-4 transition-colors ${active ? "border-accent/60" : "border-line"}`}
    >
      <span className={`absolute inset-y-0 left-0 w-[3px] ${style.rail}`} aria-hidden="true" />
      <button onClick={onFocus} className="block w-full text-left">
        <div className="flex items-start gap-2">
          <span className={`mt-0.5 ${style.text}`}>
            <SeverityIcon severity={finding.severity} />
          </span>
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-1.5">
              <h3 className="text-[13px] font-semibold leading-snug text-ink">{pick(finding.title_en, finding.title_hi)}</h3>
              {finding.source === "model" && (
                <span className="rounded border border-info/30 bg-info/10 px-1 py-px text-[9px] font-medium uppercase tracking-wide text-info">
                  {t("modelSignal")}
                </span>
              )}
            </div>
            <p className="mt-1 text-[12px] leading-relaxed text-muted">{pick(finding.why_en, finding.why_hi)}</p>
          </div>
        </div>
      </button>
      <div className="mt-2 flex flex-wrap items-center gap-1.5 pl-6">
        <ConfidencePill band={finding.confidence_band} value={finding.confidence} />
        {finding.leads.slice(0, 6).map((lead) => (
          <button
            key={lead}
            onClick={onFocus}
            className="rounded-md border border-line bg-surface-2 px-1.5 py-0.5 font-mono text-[10px] font-medium text-ink transition-colors hover:border-accent/50 hover:bg-accent-soft"
            aria-label={pick(`Show lead ${lead}`, `लीड ${lead} दिखाएँ`)}
          >
            {lead}
          </button>
        ))}
        {finding.beats.length > 0 && (
          <button onClick={onShowBeats} className="ml-auto text-[10px] font-medium text-accent hover:underline">
            {pick(`beats ${finding.beats.slice(0, 5).join(", ")}${finding.beats.length > 5 ? "…" : ""}`, `बीट ${finding.beats.slice(0, 5).join(", ")}`)}
          </button>
        )}
      </div>
    </motion.li>
  );
}

function RedFlag({ report }: { report: Report }) {
  const { t, pick } = useI18n();
  const [acked, setAcked] = useState(false);
  const flag = report.red_flag;
  if (!flag.present) {
    return (
      <div className="flex items-center gap-2 rounded-xl border border-ok/30 bg-ok/8 px-3 py-2 text-[12px] text-ok" role="status">
        <SeverityIcon severity="normal" />
        <span className="font-medium">{pick(flag.title_en, flag.title_hi)}</span>
        <span className="hidden text-muted sm:inline">— {pick(flag.detail_en, flag.detail_hi)}</span>
      </div>
    );
  }
  const critical = flag.level === "critical";
  return (
    <AnimatePresence initial={false}>
      <motion.div
        layout
        className={`relative overflow-hidden rounded-xl border ${
          critical ? "border-urgent/40 bg-urgent/8" : "border-watch/40 bg-watch/8"
        }`}
        role="status"
        aria-live="polite"
      >
        <div className={`flex flex-wrap items-center gap-2 px-3.5 py-3 ${critical ? "text-urgent" : "text-watch"}`}>
          <span className={critical ? "pulse-ring relative inline-flex rounded-full" : "relative inline-flex"}>
            <SeverityIcon severity={critical ? "critical" : "warning"} className="h-5 w-5" />
          </span>
          <span className="text-[10px] font-bold uppercase tracking-[0.14em]">{critical ? t("critical") : t("warning")}</span>
          <span className="text-[13px] font-semibold text-ink">{pick(flag.title_en, flag.title_hi)}</span>
          <button
            onClick={() => setAcked((a) => !a)}
            className="ml-auto rounded-lg border border-line bg-surface px-2 py-1 text-[11px] font-medium text-ink transition-colors hover:bg-accent-soft"
          >
            {acked ? t("acknowledged") : t("acknowledge")}
          </button>
        </div>
        <AnimatePresence initial={false}>
          {!acked && (
            <motion.div
              initial={{ height: 0, opacity: 0 }}
              animate={{ height: "auto", opacity: 1 }}
              exit={{ height: 0, opacity: 0 }}
              transition={{ duration: 0.28, ease: [0.22, 1, 0.36, 1] }}
              className="overflow-hidden"
            >
              <p className="border-t border-line/60 px-3.5 py-2.5 text-[12px] leading-relaxed text-ink/90">
                {pick(flag.detail_en, flag.detail_hi)}
              </p>
              <p className="px-3.5 pb-3 text-[11px] font-medium text-muted">{pick(flag.advice_en, flag.advice_hi)}</p>
            </motion.div>
          )}
        </AnimatePresence>
      </motion.div>
    </AnimatePresence>
  );
}

export function ReportView({
  report,
  onNew,
  onCreateShare,
  shareUrl,
  sharing,
}: {
  report: Report;
  onNew: () => void;
  onCreateShare: () => void;
  shareUrl: string | null;
  sharing: boolean;
}) {
  const { t, pick } = useI18n();
  const [selectedLead, setSelectedLead] = useState<string>("II");
  const [highlightBeats, setHighlightBeats] = useState<number[]>([]);
  const [activeFinding, setActiveFinding] = useState<string | null>(null);
  const [view, setView] = useState<"digitised" | "original" | "overlay">(report.waveform.preview_data_url ? "original" : "digitised");
  const [mobileTab, setMobileTab] = useState<"report" | "waveform">("report");
  const [copied, setCopied] = useState(false);

  const hasPreview = Boolean(report.waveform.preview_data_url);
  const leads = report.waveform.lead_order;
  const findings = report.findings;
  const criticalCount = findings.filter((f) => f.severity === "critical").length;

  const leadOptions = useMemo(() => (leads.length ? leads : ["II"]), [leads]);
  const activeFind = findings.find((f) => f.id === activeFinding) ?? null;

  const focusFinding = (f: Finding) => {
    setActiveFinding(f.id);
    if (f.leads.length) setSelectedLead(f.leads[0]);
    setHighlightBeats(f.beats);
  };

  const share = async () => {
    onCreateShare();
    if (shareUrl) {
      try {
        await navigator.clipboard.writeText(shareUrl);
        setCopied(true);
        setTimeout(() => setCopied(false), 1800);
      } catch {
        /* clipboard blocked */
      }
    }
  };

  return (
    <div className="relative z-10 mx-auto max-w-[1180px] px-4 pb-10 pt-5 sm:px-6">
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <span className="inline-flex items-center gap-1.5 rounded-full border border-line bg-surface px-2.5 py-1 text-[11px] text-muted">
          <span className="h-1.5 w-1.5 rounded-full bg-accent" />
          {t("reportFor")} <span className="num text-ink">{report.id}</span>
        </span>
        <span className="rounded-full border border-line bg-surface px-2.5 py-1 text-[11px] text-muted">
          {report.source.kind.toUpperCase()} · {report.source.duration_s}s · {report.measurements.n_beats} {t("beats")}
        </span>
        {(report.source.kind === "image" || report.source.kind === "pdf") && report.source.fidelity < 0.8 && (
          <span className="rounded-full border border-watch/35 bg-watch/10 px-2.5 py-1 text-[11px] text-watch">
            {pick(
              "Digitised from paper — measurements carry calibration uncertainty",
              "कागज़ से डिजिटाइज़ — माप में अंशांकन अनिश्चितता",
            )}
          </span>
        )}
        {report.source.phi_redacted && (
          <span className="rounded-full border border-ok/30 bg-ok/10 px-2.5 py-1 text-[11px] text-ok">
            {pick("PHI redacted", "पहचान छिपाई गई")}
          </span>
        )}
        <div className="ml-auto flex flex-wrap items-center gap-2">
          <a
            href={`/api/backend/report/${report.id}/pdf`}
            target="_blank"
            rel="noreferrer"
            className="inline-flex items-center gap-1.5 rounded-lg border border-line bg-surface px-2.5 py-1.5 text-[11px] font-medium text-ink transition-colors hover:bg-accent-soft"
          >
            <svg viewBox="0 0 16 16" className="h-3.5 w-3.5" fill="none" aria-hidden="true">
              <path d="M8 2.4v7.2M5.2 7.2 8 10l2.8-2.8" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" strokeLinejoin="round" />
              <path d="M2.8 11.6v1.2c0 .6.4 1 1 1h8.4c.6 0 1-.4 1-1v-1.2" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" />
            </svg>
            {t("downloadPdf")}
          </a>
          <button
            onClick={share}
            disabled={sharing}
            className="inline-flex items-center gap-1.5 rounded-lg bg-accent px-2.5 py-1.5 text-[11px] font-semibold text-on-accent transition-transform hover:-translate-y-0.5 disabled:opacity-60"
          >
            {sharing ? <Spinner /> : null}
            {copied ? t("copied") : t("share")}
          </button>
          <button onClick={onNew} className="rounded-lg border border-line bg-surface px-2.5 py-1.5 text-[11px] font-medium text-ink hover:bg-accent-soft">
            {t("newAnalysis")}
          </button>
        </div>
      </div>

      <RedFlag report={report} />

      {shareUrl && (
        <div className="mt-2 flex flex-wrap items-center gap-2 rounded-xl border border-info/30 bg-info/8 px-3 py-2 text-[11px]">
          <span className="font-medium text-info">{t("shareLinkReady")}</span>
          <input
            readOnly
            value={shareUrl}
            className="min-w-0 flex-1 rounded border border-line bg-surface px-2 py-1 font-mono text-[10px] text-ink"
            aria-label={t("shareTitle")}
          />
          <button onClick={share} className="rounded border border-line bg-surface px-2 py-1 font-medium text-ink">
            {copied ? t("copied") : t("copy")}
          </button>
        </div>
      )}

      <div className="mt-3 flex gap-1 rounded-lg border border-line bg-surface p-1 lg:hidden" role="tablist">
        {(["report", "waveform"] as const).map((tab) => (
          <button
            key={tab}
            role="tab"
            aria-selected={mobileTab === tab}
            onClick={() => setMobileTab(tab)}
            className={`flex-1 rounded-md px-2 py-1.5 text-xs font-medium transition-colors ${
              mobileTab === tab ? "bg-accent text-on-accent" : "text-muted hover:text-ink"
            }`}
          >
            {tab === "report" ? t("findings") : t("digitised")}
          </button>
        ))}
      </div>

      <div className="mt-3 grid gap-4 lg:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)]">
        {/* ----------------------------- evidence panel ----------------------------- */}
        <div className={`space-y-3 ${mobileTab === "waveform" ? "" : "hidden lg:block"}`}>
          {!report.quality.accepted && (
            <div className="rounded-xl border border-watch/40 bg-watch/8 p-3">
              <div className="flex items-center gap-2 text-watch">
                <SeverityIcon severity="warning" />
                <h3 className="text-[13px] font-semibold text-ink">{t("qualityBlocked")}</h3>
                <span className="num ml-auto text-[11px]">{Math.round(report.quality.score * 100)}%</span>
              </div>
              <ul className="mt-2 space-y-1 text-[12px] text-muted">
                {report.quality.issues.slice(0, 4).map((i) => (
                  <li key={i.code} className="flex gap-1.5">
                    <span className="mt-1.5 h-1 w-1 shrink-0 rounded-full bg-watch" />
                    <span>{pick(i.message_en, i.message_hi)}</span>
                  </li>
                ))}
              </ul>
              {report.quality.retake_advice.length > 0 && (
                <div className="mt-2 rounded-lg border border-line bg-surface p-2">
                  <p className="text-[10px] font-semibold uppercase tracking-wide text-muted">{t("qualityAdvice")}</p>
                  <ul className="mt-1 list-inside list-disc text-[11px] text-ink">
                    {report.quality.retake_advice.map((a) => (
                      <li key={a}>{a}</li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          )}

          <div className="card overflow-hidden">
            <div className="flex flex-wrap items-center gap-1 border-b border-line px-2 py-1.5">
              {hasPreview &&
                (["original", "overlay", "digitised"] as const).map((v) => (
                  <button
                    key={v}
                    onClick={() => setView(v)}
                    className={`rounded-md px-2 py-1 text-[11px] font-medium capitalize transition-colors ${
                      view === v ? "bg-accent text-on-accent" : "text-muted hover:text-ink"
                    }`}
                  >
                    {t(v === "digitised" ? "digitised" : v === "original" ? "original" : "overlay")}
                  </button>
                ))}
              <label className="ml-auto flex items-center gap-1.5 text-[10px] text-muted">
                {t("lead")}
                <select
                  value={selectedLead}
                  onChange={(e) => setSelectedLead(e.target.value)}
                  className="rounded border border-line bg-surface px-1.5 py-1 font-mono text-[10px] text-ink"
                  aria-label={t("lead")}
                >
                  {leadOptions.map((l) => (
                    <option key={l} value={l}>
                      {l}
                    </option>
                  ))}
                </select>
              </label>
            </div>

            <div className="p-2">
              {view === "digitised" || !hasPreview ? (
                <TwelveLead waveform={report.waveform} selectedLead={selectedLead} onSelectLead={setSelectedLead} highlightBeats={highlightBeats} />
              ) : (
                <OriginalPhoto
                  src={report.waveform.preview_data_url as string}
                  boxes={report.waveform.lead_boxes}
                  waveform={report.waveform}
                  mode={view === "overlay" ? "overlay" : "original"}
                  highlightLeads={activeFind?.leads}
                />
              )}
            </div>

            <div className="border-t border-line p-2">
              <div className="mb-1 flex items-center justify-between px-1">
                <span className="text-[10px] font-semibold uppercase tracking-[0.12em] text-muted">
                  {t("caliper")} · {selectedLead}
                </span>
                {activeFind && (
                  <button onClick={() => setHighlightBeats([])} className="text-[10px] text-accent hover:underline">
                    {pick("clear highlight", "हाइलाइट हटाएँ")}
                  </button>
                )}
              </div>
              <LeadCaliper waveform={report.waveform} lead={selectedLead} highlightBeats={highlightBeats} />
            </div>
          </div>

          <div className="card p-3">
            <SectionTitle
              right={<span className="text-[10px] text-muted">{pick("measured on the median beat", "मध्य बीट पर मापा गया")}</span>}
            >
              {t("measurements")}
            </SectionTitle>
            <div className="grid grid-cols-3 gap-2 sm:grid-cols-6">
              <MeasureTile id="hr_bpm" value={report.measurements.hr_bpm} />
              <MeasureTile id="pr_ms" value={report.measurements.pr_ms} />
              <MeasureTile id="qrs_ms" value={report.measurements.qrs_ms} />
              <MeasureTile id="qt_ms" value={report.measurements.qt_ms} />
              <MeasureTile id="qtc_ms" value={report.measurements.qtc_ms} />
              <MeasureTile id="axis_deg" value={report.measurements.axis_deg} />
            </div>
            <div className="mt-2 grid gap-2 sm:grid-cols-2">
              <div className="rounded-lg border border-line bg-surface-2 p-2.5">
                <div className="text-[10px] font-medium uppercase tracking-wide text-muted">{t("rhythm")}</div>
                <div className="mt-0.5 text-[12px] font-medium text-ink">{report.rhythm.label}</div>
                <div className="mt-1 flex items-center gap-2">
                  <span className="num text-[10px] text-muted">
                    RR {report.measurements.rr_ms ? `${report.measurements.rr_ms.toFixed(0)} ms` : "—"} · CV{" "}
                    {report.measurements.rr_cv.toFixed(2)}
                  </span>
                  <ConfidencePill band={report.rhythm.confidence >= 0.8 ? "high" : report.rhythm.confidence >= 0.6 ? "moderate" : "low"} value={report.rhythm.confidence} />
                </div>
              </div>
              <div className="rounded-lg border border-line bg-surface-2 p-2.5">
                <div className="text-[10px] font-medium uppercase tracking-wide text-muted">QTc formulas</div>
                <div className="mt-1 grid grid-cols-2 gap-x-3 gap-y-0.5 font-mono text-[10px] text-muted">
                  {Object.entries(report.measurements.qtc_formulas).map(([k, v]) => (
                    <span key={k} className="flex justify-between">
                      <span className="capitalize">{k.slice(0, 5)}</span>
                      <span className="text-ink">{v.toFixed(0)}</span>
                    </span>
                  ))}
                </div>
              </div>
            </div>
          </div>
        </div>

        {/* ------------------------------- report column ------------------------------ */}
        <div className={`space-y-3 ${mobileTab === "report" ? "" : "hidden lg:block"}`}>
          <div className="card p-3">
            <SectionTitle
              right={
                <span className="flex items-center gap-1 text-[10px] text-muted">
                  <span className={`h-1.5 w-1.5 rounded-full ${criticalCount ? "bg-urgent" : "bg-ok"}`} />
                  {findings.length} {t("findings")}
                </span>
              }
            >
              {t("findings")}
            </SectionTitle>
            <ul className="space-y-2">
              {findings.map((f) => (
                <FindingCard
                  key={f.id}
                  finding={f}
                  active={activeFinding === f.id}
                  onFocus={() => focusFinding(f)}
                  onShowBeats={() => {
                    setActiveFinding(f.id);
                    setHighlightBeats(f.beats);
                    if (f.leads.length) setSelectedLead(f.leads[0]);
                  }}
                />
              ))}
            </ul>
          </div>

          <div className="card p-3">
            <SectionTitle>{t("differential")}</SectionTitle>
            <ul className="space-y-2">
              {report.differential.map((d) => (
                <li key={d.label_en}>
                  <div className="flex items-baseline justify-between gap-2">
                    <span className="text-[12px] font-medium text-ink">{pick(d.label_en, d.label_hi)}</span>
                    <span className="num text-[11px] text-muted">{Math.round(d.probability * 100)}%</span>
                  </div>
                  <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-line">
                    <div
                      className={`h-full rounded-full ${d.basis === "model" ? "bg-accent" : "bg-info"} transition-[width] duration-300`}
                      style={{ width: `${Math.max(2, Math.min(100, d.probability * 100))}%` }}
                    />
                  </div>
                  <p className="mt-0.5 line-clamp-2 text-[10px] leading-snug text-muted">{pick(d.rationale_en, d.rationale_hi)}</p>
                </li>
              ))}
            </ul>
          </div>

          <div className="card p-3">
            <SectionTitle>{t("nextSteps")}</SectionTitle>
            <ol className="space-y-1.5">
              {report.next_steps.map((s, i) => (
                <li key={s.en} className="flex gap-2 text-[12px] leading-relaxed text-ink">
                  <span className="num mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center rounded-full border border-line text-[9px] text-muted">
                    {i + 1}
                  </span>
                  <span>{pick(s.en, s.hi)}</span>
                </li>
              ))}
            </ol>
          </div>

          <details className="card group p-3">
            <summary className="flex cursor-pointer list-none items-center justify-between text-[13px] font-semibold text-ink">
              {t("evidence")}
              <svg viewBox="0 0 16 16" className="h-4 w-4 text-muted transition-transform group-open:rotate-180" fill="none" aria-hidden="true">
                <path d="m4 6 4 4 4-4" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" />
              </svg>
            </summary>
            <dl className="mt-3 space-y-1.5 text-[11px]">
              <Row label={pick("Model", "मॉडल")} value={`${report.evidence.model.name} ${report.evidence.model.version}`} />
              <Row label={pick("Ruleset", "नियम सेट")} value={report.evidence.ruleset_version} />
              <Row label={pick("Features", "फ़ीचर")} value={String(report.evidence.n_features)} />
              <Row label={pick("Calibration", "कैलिब्रेशन")} value={`${report.calibration.mm_per_mv} mm/mV · ${report.calibration.mm_per_s} mm/s (${report.calibration.source})`} />
              <Row label={pick("Digitisation fidelity", "डिजिटाइज़ विश्वसनीयता")} value={`${(report.source.fidelity * 100).toFixed(0)}%`} />
              <Row label={pick("Provenance", "प्रमाण")} value={report.evidence.provenance_hash} mono />
              {Object.entries(report.evidence.model_probabilities).length > 0 && (
                <div className="pt-1">
                  <dt className="text-muted">{pick("Superclass probabilities (calibrated)", "सुपरक्लास संभावनाएँ (कैलिब्रेटेड)")}</dt>
                  <div className="mt-1 grid grid-cols-5 gap-1">
                    {Object.entries(report.evidence.model_probabilities).map(([k, v]) => (
                      <div key={k} className="rounded border border-line bg-surface-2 px-1 py-0.5 text-center">
                        <div className="text-[9px] text-muted">{k}</div>
                        <div className="num text-[10px] font-semibold text-ink">{Math.round(v * 100)}%</div>
                      </div>
                    ))}
                  </div>
                </div>
              )}
              <div className="pt-1">
                <dt className="text-muted">{pick("How each number was obtained", "प्रत्येक संख्या कैसे प्राप्त हुई")}</dt>
                <dd className="mt-0.5 space-y-0.5 font-mono text-[10px] text-muted">
                  {Object.entries(report.evidence.measurement_provenance).map(([k, v]) => (
                    <div key={k}>
                      <span className="text-ink">{k}</span>: {v}
                    </div>
                  ))}
                </dd>
              </div>
            </dl>
          </details>

          <p className="rounded-xl border border-line bg-surface-2 p-3 text-[11px] leading-relaxed text-muted">
            <span className="font-semibold text-ink">{t("disclaimer")}: </span>
            {pick(report.disclaimer.en, report.disclaimer.hi)}
          </p>
        </div>
      </div>
    </div>
  );
}

function Row({ label, value, mono }: { label: string; value: string; mono?: boolean }) {
  return (
    <div className="flex items-start justify-between gap-3">
      <dt className="text-muted">{label}</dt>
      <dd className={`text-right text-ink ${mono ? "font-mono text-[10px]" : ""}`}>{value}</dd>
    </div>
  );
}
