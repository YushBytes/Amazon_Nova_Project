/**
 * The session's CSRF token, in memory only.
 *
 * Never in localStorage, sessionStorage, a cookie readable by script, or a
 * URL. After a reload it is fetched again from GET /auth/session, which a
 * cross-site page cannot read (CORS), so it is useless to an attacker.
 */
let token: string | null = null;

export function setCsrfToken(value: string | null): void {
  token = value;
}

export function getCsrfToken(): string | null {
  return token;
}
