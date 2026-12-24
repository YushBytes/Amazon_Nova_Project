import { Section } from "./section";

const PARTS: ReadonlyArray<{ name: string; role: string }> = [
  {
    name: "Runs on your hardware",
    role: "An open-weight vision-language model checks the frames, and separate engines read the words on screen and transcribe speech. By default no video leaves your machine.",
  },
  {
    name: "Checked twice",
    role: "Exact wording is matched against text that was actually read in the frames it looked at. A rule that could not be checked is never shown as passed.",
  },
  {
    name: "Private by design",
    role: "Every project, video and report belongs to one account, and ownership is checked on every request.",
  },
  {
    name: "Survives a restart",
    role: "An accepted analysis is stored before it starts, so an interruption resumes instead of losing work.",
  },
];

const COMPONENTS: ReadonlyArray<[string, string]> = [
  ["FastAPI", "Accounts, ownership, policies, uploads, reports and job submission"],
  ["Worker", "Claims queued jobs under a lease and recovers abandoned ones"],
  ["MongoDB", "Records and the job queue"],
  ["SeaweedFS", "Private, encrypted, S3-compatible media storage"],
  ["FFmpeg", "Frame sampling and corrected videos"],
  ["Ollama", "The local vision-language model"],
  ["RapidOCR and Whisper", "On-screen text and English speech"],
  ["Amazon Bedrock and S3", "Optional, billed cloud mode. Not yet run against the live services"],
];

export function Architecture() {
  return (
    <Section
      id="architecture"
      number="03"
      label="Architecture"
      title="Built to be inspected."
      intro="What you can rely on, and what it is made of."
    >
      <ul className="border-ink border-t">
        {PARTS.map((part) => (
          <li
            key={part.name}
            className="border-rule grid gap-x-6 gap-y-2 border-b py-4 md:grid-cols-[16rem_1fr] md:items-baseline"
          >
            <h3 className="type-h4">{part.name}</h3>
            <p className="type-body text-ink-2 max-w-prose">{part.role}</p>
          </li>
        ))}
      </ul>
      <details>
        <summary className="type-label cursor-pointer">Technical components</summary>
        <dl className="mt-3">
          {COMPONENTS.map(([name, role]) => (
            <div
              key={name}
              className="border-rule grid gap-x-6 border-b py-2.5 md:grid-cols-[16rem_1fr]"
            >
              <dt className="type-label">{name}</dt>
              <dd className="type-small text-ink-2">{role}</dd>
            </div>
          ))}
        </dl>
      </details>
    </Section>
  );
}
