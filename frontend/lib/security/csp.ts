/**
 * The Content-Security-Policy, built per request with a fresh nonce
 * (proxy.ts). Upgrade Phase 2 replaced the static policy's
 * `script-src 'unsafe-inline'` with a nonce plus 'strict-dynamic': only
 * scripts carrying this response's nonce, and scripts they load, may run.
 *
 * `style-src` keeps 'unsafe-inline' deliberately: Radix and Next.js set inline
 * `style` attributes (positioning, transitions), which a nonce cannot
 * authorize. Style injection cannot execute code; see
 * docs/security/FRONTEND_SECURITY.md.
 */
export function buildCsp({
  nonce,
  apiOrigin,
  isDev,
  uploadOrigin = null,
}: {
  nonce: string;
  apiOrigin: string;
  isDev: boolean;
  /** Upgrade Phase 3: the one storage origin a presigned upload may go to. */
  uploadOrigin?: string | null;
}): string {
  return [
    "default-src 'self'",
    // React needs eval only for development error overlays; never in production.
    `script-src 'self' 'nonce-${nonce}' 'strict-dynamic'${isDev ? " 'unsafe-eval'" : ""}`,
    "style-src 'self' 'unsafe-inline'",
    // Evidence frames are served by the API (media token), as is playback.
    `img-src 'self' data: blob: ${apiOrigin}`,
    // blob: for the local preview of a file the person picked (never uploaded
    // from there - it is their own file on their own machine).
    `media-src 'self' blob: ${apiOrigin}`,
    "font-src 'self'",
    `connect-src 'self' ${apiOrigin}${uploadOrigin ? ` ${uploadOrigin}` : ""}${isDev ? " ws:" : ""}`,
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "frame-ancestors 'none'",
  ].join("; ");
}

/** 128 random bits, base64. Unpredictable and unique per response. */
export function createNonce(): string {
  const bytes = new Uint8Array(16);
  crypto.getRandomValues(bytes);
  let binary = "";
  for (const byte of bytes) binary += String.fromCharCode(byte);
  return btoa(binary);
}
