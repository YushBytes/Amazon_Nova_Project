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
}: {
  nonce: string;
  apiOrigin: string;
  isDev: boolean;
}): string {
  return [
    "default-src 'self'",
    // React needs eval only for development error overlays; never in production.
    `script-src 'self' 'nonce-${nonce}' 'strict-dynamic'${isDev ? " 'unsafe-eval'" : ""}`,
    "style-src 'self' 'unsafe-inline'",
    "img-src 'self' data: blob:",
    "font-src 'self'",
    `connect-src 'self' ${apiOrigin}${isDev ? " ws:" : ""}`,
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
