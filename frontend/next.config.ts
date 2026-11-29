import type { NextConfig } from "next";

/**
 * The FastAPI service runs beside Next on 127.0.0.1:8000 and is proxied under
 * /api/backend so the browser only ever talks to one origin (no CORS, and the
 * doctor's session never sees the internal port).
 */
const nextConfig: NextConfig = {
  // Self-hosted container output: .next/standalone/server.js, as used by the
  // Dockerfile. Has no effect on `next dev`.
  output: "standalone",
  async rewrites() {
    return [
      {
        source: "/api/backend/:path*",
        destination: `${process.env.ECG_API_URL ?? "http://127.0.0.1:8000"}/api/:path*`,
      },
    ];
  },
  // Allow the cloud preview hostname to reach the dev server.
  allowedDevOrigins: [
    "localhost",
    "127.0.0.1",
    "*.freebuff.site",
    "*.agent37.app",
    "*.style.dev",
  ],
  experimental: {
    proxyTimeout: 120_000,
  },
};

export default nextConfig;
