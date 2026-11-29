"use client";
import { useMemo } from "react";
import { useI18n } from "@/lib/i18n";

function gauss(x: number, mu: number, sigma: number): number {
  const d = (x - mu) / sigma;
  return Math.exp(-0.5 * d * d);
}

function useTracePath(width = 660, height = 168) {
  return useMemo(() => {
    const beats = 3;
    const period = width / beats;
    const pts: string[] = [];
    for (let x = 0; x <= width; x += 1.2) {
      const p = (x % period) / period;
      let y = 0;
      y += gauss(p, 0.12, 0.032) * 11;
      y -= gauss(p, 0.255, 0.011) * 17;
      y += gauss(p, 0.275, 0.009) * 62;
      y -= gauss(p, 0.305, 0.013) * 26;
      y += gauss(p, 0.46, 0.048) * 19;
      const baseline = height * 0.64;
      const yy = baseline - y;
      pts.push(`${x === 0 ? "M" : "L"}${x.toFixed(1)},${yy.toFixed(1)}`);
    }
    return pts.join(" ");
  }, [width, height]);
}

export function Hero({ onStart }: { onStart: () => void }) {
  const { t, pick } = useI18n();
  const path = useTracePath();
  return (
    <section className="relative z-10 mx-auto max-w-[1180px] px-4 pt-10 sm:px-6 sm:pt-16">
      <div className="grid items-center gap-10 md:grid-cols-[1.05fr_1fr]">
        <div>
          <div className="inline-flex items-center gap-2 rounded-full border border-line bg-surface px-3 py-1 text-[11px] font-medium text-muted">
            <span className="relative flex h-1.5 w-1.5"><span className="absolute inline-flex h-full w-full rounded-full bg-accent opacity-60" /><span className="relative inline-flex h-1.5 w-1.5 rounded-full bg-accent" /></span>
            {pick("PTB-XL validated", "PTB-XL")}
          </div>
          <h1 className="mt-4 text-[34px] font-semibold leading-[1.08] tracking-[-0.025em] text-ink sm:text-[46px]">{t("tagline")}</h1>
          <p className="mt-4 max-w-xl text-[15px] leading-relaxed text-muted">{t("heroLead")}</p>
          <div className="mt-6 flex flex-wrap items-center gap-3">
            <button onClick={onStart} className="group inline-flex items-center gap-2 rounded-xl bg-accent px-4 py-2.5 text-sm font-semibold text-on-accent shadow-[0_10px_28px_-14px_var(--accent)] transition-transform duration-200 hover:-translate-y-0.5 active:translate-y-0">
              {t("start")}
              <svg viewBox="0 0 20 20" className="h-4 w-4 transition-transform duration-200 group-hover:translate-x-0.5" fill="none" aria-hidden="true"><path d="M4 10h10.5M11 6.2 14.8 10 11 13.8" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" /></svg>
            </button>
          </div>
        </div>
        <div className="relative">
          <div className="glass relative overflow-hidden rounded-[20px] p-4">
            <svg viewBox="0 0 660 168" className="w-full" role="img" aria-label={pick("ECG trace", "ECG")}><defs><pattern id="heroGrid" width="22" height="22" patternUnits="userSpaceOnUse"><path d="M22 0H0V22" fill="none" stroke="var(--grid-minor)" strokeWidth="1" /></pattern></defs><rect width="660" height="168" fill="url(#heroGrid)" opacity="0.8" /><path d={path} fill="none" stroke="var(--wave)" strokeOpacity="0.12" strokeWidth="2" strokeLinejoin="round" /><path d={path} className="trace-draw" pathLength={1} fill="none" stroke="var(--accent)" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" /></svg>
          </div>
        </div>
      </div>
    </section>
  );
}
