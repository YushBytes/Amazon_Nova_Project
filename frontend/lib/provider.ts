/**
 * How an analysis provider is named in the UI (ADR 0021). One place, so a
 * test-provider result can never be shown as model output, and local and
 * Amazon Nova results are never confused.
 */
/** A model name without its content digest ("qwen3.5:4b@d8b0..." -> "qwen3.5:4b"). */
export function modelName(modelId: string): string {
  return modelId.split("@")[0] || modelId;
}

export function providerLabel(
  provider: string | null | undefined,
  modelId?: string | null,
): string {
  if (provider === "fixture") return "Test provider (not Amazon Nova)";
  const model = modelId ? modelName(modelId) : "model not reported";
  if (provider === "ollama") return `Local model · ${model}`;
  if (provider === "bedrock") return `Amazon Nova · ${model}`;
  return modelId ? modelName(modelId) : "Not reported";
}
