/** Used only when NEXT_PUBLIC_API_URL is unset outside production. */
export const DEVELOPMENT_API_URL = "http://localhost:8000";

/** The reason a value is not a usable backend origin, or null if it is. */
function originProblem(value: string): string | null {
  let url: URL;
  try {
    url = new URL(value);
  } catch {
    return "must be an absolute URL";
  }
  if (url.protocol !== "http:" && url.protocol !== "https:") return "must use http or https";
  if (url.pathname !== "/" || url.search || url.hash) return "must be an origin with no path";
  if (url.username || url.password) return "must not contain credentials";
  return null;
}

/**
 * A same-origin API path, for deployments behind one reverse proxy (the
 * remote demo profile, ADR 0029): "/api" means "this site's /api", so one
 * build serves any hostname. Only plain path segments are accepted.
 */
const SAME_ORIGIN_PATH = /^\/[A-Za-z0-9_-]+(?:\/[A-Za-z0-9_-]+)*$/;

/**
 * Validate the backend base URL: an absolute origin, or a same-origin path
 * such as "/api". Throws with a readable message rather than letting a typo
 * surface later as a confusing network error.
 */
export function parseApiBaseUrl(raw: string | undefined, nodeEnv: string | undefined): string {
  const value = raw?.trim();
  if (!value) {
    if (nodeEnv === "production") {
      throw new Error(
        "NEXT_PUBLIC_API_URL is required for a production build (see frontend/.env.example).",
      );
    }
    return DEVELOPMENT_API_URL;
  }
  if (value.startsWith("/")) {
    const path = value.replace(/\/+$/, "");
    if (!SAME_ORIGIN_PATH.test(path)) {
      throw new Error("NEXT_PUBLIC_API_URL must be an origin or a same-origin path like /api.");
    }
    return path;
  }
  const problem = originProblem(value);
  // The message never echoes the value: it could contain a credential.
  if (problem) throw new Error(`NEXT_PUBLIC_API_URL ${problem}.`);
  return new URL(value).origin;
}

/** The request URL for an API path ("/auth/me") under either kind of base. */
export function apiUrl(path: string, base: string = apiBaseUrl): string {
  return base.startsWith("/") ? `${base}${path}` : new URL(path, base).toString();
}

/** The CSP source for the API: 'self' when it is served from this origin. */
export function apiCspSource(base: string): string {
  return base.startsWith("/") ? "'self'" : new URL(base).origin;
}

/** NEXT_PUBLIC_UPLOAD_ORIGIN value meaning "uploads go to this site" (demo profile). */
export const SAME_ORIGIN = "same-origin";

/**
 * Upgrade Phase 3: the origin the browser POSTs a presigned upload to (the S3
 * bucket endpoint, or Moto locally). It is the ONLY non-API origin the CSP
 * lets the page connect to, so it must be exact; unset means direct uploads
 * are blocked by the CSP and the upload panel says so.
 */
export function parseUploadOrigin(raw: string | undefined): string | null {
  const value = raw?.trim();
  if (!value) return null;
  if (value === SAME_ORIGIN) return SAME_ORIGIN;
  const problem = originProblem(value);
  if (problem) throw new Error(`NEXT_PUBLIC_UPLOAD_ORIGIN ${problem}.`);
  return new URL(value).origin;
}

// Next.js inlines NEXT_PUBLIC_* values at build time only when they are read
// as literal `process.env.NEXT_PUBLIC_…` expressions, so this stays literal.
export const apiBaseUrl = parseApiBaseUrl(process.env.NEXT_PUBLIC_API_URL, process.env.NODE_ENV);
export const uploadOrigin = parseUploadOrigin(process.env.NEXT_PUBLIC_UPLOAD_ORIGIN);
