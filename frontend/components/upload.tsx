"use client";

import { AnimatePresence, motion } from "framer-motion";
import { useCallback, useEffect, useRef, useState } from "react";
import { isAcceptedFile, humanBytes, type PatientContext } from "@/lib/api";
import { useI18n } from "@/lib/i18n";

interface Props {
  file: File | null;
  onFile: (file: File | null) => void;
  context: PatientContext;
  onContext: (c: PatientContext) => void;
  onAnalyse: () => void;
  onSample: () => void;
  busy: boolean;
  error: string | null;
  sampleBusy?: boolean;
  idPrefix?: string;
}

const ACCEPT =
  ".jpg,.jpeg,.png,.webp,.tif,.tiff,.bmp,.heic,.heif,.pdf,.hea,.dat,.zip,.edf,.csv,.txt,.xml,.json,image/*,application/pdf,application/zip";

export function UploadPanel({ file, onFile, context, onContext, onAnalyse, onSample, busy, error, sampleBusy, idPrefix = "main" }: Props) {
  const { t, pick } = useI18n();
  const [dragging, setDragging] = useState(false);
  const [localError, setLocalError] = useState<string | null>(null);
  const [preview, setPreview] = useState<string | null>(null);
  const [showContext, setShowContext] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);
  const cameraRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (!file) {
      setPreview(null);
      return;
    }
    if (file.type.startsWith("image/")) {
      const url = URL.createObjectURL(file);
      setPreview(url);
      return () => URL.revokeObjectURL(url);
    }
    setPreview(null);
  }, [file]);

  const accept = useCallback(
    (f: File | undefined | null) => {
      if (!f) return;
      if (!isAcceptedFile(f.name)) {
        setLocalError(
          pick(
            `"${f.name}" is not an ECG file we can read. Accepts JPG, PNG, PDF, WFDB (.hea/.dat/zip), EDF, CSV or XML.`,
            `"${f.name}" ऐसी फ़ाइल नहीं है जिसे हम पढ़ सकें। JPG, PNG, PDF, WFDB, EDF, CSV या XML दें।`,
          ),
        );
        return;
      }
      if (f.size > 40 * 1024 * 1024) {
        setLocalError(pick("File is larger than 40 MB.", "फ़ाइल 40 MB से बड़ी है।"));
        return;
      }
      setLocalError(null);
      onFile(f);
    },
    [onFile, pick],
  );

  // Paste support: screenshots and copied files land directly in the drop zone.
  useEffect(() => {
    const onPaste = (e: ClipboardEvent) => {
      const item = Array.from(e.clipboardData?.items ?? []).find((i) => i.kind === "file");
      const f = item?.getAsFile();
      if (f) {
        e.preventDefault();
        accept(f);
      }
    };
    window.addEventListener("paste", onPaste);
    return () => window.removeEventListener("paste", onPaste);
  }, [accept]);

  const shownError = localError || error;

  return (
    <section id="upload" className="relative z-10 mx-auto mt-10 max-w-[1180px] px-4 sm:px-6" aria-label={pick("Upload ECG", "ईसीजी अपलोड")}>
      <AnimatePresence mode="wait">
        {!file ? (
          <motion.div
            key="dropzone"
            initial={{ opacity: 0, y: 10 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -6 }}
            transition={{ duration: 0.28, ease: [0.22, 1, 0.36, 1] }}
          >
            <label
              onDragOver={(e) => {
                e.preventDefault();
                setDragging(true);
              }}
              onDragLeave={(e) => {
                e.preventDefault();
                setDragging(false);
              }}
              onDrop={(e) => {
                e.preventDefault();
                setDragging(false);
                accept(e.dataTransfer.files?.[0]);
              }}
              className={`glass group relative flex min-h-[232px] cursor-pointer flex-col items-center justify-center gap-3 rounded-[20px] px-6 py-10 text-center transition-colors duration-200 ${
                dragging ? "border-accent/60 bg-accent-soft" : "hover:border-accent/40"
              }`}
            >
              <input
                ref={inputRef}
                type="file"
                accept={ACCEPT}
                className="sr-only"
                onChange={(e) => accept(e.target.files?.[0])}
                aria-label={t("chooseFile")}
                id={`${idPrefix}-file`}
              />
              <span
                className={`flex h-12 w-12 items-center justify-center rounded-2xl border border-line bg-surface text-accent transition-transform duration-200 ${
                  dragging ? "scale-105" : "group-hover:scale-[1.03]"
                }`}
                aria-hidden="true"
              >
                <svg viewBox="0 0 24 24" className="h-5 w-5" fill="none">
                  <path d="M12 16V4.8M7.6 9.2 12 4.8l4.4 4.4" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" />
                  <path d="M4.8 14.4v2.4a2.4 2.4 0 0 0 2.4 2.4h9.6a2.4 2.4 0 0 0 2.4-2.4v-2.4" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" />
                </svg>
              </span>
              <span className="text-[17px] font-semibold tracking-tight text-ink">{t("dropTitle")}</span>
              <span className="max-w-md text-xs leading-relaxed text-muted">{t("dropSub")}</span>
              <span className="mt-1 flex flex-wrap items-center justify-center gap-2">
                <button
                  type="button"
                  onClick={(e) => {
                    e.preventDefault();
                    inputRef.current?.click();
                  }}
                  className="rounded-lg bg-accent px-3 py-1.5 text-xs font-semibold text-on-accent transition-transform duration-200 hover:-translate-y-0.5"
                >
                  {t("chooseFile")}
                </button>
                <button
                  type="button"
                  onClick={(e) => {
                    e.preventDefault();
                    cameraRef.current?.click();
                  }}
                  className="rounded-lg border border-line bg-surface px-3 py-1.5 text-xs font-medium text-ink transition-colors duration-200 hover:bg-accent-soft"
                >
                  {t("useCamera")}
                </button>
                <input
                  ref={cameraRef}
                  type="file"
                  accept="image/*"
                  capture="environment"
                  className="sr-only"
                  onChange={(e) => accept(e.target.files?.[0])}
                  aria-label={t("useCamera")}
                  id={`${idPrefix}-camera`}
                />
              </span>
              <span className="mt-2 flex flex-wrap items-center justify-center gap-x-2 gap-y-1 font-mono text-[10px] uppercase tracking-wider text-muted/80">
                {["JPG", "PNG", "PDF", "WFDB", "EDF", "CSV", "XML"].map((f) => (
                  <span key={f} className="rounded border border-line/80 px-1.5 py-0.5">
                    {f}
                  </span>
                ))}
              </span>
            </label>
            <div className="mt-3 flex flex-wrap items-center justify-between gap-2 px-1">
              <button
                type="button"
                onClick={onSample}
                disabled={sampleBusy}
                className="inline-flex items-center gap-1.5 text-xs font-medium text-accent underline-offset-4 hover:underline disabled:opacity-60"
              >
                {sampleBusy ? (
                  <Spinner />
                ) : (
                  <svg viewBox="0 0 16 16" className="h-3.5 w-3.5" fill="none" aria-hidden="true">
                    <path d="M3 9.5h2l1.2-3 1.8 6 1.6-8 1.3 5H13" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" strokeLinejoin="round" />
                  </svg>
                )}
                {t("sample")}
                <span className="font-normal text-muted">· {t("sampleHint")}</span>
              </button>
              <span className="text-[11px] text-muted">{pick("Max 40 MB · processed in memory", "अधिकतम 40 MB · मेमोरी में प्रोसेस")}</span>
            </div>
          </motion.div>
        ) : (
          <motion.div
            key="staged"
            initial={{ opacity: 0, y: 8 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -6 }}
            transition={{ duration: 0.28, ease: [0.22, 1, 0.36, 1] }}
            className="card relative overflow-hidden p-4 sm:p-5"
          >
            <div className="flex flex-col gap-4 sm:flex-row sm:items-start">
              <div className="relative h-24 w-24 shrink-0 overflow-hidden rounded-xl border border-line bg-surface-2">
                {preview ? (
                  // eslint-disable-next-line @next/next/no-img-element
                  <img src={preview} alt={pick("Selected ECG preview", "चुनी गई ईसीजी झलक")} className="h-full w-full object-cover" />
                ) : (
                  <div className="flex h-full w-full flex-col items-center justify-center gap-1 text-muted">
                    <svg viewBox="0 0 24 24" className="h-6 w-6" fill="none" aria-hidden="true">
                      <path d="M13 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V9l-6-6Z" stroke="currentColor" strokeWidth="1.5" strokeLinejoin="round" />
                      <path d="M13 3v6h6" stroke="currentColor" strokeWidth="1.5" strokeLinejoin="round" />
                    </svg>
                    <span className="font-mono text-[10px] uppercase">{file.name.split(".").pop()}</span>
                  </div>
                )}
                {busy && <div className="scan-beam" aria-hidden="true" />}
              </div>

              <div className="min-w-0 flex-1">
                <div className="flex items-center gap-2 text-[10px] font-semibold uppercase tracking-[0.12em] text-accent">
                  <span className="inline-block h-1.5 w-1.5 rounded-full bg-accent" />
                  {t("stagedFile")}
                </div>
                <p className="mt-1 truncate text-sm font-medium text-ink" title={file.name}>
                  {file.name}
                </p>
                <p className="mt-0.5 font-mono text-[11px] text-muted">
                  {humanBytes(file.size)} · {file.type || pick("unknown type", "अज्ञात प्रकार")}
                </p>

                <div className="mt-3 flex flex-wrap items-center gap-2">
                  <button
                    onClick={onAnalyse}
                    disabled={busy}
                    className="inline-flex items-center gap-2 rounded-lg bg-accent px-3.5 py-2 text-xs font-semibold text-on-accent shadow-[0_8px_22px_-12px_var(--accent)] transition-transform duration-200 hover:-translate-y-0.5 disabled:cursor-not-allowed disabled:opacity-60"
                  >
                    {busy ? <Spinner /> : null}
                    {busy ? t("analysing") : t("analyse")}
                  </button>
                  <button
                    onClick={() => onFile(null)}
                    disabled={busy}
                    className="rounded-lg border border-line bg-surface px-3 py-2 text-xs font-medium text-ink transition-colors duration-200 hover:bg-accent-soft disabled:opacity-50"
                  >
                    {t("change")}
                  </button>
                  <button
                    onClick={() => setShowContext((s) => !s)}
                    className="ml-auto inline-flex items-center gap-1 rounded-lg px-2 py-2 text-xs font-medium text-muted transition-colors hover:text-ink"
                    aria-expanded={showContext}
                  >
                    {t("addContext")}
                    <svg viewBox="0 0 16 16" className={`h-3.5 w-3.5 transition-transform duration-200 ${showContext ? "rotate-180" : ""}`} fill="none" aria-hidden="true">
                      <path d="m4 6 4 4 4-4" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" />
                    </svg>
                  </button>
                </div>
              </div>
            </div>

            <AnimatePresence initial={false}>
              {showContext && (
                <motion.div
                  initial={{ height: 0, opacity: 0 }}
                  animate={{ height: "auto", opacity: 1 }}
                  exit={{ height: 0, opacity: 0 }}
                  transition={{ duration: 0.28, ease: [0.22, 1, 0.36, 1] }}
                  className="overflow-hidden"
                >
                  <div className="mt-4 grid gap-3 border-t border-line pt-4 sm:grid-cols-4">
                    <label className="flex flex-col gap-1 text-[11px] font-medium text-muted">
                      {t("age")}
                      <input
                        type="number"
                        min={0}
                        max={120}
                        value={context.age ?? ""}
                        onChange={(e) => onContext({ ...context, age: e.target.value ? Number(e.target.value) : null })}
                        className="num rounded-lg border border-line bg-surface-2 px-2.5 py-1.5 text-sm text-ink"
                        placeholder="—"
                      />
                    </label>
                    <label className="flex flex-col gap-1 text-[11px] font-medium text-muted">
                      {t("sex")}
                      <select
                        value={context.sex ?? ""}
                        onChange={(e) => onContext({ ...context, sex: e.target.value as PatientContext["sex"] })}
                        className="rounded-lg border border-line bg-surface-2 px-2.5 py-1.5 text-sm text-ink"
                      >
                        <option value="">—</option>
                        <option value="male">{t("male")}</option>
                        <option value="female">{t("female")}</option>
                      </select>
                    </label>
                    <label className="flex flex-col gap-1 text-[11px] font-medium text-muted">
                      {t("symptom")}
                      <select
                        value={context.symptom ?? ""}
                        onChange={(e) => onContext({ ...context, symptom: e.target.value })}
                        className="rounded-lg border border-line bg-surface-2 px-2.5 py-1.5 text-sm text-ink"
                      >
                        <option value="">{t("symptomNone")}</option>
                        <option value="chest_pain">{t("chestPain")}</option>
                        <option value="dyspnea">{t("dyspnea")}</option>
                        <option value="palpitations">{t("palpitations")}</option>
                        <option value="syncope">{t("syncope")}</option>
                      </select>
                    </label>
                    <label className="flex items-end gap-2 text-[11px] font-medium text-muted">
                      <input
                        type="checkbox"
                        checked={Boolean(context.qt_drugs)}
                        onChange={(e) => onContext({ ...context, qt_drugs: e.target.checked })}
                        className="mb-2 h-4 w-4 accent-[var(--accent)]"
                      />
                      <span className="mb-1.5">{t("qtDrugs")}</span>
                    </label>
                  </div>
                  <p className="mt-2 text-[11px] text-muted">{t("contextHint")}</p>
                </motion.div>
              )}
            </AnimatePresence>
          </motion.div>
        )}
      </AnimatePresence>

      <div aria-live="polite" className="min-h-[20px]">
        {shownError && (
          <p className="mt-2 flex items-start gap-1.5 text-xs text-urgent" role="alert">
            <span className="mt-0.5 inline-flex h-4 w-4 shrink-0 items-center justify-center rounded-full border border-urgent/40 text-[10px] font-bold">!</span>
            {shownError}
          </p>
        )}
      </div>
    </section>
  );
}

export function Spinner({ className = "h-3.5 w-3.5" }: { className?: string }) {
  return (
    <svg className={`${className} animate-spin`} viewBox="0 0 16 16" fill="none" aria-hidden="true">
      <circle cx="8" cy="8" r="6" stroke="currentColor" strokeOpacity="0.25" strokeWidth="2" />
      <path d="M14 8a6 6 0 0 0-6-6" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
    </svg>
  );
}
