import { describe, expect, it } from "vitest";
import { categoryFrom } from "./policy-editor";

describe("categoryFrom", () => {
  it("derives a valid category from a plain title", () => {
    expect(categoryFrom("No rival cola brands")).toBe("no_rival_cola_brands");
    expect(categoryFrom("Show the 'Terms apply' disclaimer")).toBe(
      "show_the_terms_apply_disclaimer",
    );
  });

  it("matches the server's rule: starts with a letter, at most 40 characters", () => {
    expect(categoryFrom("18+ only")).toBe("only");
    expect(categoryFrom("x".repeat(60))).toHaveLength(40);
    expect(categoryFrom("!")).toBe("");
  });
});
