import { Badge } from "@/components/ui/badge";
import type { Tone } from "@/components/ui/tone";
import { Section } from "./section";

// Evidence levels from docs/architecture/SYSTEM_ARCHITECTURE.md §1.
const LAYERS: ReadonlyArray<{ name: string; role: string; evidence: string; tone: Tone }> = [
  {
    name: "FastAPI service",
    role: "Authentication, an ownership check on every user-owned resource, durable job submission.",
    evidence: "Tested · services stubbed",
    tone: "success",
  },
  {
    name: "Worker process",
    role: "Claims queued jobs under a lease, recovers abandoned ones, and retries only failures that could succeed later.",
    evidence: "Tested · services stubbed",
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
    name: "Amazon Bedrock · Nova Pro",
    role: "Per-frame visual analysis that returns structured findings.",
    evidence: "Not yet run on live AWS",
    tone: "warning",
  },
  {
    name: "Amazon S3 · DynamoDB",
    role: "Private media storage and per-frame results.",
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
        Planned next: per-project brand policies, retrieval over guideline documents, agent
        workflows that call these services as tools, and audio and on-screen-text analysis. None of
        these exist yet.
      </p>
    </Section>
  );
}
