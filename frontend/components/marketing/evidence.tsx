import { cn } from "@/lib/utils/cn";
import { Section } from "./section";

// The real per-finding record (backend/prompts.py, detections.py and
// GET /violations). Field meanings, not marketing.
const FIELDS: ReadonlyArray<{ field: string; meaning: string }> = [
  {
    field: "timestamp",
    meaning: "Seconds from the start of the video, taken from the sampled frame.",
  },
  { field: "frame_number", meaning: "Which sampled frame the finding belongs to." },
  {
    field: "bounding_box",
    meaning:
      "The region as [ymin, xmin, ymax, xmax] on a 0–1000 scale. A malformed box is dropped, never guessed.",
  },
  { field: "category · description", meaning: "What the model says it saw, in its own words." },
  {
    field: "confidence",
    meaning:
      "As reported by the model. If it reported none, NovaFlow shows “Not reported” — never 0%.",
  },
  {
    field: "risk_level",
    meaning:
      "The label the model gave, shown as given rather than mapped to a severity it may not mean.",
  },
];

export function Evidence() {
  return (
    <Section
      id="evidence"
      number="02"
      label="Evidence"
      title="A finding is a record, not a verdict."
      intro="Model output is treated as untrusted input: validated, kept when sound, dropped when not, and never filled in with defaults."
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
