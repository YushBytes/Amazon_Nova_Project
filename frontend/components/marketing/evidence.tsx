import { cn } from "@/lib/utils/cn";
import { Section } from "./section";

// What every issue answers (backend/issues.py, ADR 0030). Meanings, not marketing.
const FIELDS: ReadonlyArray<{ field: string; meaning: string }> = [
  {
    field: "When",
    meaning: "The time range in the sampled frames, with a link to each frame it was seen in.",
  },
  {
    field: "Where",
    meaning: "The highlighted region of the frame. A malformed region is dropped, never guessed.",
  },
  { field: "What", meaning: "What was seen, in the model's words or as text read on screen." },
  { field: "Why", meaning: "Your own rule's wording — never an invented consequence." },
  {
    field: "How certain",
    meaning:
      "Confirmed by text read on screen, by a close-up reading, or the model's judgment alone. Never an invented percentage.",
  },
  {
    field: "What to do",
    meaning:
      "A recommended action. A correction always waits for your approval and is then checked again.",
  },
];

export function Evidence() {
  return (
    <Section
      id="evidence"
      number="02"
      label="Evidence"
      title="A finding is a record, not a verdict."
      intro="Model output is treated as untrusted input: validated, kept when sound, dropped when not, and never filled in with defaults. What reaches you is an issue that answers six questions."
    >
      <dl className="border-ink grid border-t md:grid-cols-2">
        {FIELDS.map(({ field, meaning }, index) => (
          <div
            key={field}
            className={cn(
              "border-rule flex flex-col gap-2 border-b py-5 md:pr-8",
              index % 2 === 1 && "md:border-l md:pl-8",
            )}
          >
            <dt className="type-data text-ink">{field}</dt>
            <dd className="type-body text-ink-2">{meaning}</dd>
          </div>
        ))}
      </dl>
    </Section>
  );
}
