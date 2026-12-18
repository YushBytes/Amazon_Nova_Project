import { buildCsp, createNonce } from "./csp";

const directive = (csp: string, name: string) =>
  csp.split("; ").find((d) => d.startsWith(`${name} `)) ?? "";

describe("buildCsp", () => {
  it("allows scripts only by this response's nonce, never inline or eval in production", () => {
    const csp = buildCsp({ nonce: "abc123", apiOrigin: "https://api.example.com", isDev: false });
    expect(directive(csp, "script-src")).toBe("script-src 'self' 'nonce-abc123' 'strict-dynamic'");
    expect(csp).not.toContain("unsafe-eval");
    expect(directive(csp, "connect-src")).toBe("connect-src 'self' https://api.example.com");
    for (const locked of [
      "object-src 'none'",
      "base-uri 'self'",
      "form-action 'self'",
      "frame-ancestors 'none'",
    ]) {
      expect(csp).toContain(locked);
    }
  });

  it("adds eval and the dev-server socket only in development", () => {
    const csp = buildCsp({ nonce: "n", apiOrigin: "http://localhost:8000", isDev: true });
    expect(directive(csp, "script-src")).toContain("'unsafe-eval'");
    expect(directive(csp, "connect-src")).toContain("ws:");
  });

  it("lets the page load media and evidence frames from the API, nowhere else", () => {
    const csp = buildCsp({ nonce: "n", apiOrigin: "https://api.example.com", isDev: false });
    expect(directive(csp, "media-src")).toBe("media-src 'self' blob: https://api.example.com");
    expect(directive(csp, "img-src")).toBe("img-src 'self' data: blob: https://api.example.com");
  });

  it("adds exactly one configured upload origin to connect-src, never a wildcard", () => {
    const csp = buildCsp({
      nonce: "n",
      apiOrigin: "https://api.example.com",
      isDev: false,
      uploadOrigin: "https://media.s3.us-east-1.amazonaws.com",
    });
    expect(directive(csp, "connect-src")).toBe(
      "connect-src 'self' https://api.example.com https://media.s3.us-east-1.amazonaws.com",
    );
    expect(csp).not.toContain("*");
    const without = buildCsp({ nonce: "n", apiOrigin: "https://api.example.com", isDev: false });
    expect(directive(without, "connect-src")).toBe("connect-src 'self' https://api.example.com");
  });

  it("keeps the one documented exception: inline styles", () => {
    const csp = buildCsp({ nonce: "n", apiOrigin: "http://x", isDev: false });
    expect(directive(csp, "style-src")).toBe("style-src 'self' 'unsafe-inline'");
    expect(directive(csp, "script-src")).not.toContain("unsafe-inline");
  });
});

describe("createNonce", () => {
  it("is 128 random bits, base64, and different every time", () => {
    const nonces = new Set(Array.from({ length: 200 }, createNonce));
    expect(nonces.size).toBe(200);
    for (const nonce of nonces) {
      expect(nonce).toMatch(/^[A-Za-z0-9+/]{22}==$/);
      expect(atob(nonce)).toHaveLength(16);
    }
  });
});
