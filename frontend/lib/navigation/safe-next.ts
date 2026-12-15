/**
 * Where to go after signing in. Only paths inside the signed-in app are
 * accepted; anything else - another origin, a protocol-relative `//host`, a
 * backslash trick (`/\host`), an encoded variant, a `javascript:` URL, control
 * characters - falls back to the dashboard. An allow-list is used instead of
 * trying to recognise every malicious form.
 */
const ALLOWED_PREFIXES = ["/dashboard", "/projects", "/account", "/status"] as const;
const BASE = "https://novaflow.invalid";

export const DEFAULT_AFTER_SIGN_IN = "/dashboard";

export function safeNext(raw: string | null | undefined, fallback = DEFAULT_AFTER_SIGN_IN): string {
  if (typeof raw !== "string" || raw.length === 0 || raw.length > 512) return fallback;
  if (!raw.startsWith("/") || raw.startsWith("//") || raw.includes("\\")) return fallback;
  if (/[\u0000-\u001f\u007f]/.test(raw)) return fallback;
  let url: URL;
  try {
    url = new URL(raw, BASE);
  } catch {
    return fallback;
  }
  if (url.origin !== BASE) return fallback;
  const allowed = ALLOWED_PREFIXES.some(
    (prefix) => url.pathname === prefix || url.pathname.startsWith(`${prefix}/`),
  );
  return allowed ? `${url.pathname}${url.search}` : fallback;
}

export function signInHref(next: string, reason?: "expired" | "signed-out"): string {
  const params = new URLSearchParams({ next: safeNext(next) });
  if (reason) params.set("reason", reason);
  return `/sign-in?${params}`;
}
