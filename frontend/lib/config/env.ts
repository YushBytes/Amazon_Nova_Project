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
 * Validate the backend base URL. Throws with a readable message rather than
 * letting a typo surface later as a confusing network error.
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
  const problem = originProblem(value);
  // The message never echoes the value: it could contain a credential.
  if (problem) throw new Error(`NEXT_PUBLIC_API_URL ${problem}.`);
  return new URL(value).origin;
}

// Next.js inlines NEXT_PUBLIC_* values at build time only when they are read
// as literal `process.env.NEXT_PUBLIC_…` expressions, so this stays literal.
export const apiBaseUrl = parseApiBaseUrl(process.env.NEXT_PUBLIC_API_URL, process.env.NODE_ENV);
