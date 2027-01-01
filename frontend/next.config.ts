import type { NextConfig } from "next";

// The browser only talks to this origin, so the refresh cookie stays same-site.
const api = process.env.API_URL ?? "http://localhost:8000";

const config: NextConfig = {
  output: "standalone",
  // Proxied bodies are cut off at 10 MB by default. Keep this just above the API's upload
  // limit (MAX_UPLOAD_BYTES, 20 MB), so the API is the one that refuses a larger file.
  experimental: { proxyClientMaxBodySize: "21mb" },
  async rewrites() {
    return [
      { source: "/api/:path*", destination: `${api}/api/:path*` },
      { source: "/health/:path*", destination: `${api}/health/:path*` },
    ];
  },
  async headers() {
    return [
      {
        source: "/:path*",
        headers: [
          { key: "Content-Security-Policy", value: "frame-ancestors 'none'; object-src 'none'; base-uri 'self'; form-action 'self'" },
          { key: "X-Frame-Options", value: "DENY" },
          { key: "X-Content-Type-Options", value: "nosniff" },
          { key: "Referrer-Policy", value: "no-referrer" },
        ],
      },
    ];
  },
};

export default config;
