import { safeNext, signInHref } from "./safe-next";

describe("safeNext", () => {
  it.each([
    ["/projects", "/projects"],
    [
      "/projects/7c2b3c3e-0000-4000-8000-000000000000?tab=settings",
      "/projects/7c2b3c3e-0000-4000-8000-000000000000?tab=settings",
    ],
    ["/account", "/account"],
    ["/dashboard", "/dashboard"],
  ])("keeps the in-app path %s", (input, expected) => {
    expect(safeNext(input)).toBe(expected);
  });

  it.each([
    null,
    undefined,
    "",
    "https://evil.example/projects",
    "//evil.example/projects",
    "/\evil.example",
    "\\evil.example",
    "/%2F%2Fevil.example",
    "/%5Cevil.example",
    "javascript:alert(1)",
    "/projects@evil.example",
    "/projectsx",
    "/sign-in",
    "/\u0000projects",
    "/projects\n",
    "/" + "a".repeat(600),
    " /projects",
  ])("refuses %j and falls back to the dashboard", (input) => {
    expect(safeNext(input as string | null | undefined)).toBe("/dashboard");
  });

  it("drops a fragment and never emits an absolute URL", () => {
    expect(safeNext("/projects#x")).toBe("/projects");
  });

  it("builds a sign-in link that carries only a safe destination", () => {
    expect(signInHref("//evil.example", "expired")).toBe(
      "/sign-in?next=%2Fdashboard&reason=expired",
    );
    expect(signInHref("/projects?q=a")).toBe("/sign-in?next=%2Fprojects%3Fq%3Da");
  });
});
