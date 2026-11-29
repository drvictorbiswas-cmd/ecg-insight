import type { Report } from "./types";

/** The FastAPI service is reverse-proxied by Next so the browser stays same-origin. */
export const API_BASE = "/api/backend";

export interface PatientContext {
  age?: number | null;
  sex?: "male" | "female" | "";
  symptom?: string;
  qt_drugs?: boolean;
}

export class ApiError extends Error {
  status: number;
  detail?: string;
  quality?: Report["quality"];
  constructor(message: string, status: number, detail?: string) {
    super(message);
    this.status = status;
    this.detail = detail;
  }
}

export async function analyzeEcg(file: File, context: PatientContext): Promise<Report> {
  const form = new FormData();
  form.append("file", file, file.name);
  form.append("context", JSON.stringify(context));

  const res = await fetch(`${API_BASE}/analyze`, {
    method: "POST",
    body: form,
    headers: { Accept: "application/json" },
  });

  if (!res.ok) {
    let detail = `${res.status} ${res.statusText}`;
    try {
      const body = await res.json();
      detail = body?.detail ?? detail;
    } catch {
      /* non-JSON error */
    }
    throw new ApiError("Analysis failed", res.status, detail);
  }
  return (await res.json()) as Report;
}

export async function fetchSampleFile(): Promise<File> {
  const res = await fetch(`${API_BASE}/sample`);
  if (!res.ok) throw new ApiError("Sample unavailable", res.status);
  const blob = await res.blob();
  return new File([blob], "ptbxl_00001_lr.zip", { type: "application/zip" });
}

export interface ShareResponse {
  token: string;
  path: string;
  expires_at: string;
}

export async function createShareLink(reportId: string): Promise<ShareResponse> {
  const res = await fetch(`${API_BASE}/share/${reportId}`, { method: "POST" });
  if (!res.ok) throw new ApiError("Could not create share link", res.status);
  return (await res.json()) as ShareResponse;
}

export async function fetchSharedReport(token: string): Promise<Report> {
  const res = await fetch(`${API_BASE}/shared/${token}`, { headers: { Accept: "application/json" } });
  if (!res.ok) throw new ApiError("Share link is invalid or expired", res.status);
  return (await res.json()) as Report;
}

export function pdfUrl(reportId: string): string {
  return `${API_BASE}/report/${reportId}/pdf`;
}

export const ACCEPTED_EXTENSIONS = [
  ".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff", ".bmp", ".heic", ".heif",
  ".pdf", ".hea", ".dat", ".zip", ".edf", ".csv", ".txt", ".xml", ".json",
];

export function isAcceptedFile(name: string): boolean {
  const lower = name.toLowerCase();
  return ACCEPTED_EXTENSIONS.some((ext) => lower.endsWith(ext));
}

export function humanBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}
