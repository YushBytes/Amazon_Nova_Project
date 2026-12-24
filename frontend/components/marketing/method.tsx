import { Section } from "./section";

const STEPS: ReadonlyArray<{ n: string; title: string; body: string }> = [
  {
    n: "01",
    title: "Upload",
    body: "The video is stored privately under your account. Ids cannot be guessed, and another user cannot read it.",
  },
  {
    n: "02",
    title: "Analyze",
    body: "Frames are sampled and each is examined by a vision-language model running on your own hardware by default. The words on screen are read separately.",
  },
  {
    n: "03",
    title: "Review",
    body: "Repeated findings become one issue with its time range, the rule it relates to, how certain NovaFlow is and what to do next. Every underlying finding stays available as evidence.",
  },
  {
    n: "04",
    title: "Remediate",
    body: "You approve a correction — blur, a solid mask or a replacement image, fixed or following the object — and NovaFlow renders a new video. It does not inpaint, and the original is never modified.",
  },
  {
    n: "05",
    title: "Verify",
    body: "The corrected video is analysed again from scratch. Only that evidence can mark a correction verified.",
  },
  {
    n: "06",
    title: "Policies & knowledge",
    body: "Your own rules — what must not appear, what must appear, exact on-screen text and spoken phrases — with your guideline documents cited beside each rule. Required on-screen text is checked by reading it, not by a model's guess.",
  },
];

export function Method() {
  return (
    <Section
      id="method"
      number="01"
      label="Method"
      title="Six steps, each one you can check."
      intro="Compliance work fails quietly when a tool guesses. NovaFlow records what it did at every step, and a person approves every change."
    >
      <ol className="border-ink border-t">
        {STEPS.map((step) => (
          <li
            key={step.n}
            className="border-rule grid gap-x-6 gap-y-2 border-b py-5 md:grid-cols-[3rem_14rem_1fr] md:items-baseline"
          >
            <span className="type-data text-muted">{step.n}</span>
            <h3 className="type-h3">{step.title}</h3>
            <p className="type-body text-ink-2 max-w-prose">{step.body}</p>
          </li>
        ))}
      </ol>
    </Section>
  );
}
