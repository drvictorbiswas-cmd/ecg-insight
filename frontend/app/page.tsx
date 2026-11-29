"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { Header, Footer } from "@/components/chrome";
import { Hero } from "@/components/hero";
import { UploadPanel } from "@/components/upload";
import { ProcessingView } from "@/components/processing";
import { ReportView } from "@/components/report";
import { analyzeEcg, createShareLink, fetchSampleFile, type PatientContext } from "@/lib/api";
import type { Report } from "@/lib/types";

type Stage = "idle" | "processing" | "report";

export default function Home() {
  const [stage, setStage] = useState<Stage>("idle");
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<string | null>(null);
  const [context, setContext] = useState<PatientContext>({ age: null, sex: "", symptom: "", qt_drugs: false });
  const [report, setReport] = useState<Report | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [step, setStep] = useState(0);
  const [sampleBusy, setSampleBusy] = useState(false);
  const [sharing, setSharing] = useState(false);
  const [shareUrl, setShareUrl] = useState<string | null>(null);
  const timers = useRef<ReturnType<typeof setTimeout>[]>([]);

  useEffect(() => {
    if (!file || !file.type.startsWith("image/")) {
      setPreview(null);
      return;
    }
    const url = URL.createObjectURL(file);
    setPreview(url);
    return () => URL.revokeObjectURL(url);
  }, [file]);

  useEffect(() => () => timers.current.forEach(clearTimeout), []);

  const reset = useCallback(() => {
    timers.current.forEach(clearTimeout);
    timers.current = [];
    setStage("idle");
    setFile(null);
    setReport(null);
    setError(null);
    setStep(0);
    setShareUrl(null);
    window.scrollTo({ top: 0, behavior: "smooth" });
  }, []);

  const analyse = useCallback(
    async (target?: File | null) => {
      const f = target ?? file;
      if (!f) return;
      setError(null);
      setReport(null);
      setShareUrl(null);
      setStep(0);
      setStage("processing");
      window.scrollTo({ top: 0, behavior: "smooth" });

      timers.current.forEach(clearTimeout);
      timers.current = [
        setTimeout(() => setStep(1), 420),
        setTimeout(() => setStep(2), 900),
        setTimeout(() => setStep(3), 1500),
      ];

      const started = performance.now();
      try {
        const result = await analyzeEcg(f, context);
        const elapsed = performance.now() - started;
        // Let the last step land even on a very fast response, so the timeline reads.
        if (elapsed < 1200) await new Promise((r) => setTimeout(r, 1200 - elapsed));
        timers.current.forEach(clearTimeout);
        setStep(4);
        setReport(result);
        setStage("report");
        window.scrollTo({ top: 0, behavior: "auto" });
      } catch (e) {
        timers.current.forEach(clearTimeout);
        setError(e instanceof Error ? (e.message === "Analysis failed" ? String((e as { detail?: string }).detail ?? e.message) : e.message) : "Unknown error");
        setStep(0);
        setStage("idle");
      }
    },
    [context, file],
  );

  const loadSample = useCallback(async () => {
    setSampleBusy(true);
    setError(null);
    try {
      const f = await fetchSampleFile();
      setFile(f);
    } catch {
      setError("The sample could not be loaded. Is the analysis service running?");
    } finally {
      setSampleBusy(false);
    }
  }, []);

  const share = useCallback(async () => {
    if (!report || sharing) return;
    setSharing(true);
    try {
      const res = await createShareLink(report.id);
      setShareUrl(`${window.location.origin}/r/${res.token}`);
    } catch {
      setError("Could not create a share link.");
    } finally {
      setSharing(false);
    }
  }, [report, sharing]);

  return (
    <div className="relative min-h-screen">
      <Header onHome={reset} />
      <main id="main">
        {stage === "idle" && (
          <>
            <Hero
              onStart={() => {
                document.getElementById("upload")?.scrollIntoView({ behavior: "smooth", block: "center" });
                document.getElementById("main-file")?.focus();
              }}
            />
            <UploadPanel
              file={file}
              onFile={setFile}
              context={context}
              onContext={setContext}
              onAnalyse={() => analyse()}
              onSample={loadSample}
              busy={false}
              error={error}
              sampleBusy={sampleBusy}
            />
            <TrustStrip />
          </>
        )}

        {stage === "processing" && (
          <ProcessingView
            step={step}
            report={report}
            error={error}
            filename={file?.name ?? "ecg"}
            preview={preview}
            onRetry={() => analyse()}
            onNew={reset}
          />
        )}

        {stage === "report" && report && (
          <ReportView report={report} onNew={reset} onCreateShare={share} shareUrl={shareUrl} sharing={sharing} />
        )}
      </main>
      <Footer />
    </div>
  );
}

function TrustStrip() {
  const items = [
    {
      title: "Explainable by construction",
      body: "Every finding names the leads, the beats and the measurement that produced it.",
      icon: "M4 12h3l2-5 3 10 2-7 2 2h4",
    },
    {
      title: "Refuses poor recordings",
      body: "Glare, blur, missing leads or an unreadable grid block the report instead of guessing.",
      icon: "M12 3 20 17H4L12 3Zm0 5v5m0 2v.5",
    },
    {
      title: "No storage by default",
      body: "In-memory processing, redacted identifiers, expiring share links, on-prem deployable.",
      icon: "M12 3 19 6v6c0 4-3 7-7 8-4-1-7-4-7-8V6l7-3Z",
    },
  ];
  return (
    <section className="relative z-10 mx-auto mt-10 max-w-[1180px] px-4 sm:px-6">
      <div className="grid gap-3 sm:grid-cols-3">
        {items.map((it) => (
          <div key={it.title} className="rounded-xl border border-line bg-surface p-3.5">
            <div className="flex items-center gap-2 text-accent">
              <svg viewBox="0 0 24 24" className="h-4 w-4" fill="none" aria-hidden="true">
                <path d={it.icon} stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />
              </svg>
              <h3 className="text-[12.5px] font-semibold text-ink">{it.title}</h3>
            </div>
            <p className="mt-1 text-[11.5px] leading-relaxed text-muted">{it.body}</p>
          </div>
        ))}
      </div>
    </section>
  );
}
