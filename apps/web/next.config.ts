import type { NextConfig } from "next";

// The backend the web app forwards /api/* to. The browser only ever talks to this one address, which
// is what lets the phone use the system through Tailscale (Phase 11.4).
const API_INTERNAL_URL = (process.env.API_INTERNAL_URL || "http://127.0.0.1:8000").replace(/\/$/, "");

const nextConfig: NextConfig = {
  /* config options here */
  cacheComponents: true,
  partialPrefetching: true,
  // `npm run dev` opened through Tailscale (https://<pc>.<tailnet>.ts.net) still gets live reload.
  allowedDevOrigins: ["*.ts.net"],
  experimental: {
    // Some API calls wait for the AI (the AI test waits up to 190 s); the forwarder must wait as long.
    proxyTimeout: 200_000,
  },
  // Phase 14: safe defaults on every page — never framed by another site, never sniffed, no camera / mic / location.
  async headers() {
    return [
      {
        source: "/:path*",
        headers: [
          { key: "X-Frame-Options", value: "DENY" },
          { key: "Content-Security-Policy", value: "frame-ancestors 'none'; base-uri 'self'; object-src 'none'" },
          { key: "X-Content-Type-Options", value: "nosniff" },
          { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
          { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=(), payment=()" },
        ],
      },
    ];
  },
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${API_INTERNAL_URL}/api/:path*` }];
  },
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
