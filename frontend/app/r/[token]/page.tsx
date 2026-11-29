"use client";

import Link from "next/link";
import { use, useEffect, useState } from "react";
import { Footer, Header } from "@/components/chrome";
import { ReportView } from "@/components/report";
import { fetchSharedReport } from "@/lib/api";
import type { Report } from "@/lib/types";

export default function SharedReportPage({ params }: { params: Promise<{ token: string }> }) {
  const { token } = use(params);
  const [report, setReport] = useState<Report | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    fetchSharedReport(token)
      .then((r) => alive && setReport(r))
      .catch((e) => alive && setError(e instanceof Error ? e.message : "Share link is invalid or expired"));
    return () => {
      alive = false;
    };
  }, [token]);

  return (
    <div className="relative min-h-screen">
      <Header />
      <main id="main" className="mx-auto max-w-[1180px] px-4 pt-8 sm:px-6">
        {!report && !error && (
          <div className="card p-4">
            <div className="skeleton h-3 w-40" />
            <div className="skeleton mt-3 h-24 w-full" />
            <div className="skeleton mt-3 h-3 w-2/3" />
          </div>
        )}
        {error && (
          <div className="card p-5">
            <h1 className="text-base font-semibold text-ink">This link is not available</h1>
            <p className="mt-1 text-sm text-muted">{error}. Share links expire after 24 hours and can be revoked by the person who created them.</p>
            <Link href="/" className="mt-3 inline-block rounded-lg bg-accent px-3 py-1.5 text-xs font-semibold text-on-accent">
              Open ECG Insight
            </Link>
          </div>
        )}
        {report && (
          <>
            <div className="mb-3 rounded-xl border border-line bg-surface-2 px-3 py-2 text-[11px] text-muted">
              Shared, de-identified read-only report · {new Date(report.created_at).toLocaleString()} · link expires 24 h after creation
            </div>
            <ReportView
              report={report}
              onNew={() => {
                window.location.href = "/";
              }}
              onCreateShare={() => {}}
              shareUrl={null}
              sharing={false}
            />
          </>
        )}
      </main>
      <Footer />
    </div>
  );
}
