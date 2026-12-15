import type { NextConfig } from "next";
import { parseApiBaseUrl } from "./lib/config/env";

const isDev = process.env.NODE_ENV !== "production";
// Fails the build here, with a clear message, if the URL is missing or invalid.
parseApiBaseUrl(process.env.NEXT_PUBLIC_API_URL, process.env.NODE_ENV);

// The Content-Security-Policy is NOT set here: proxy.ts builds it per request
// with a fresh nonce (lib/security/csp.ts). These headers apply to every
// response, including static assets.
const securityHeaders = [
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "X-Frame-Options", value: "DENY" },
  // Media URLs will carry a short-lived token in the query string (Phase 3);
  // never send a full URL to another origin.
  { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
  { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=(), payment=()" },
  { key: "Cross-Origin-Opener-Policy", value: "same-origin" },
  ...(isDev
    ? []
    : [{ key: "Strict-Transport-Security", value: "max-age=31536000; includeSubDomains" }]),
];

const nextConfig: NextConfig = {
  reactStrictMode: true,
  poweredByHeader: false,
  async headers() {
    return [{ source: "/:path*", headers: securityHeaders }];
  },
};

export default nextConfig;
