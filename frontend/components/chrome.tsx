"use client";

import { motion } from "framer-motion";
import type { ReactNode } from "react";
import { useI18n } from "@/lib/i18n";
import { useTheme } from "@/lib/theme";
import type { Severity } from "@/lib/types";

export function BrandMark({ className = "h-7 w-7" }: { className?: string }) {
  return (
    <svg viewBox="0 0 32 32" className={className} aria-hidden="true" fill="none">
      <rect x="0.75" y="0.75" width="30.5" height="30.5" rx="9" stroke="currentColor" strokeOpacity="0.25" />
      <path
        d="M5 17h4.2l1.6-4.2 2.6 9.4 2.4-13 2.6 12 1.9-6.2 1.7 2H27"
        stroke="currentColor"
        strokeWidth="1.9"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

export function SeverityIcon({ severity, className = "h-4 w-4" }: { severity: Severity; className?: string }) {
  const common = { className, viewBox: "0 0 20 20", fill: "none", "aria-hidden": true as const };
  if (severity === "critical") {
    return (
      <svg {...common}>
        <path d="M10 2.6 18.2 17H1.8L10 2.6Z" stroke="currentColor" strokeWidth="1.6" strokeLinejoin="round" />
        <path d="M10 7.6v4.1" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
        <circle cx="10" cy="14.3" r="0.95" fill="currentColor" />
      </svg>
    );
  }
  if (severity === "warning") {
    return (
      <svg {...common}>
        <circle cx="10" cy="10" r="7.4" stroke="currentColor" strokeWidth="1.6" />
        <path d="M10 6.2v5" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
        <circle cx="10" cy="13.9" r="0.9" fill="currentColor" />
      </svg>
    );
  }
  if (severity === "normal") {
    return (
      <svg {...common}>
        <circle cx="10" cy="10" r="7.4" stroke="currentColor" strokeWidth="1.6" />
        <path d="m6.4 10.2 2.5 2.6 4.8-5.2" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
      </svg>
    );
  }
  return (
    <svg {...common}>
      <circle cx="10" cy="10" r="7.4" stroke="currentColor" strokeWidth="1.6" />
      <path d="M10 9v4.4" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
      <circle cx="10" cy="6.4" r="0.9" fill="currentColor" />
    </svg>
  );
}

export const severityStyles: Record<Severity, { text: string; bg: string; border: string; rail: string }> = {
  critical: { text: "text-urgent", bg: "bg-urgent/10", border: "border-urgent/35", rail: "bg-urgent" },
  warning: { text: "text-watch", bg: "bg-watch/10", border: "border-watch/35", rail: "bg-watch" },
  info: { text: "text-info", bg: "bg-info/10", border: "border-info/30", rail: "bg-info" },
  normal: { text: "text-ok", bg: "bg-ok/10", border: "border-ok/30", rail: "bg-ok" },
};

export function ConfidencePill({ band, value }: { band: string; value: number }) {
  const { t } = useI18n();
  const label =
    band === "high" ? t("confidenceHigh") : band === "moderate" ? t("confidenceModerate") : band === "low" ? t("confidenceLow") : t("confidenceAbstain");
  const tone =
    band === "high" ? "text-ok bg-ok/10 border-ok/30" : band === "moderate" ? "text-info bg-info/10 border-info/30" : "text-muted bg-muted/10 border-line";
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5 text-[11px] font-medium ${tone}`}
      title={`${(value * 100).toFixed(0)}% calibrated probability`}
    >
      <span className="num">{Math.round(value * 100)}%</span>
      <span className="opacity-80">· {label}</span>
    </span>
  );
}

export function Header({ onHome }: { onHome?: () => void }) {
  const { t, lang, toggle } = useI18n();
  const { theme, toggle: toggleTheme } = useTheme();
  return (
    <header className="sticky top-0 z-30 border-b border-line/70 bg-bg/80 backdrop-blur-xl">
      <div className="mx-auto flex h-16 max-w-[1180px] items-center justify-between px-4 sm:px-6">
        <button onClick={onHome} className="group flex items-center gap-2.5 rounded-lg py-1 pr-2 text-accent" aria-label={t("brand")}>
          <BrandMark className="h-8 w-8 transition-transform duration-200 group-hover:scale-[1.04]" />
          <span className="flex flex-col items-start leading-none">
            <span className="text-[15px] font-semibold tracking-tight text-ink">{t("brand")}</span>
            <span className="mt-0.5 text-[10px] uppercase tracking-[0.14em] text-muted">decision support</span>
          </span>
        </button>
        <div className="flex items-center gap-1.5">
          <span className="mr-1 hidden items-center gap-1.5 rounded-full border border-line bg-surface px-2.5 py-1 text-[11px] text-muted sm:flex">
            <svg viewBox="0 0 16 16" className="h-3 w-3" fill="none" aria-hidden="true">
              <path d="M8 1.8 13 4v4.1c0 3.1-2.1 5.4-5 6.1-2.9-.7-5-3-5-6.1V4l5-2.2Z" stroke="currentColor" strokeWidth="1.3" />
              <path d="m5.9 8.1 1.5 1.5 2.8-3" stroke="currentColor" strokeWidth="1.3" strokeLinecap="round" />
            </svg>
            {t("trust")}
          </span>
          <button
            onClick={toggle}
            className="rounded-lg border border-line bg-surface px-2.5 py-1.5 text-xs font-medium text-ink transition-colors duration-200 hover:bg-accent-soft focus-visible:outline-2"
            aria-label={t("langSwitch")}
            lang={lang === "en" ? "hi" : "en"}
          >
            {t("language")}
          </button>
          <button
            onClick={toggleTheme}
            className="rounded-lg border border-line bg-surface p-2 text-ink transition-colors duration-200 hover:bg-accent-soft"
            aria-label={t("theme")}
          >
            {theme === "dark" ? (
              <svg viewBox="0 0 20 20" className="h-4 w-4" fill="none" aria-hidden="true">
                <circle cx="10" cy="10" r="4" stroke="currentColor" strokeWidth="1.5" />
                <path d="M10 1.8v1.7M10 16.5v1.7M1.8 10h1.7M16.5 10h1.7M4.2 4.2l1.2 1.2M14.6 14.6l1.2 1.2M15.8 4.2l-1.2 1.2M5.4 14.6l-1.2 1.2" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" />
              </svg>
            ) : (
              <svg viewBox="0 0 20 20" className="h-4 w-4" fill="none" aria-hidden="true">
                <path d="M16.5 12.4A7 7 0 0 1 7.6 3.5a7 7 0 1 0 8.9 8.9Z" stroke="currentColor" strokeWidth="1.5" strokeLinejoin="round" />
              </svg>
            )}
          </button>
        </div>
      </div>
    </header>
  );
}

export function Footer() {
  const { t, pick } = useI18n();
  return (
    <footer className="relative z-10 mt-16 border-t border-line/70 py-8">
      <div className="mx-auto grid max-w-[1180px] gap-6 px-4 sm:px-6 md:grid-cols-[1.4fr_1fr]">
        <div>
          <div className="flex items-center gap-2 text-accent">
            <BrandMark className="h-5 w-5" />
            <span className="text-sm font-semibold text-ink">{t("brand")}</span>
          </div>
          <p className="mt-2 max-w-md text-xs leading-relaxed text-muted">{t("safetyBody")}</p>
        </div>
        <dl className="grid grid-cols-2 gap-3 text-[11px] text-muted">
          <div>
            <dt className="font-medium text-ink">Privacy</dt>
            <dd>No storage by default · PHI redacted before analysis</dd>
          </div>
          <div>
            <dt className="font-medium text-ink">Compliance-aware</dt>
            <dd>HIPAA · GDPR · India DPDP — designed to, not certified</dd>
          </div>
          <div>
            <dt className="font-medium text-ink">Model</dt>
            <dd>PTB-XL 1.0.3, official folds, isotonic calibration</dd>
          </div>
          <div>
            <dt className="font-medium text-ink">Safety</dt>
            <dd>{pick("Decision support only", "केवल निर्णय सहायता")}</dd>
          </div>
        </dl>
      </div>
    </footer>
  );
}

export function SectionTitle({ children, right }: { children: ReactNode; right?: ReactNode }) {
  return (
    <div className="mb-3 flex items-end justify-between gap-3">
      <h2 className="text-[15px] font-semibold tracking-tight text-ink">{children}</h2>
      {right}
    </div>
  );
}

export function FadeIn({ children, delay = 0, className }: { children: ReactNode; delay?: number; className?: string }) {
  return (
    <motion.div
      initial={{ opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.28, ease: [0.22, 1, 0.36, 1], delay }}
      className={className}
    >
      {children}
    </motion.div>
  );
}
