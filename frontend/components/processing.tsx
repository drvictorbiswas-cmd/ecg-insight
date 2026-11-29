"use client";
import { AnimatePresence, motion } from "framer-motion";
import { useI18n } from "@/lib/i18n";
import type { Report } from "@/lib/types";

const STEP_KEYS = ["stepLeads", "stepDigitise", "stepAnalyse", "stepReport"] as const;

export function ProcessingView({ step, report, error, filename, preview, onRetry, onNew }: { step: number; report: Report | null; error: string | null; filename: string; preview: string | null; onRetry: () => void; onNew: () => void }) {
  const { t, pick } = useI18n();
  const failed = Boolean(error);
  const done = Boolean(report);
  return (
    <div className="relative z-10 mx-auto max-w-[1180px] px-4 pb-12 pt-8 sm:px-6">
      <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.28 }} className="card overflow-hidden">
        <div className="grid gap-0 md:grid-cols-[1fr_1.15fr]">
          <div className="border-b border-line p-4 md:border-b-0 md:border-r">
            <p className="truncate text-sm font-medium text-ink" title={filename}>{filename}</p>
            <div className="relative mt-3 overflow-hidden rounded-xl border border-line bg-surface-2">
              {preview ? (<img src={preview} alt="ECG" className="max-h-[240px] w-full object-cover opacity-90" />) : (<div className="flex h-[180px] items-center justify-center"><span className="text-muted">...</span></div>)}
              {!done && !failed && <div className="scan-beam" aria-hidden="true" />}
            </div>
            {failed && (<div className="mt-3 rounded-lg border border-urgent/35 bg-urgent/8 p-3"><p className="text-[12px] font-medium text-urgent">{t("errorBody")}</p><p className="mt-1 text-[11px] text-muted">{error}</p><div className="mt-2 flex gap-2"><button onClick={onRetry} className="rounded-lg bg-accent px-3 py-1.5 text-[11px] font-semibold text-on-accent">{t("retry")}</button><button onClick={onNew} className="rounded-lg border border-line bg-surface px-3 py-1.5 text-[11px] font-medium text-ink">{t("useDifferent")}</button></div></div>)}
          </div>
          <div className="p-4">
            <ol className="space-y-0" aria-live="polite">
              {STEP_KEYS.map((key, i) => {
                const state = failed && i === step ? "failed" : i < step ? "done" : i === step ? "running" : "pending";
                return (
                  <li key={key} className="relative flex gap-3 pb-4 last:pb-0">
                    <span className="relative z-10 mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full border border-line bg-surface">
                      {state === "done" && (<svg viewBox="0 0 16 16" className="h-3 w-3 text-accent" fill="none" aria-hidden="true"><path d="m3.4 8.2 2.8 2.8 6.4-6.4" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" /></svg>)}
                      {state === "running" && (<motion.span className="h-2 w-2 rounded-full bg-accent" animate={{ scale: [1, 1.35, 1], opacity: [1, 0.6, 1] }} transition={{ duration: 1.1, repeat: Infinity, ease: "easeInOut" }} />)}
                      {state === "failed" && (<svg viewBox="0 0 16 16" className="h-3 w-3 text-urgent" fill="none" aria-hidden="true"><path d="M8 3.6v5" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" /><circle cx="8" cy="11.6" r="1" fill="currentColor" /></svg>)}
                      {state === "pending" && <span className="h-1.5 w-1.5 rounded-full bg-line-strong" />}
                    </span>
                    <div className="min-w-0 flex-1">
                      <div className="flex items-baseline justify-between gap-2">
                        <span className={`text-[12.5px] font-medium ${state === "pending" ? "text-muted" : "text-ink"}`}>{t(key)}</span>
                      </div>
                    </div>
                  </li>
                );
              })}
            </ol>
          </div>
        </div>
      </motion.div>
    </div>
  );
}
