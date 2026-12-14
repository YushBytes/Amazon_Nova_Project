import { DEVELOPMENT_API_URL, parseApiBaseUrl } from "./env";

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
