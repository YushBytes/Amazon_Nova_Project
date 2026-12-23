import { Badge } from "@/components/ui/badge";
import type { Tone } from "@/components/ui/tone";
import { Section } from "./section";

// Evidence levels from docs/architecture/SYSTEM_ARCHITECTURE.md §1.
const LAYERS: ReadonlyArray<{ name: string; role: string; evidence: string; tone: Tone }> = [
  {
    name: "FastAPI service",
    role: "Authentication, an ownership check on every user-owned resource, durable job submission.",
    evidence: "Integration-tested on the local stack",
    tone: "success",
  },
  {
    name: "Worker process",
    role: "Claims queued jobs under a lease, recovers abandoned ones, and retries only failures that could succeed later.",
    evidence: "Integration-tested on the local stack",
    tone: "success",
  },
  {
    name: "MongoDB",
    role: "Accounts, ownership and the job queue itself.",
    evidence: "Integration-tested",
    tone: "success",
  },
  {
    name: "FFmpeg",
    role: "Frame extraction at one per second, and building corrected videos.",
    evidence: "Integration-tested",
    tone: "success",
  },
  {
    name: "Local models · Ollama",
    role: "Default: an open-weight vision-language model analyses frames and plans review steps on your own hardware.",
    evidence: "Measured on synthetic scenes",
    tone: "success",
  },
  {
    name: "SeaweedFS",
    role: "Default: private, persistent, S3-compatible media storage with encryption at rest.",
    evidence: "Integration-tested",
    tone: "success",
  },
  {
    name: "Amazon Bedrock · Nova",
    role: "Optional cloud mode for the same analysis and planning, billed per call.",
    evidence: "Not yet run on live AWS",
    tone: "warning",
  },
  {
    name: "Amazon S3",
    role: "Optional cloud media storage, same contract as the local store.",
    evidence: "Not yet run on live AWS",
    tone: "warning",
  },
];

export function Architecture() {
  return (
    <Section
      id="architecture"
      number="03"
      label="Architecture"
      title="Built to be inspected."
      intro="Two processes, explicit state machines and a human approval gate. Each part below carries the evidence that exists for it today."
    >
      <ol className="border-ink border-t">
        {LAYERS.map((layer) => (
          <li
            key={layer.name}
            className="border-rule grid gap-x-6 gap-y-2 border-b py-4 md:grid-cols-[16rem_1fr] md:items-baseline"
          >
            <div className="flex flex-col items-start gap-2">
              <h3 className="type-h4">{layer.name}</h3>
              <Badge tone={layer.tone}>{layer.evidence}</Badge>
            </div>
            <p className="type-body text-ink-2 max-w-prose">{layer.role}</p>
          </li>
        ))}
      </ol>
      <p className="type-small text-muted max-w-prose">
        Also built and running locally: per-project brand policies, retrieval over guideline
        documents, a bounded review workflow with human approvals, on-screen text recognition and
        English transcription.
      </p>
    </Section>
  );
}
