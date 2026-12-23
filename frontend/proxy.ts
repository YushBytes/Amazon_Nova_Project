import { NextResponse, type NextRequest } from "next/server";
import { SAME_ORIGIN, apiBaseUrl, apiCspSource, uploadOrigin } from "@/lib/config/env";
import { buildCsp, createNonce } from "@/lib/security/csp";

const apiOrigin = apiCspSource(apiBaseUrl);
// Same-origin uploads are already covered by connect-src 'self'.
const cspUploadOrigin = uploadOrigin === SAME_ORIGIN ? null : uploadOrigin;
const isDev = process.env.NODE_ENV !== "production";

/**
 * A fresh CSP nonce for every HTML response. Next.js reads the nonce from the
 * request's Content-Security-Policy header and stamps it on its own scripts,
 * which is why every page renders dynamically (app/layout.tsx).
 */
export function proxy(request: NextRequest) {
  const nonce = createNonce();
  const csp = buildCsp({ nonce, apiOrigin, isDev, uploadOrigin: cspUploadOrigin });
  const requestHeaders = new Headers(request.headers);
  requestHeaders.set("x-nonce", nonce);
  requestHeaders.set("Content-Security-Policy", csp);
  const response = NextResponse.next({ request: { headers: requestHeaders } });
  response.headers.set("Content-Security-Policy", csp);
  return response;
}

export const config = {
  matcher: [
    {
      // Static assets keep their long-lived caching: they are not HTML and
      // need no nonce. Router prefetches are skipped too (not documents).
      source: "/((?!_next/static|_next/image|favicon.ico|icon.svg).*)",
      missing: [
        { type: "header", key: "next-router-prefetch" },
        { type: "header", key: "purpose", value: "prefetch" },
      ],
    },
  ],
};
