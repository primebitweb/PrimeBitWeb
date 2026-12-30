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
