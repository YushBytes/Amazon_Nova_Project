import { describe, expect, it } from "vitest";
import { providerLabel } from "./provider";

describe("providerLabel", () => {
  it("never presents test output as a model, and names local and Nova apart", () => {
    expect(providerLabel("fixture", "fixture/scripted-v1")).toBe("Test provider (not Amazon Nova)");
    expect(providerLabel("ollama", "qwen3.5:4b@d8b0f5e9760c")).toBe(
      "Local model · qwen3.5:4b@d8b0f5e9760c",
    );
    expect(providerLabel("bedrock", "amazon.nova-pro-v1:0")).toBe(
      "Amazon Nova · amazon.nova-pro-v1:0",
    );
    expect(providerLabel("ollama", null)).toBe("Local model · model not reported");
    expect(providerLabel(undefined, null)).toBe("Not reported");
  });
});
