import { DEVELOPMENT_API_URL, parseApiBaseUrl, parseUploadOrigin } from "./env";

describe("parseApiBaseUrl", () => {
  it("falls back to localhost outside production when unset", () => {
    expect(parseApiBaseUrl(undefined, "development")).toBe(DEVELOPMENT_API_URL);
    expect(parseApiBaseUrl("   ", "test")).toBe(DEVELOPMENT_API_URL);
  });

  it("refuses a production build without a URL", () => {
    expect(() => parseApiBaseUrl(undefined, "production")).toThrow(
      /required for a production build/,
    );
    expect(() => parseApiBaseUrl("", "production")).toThrow(/required/);
  });

  it("normalises a valid origin", () => {
    expect(parseApiBaseUrl("https://api.example.com/", "production")).toBe(
      "https://api.example.com",
    );
    expect(parseApiBaseUrl(" http://localhost:8000 ", "development")).toBe("http://localhost:8000");
  });

  it.each([
    ["not a url", /absolute URL/],
    ["ftp://files.example.com", /http or https/],
    ["https://api.example.com/v1", /no path/],
    ["https://api.example.com/?debug=1", /no path/],
    ["https://user:secret@api.example.com", /credentials/],
  ])("rejects %s", (value, message) => {
    expect(() => parseApiBaseUrl(value, "production")).toThrow(message);
  });

  it("never echoes a rejected value, which could contain a credential", () => {
    expect(() => parseApiBaseUrl("https://user:secret@api.example.com", "production")).toThrow(
      expect.objectContaining({ message: expect.not.stringContaining("secret") }),
    );
  });
});

describe("parseUploadOrigin", () => {
  it("is absent unless configured", () => {
    expect(parseUploadOrigin(undefined)).toBeNull();
    expect(parseUploadOrigin("  ")).toBeNull();
  });

  it("reduces a configured value to its exact origin", () => {
    expect(parseUploadOrigin("http://127.0.0.1:5000/")).toBe("http://127.0.0.1:5000");
  });

  it.each(["*", "s3.amazonaws.com", "https://bucket.s3.amazonaws.com/path", "ftp://x"])(
    "refuses %s without echoing it",
    (value) => {
      expect(() => parseUploadOrigin(value)).toThrow(/^NEXT_PUBLIC_UPLOAD_ORIGIN /);
    },
  );
});

describe("same-origin deployment (ADR 0029)", () => {
  it("accepts a same-origin API path and builds URLs under it", async () => {
    const { apiUrl, apiCspSource } = await import("./env");
    expect(parseApiBaseUrl("/api", "production")).toBe("/api");
    expect(parseApiBaseUrl("/api/", "production")).toBe("/api");
    expect(apiUrl("/auth/me", "/api")).toBe("/api/auth/me");
    expect(apiCspSource("/api")).toBe("'self'");
    // The absolute form is unchanged.
    expect(apiUrl("/auth/me", "http://localhost:8000")).toBe("http://localhost:8000/auth/me");
    expect(apiCspSource("http://localhost:8000")).toBe("http://localhost:8000");
  });

  it.each(["//evil.example", "/api?x=1", "/api#a", "/a b", "/../etc", "/api/./x"])(
    "rejects %s as an API path",
    (value) => {
      expect(() => parseApiBaseUrl(value, "production")).toThrow(/same-origin path/);
    },
  );

  it("treats same-origin uploads as a keyword, not an origin", async () => {
    const { SAME_ORIGIN } = await import("./env");
    expect(parseUploadOrigin("same-origin")).toBe(SAME_ORIGIN);
  });
});
