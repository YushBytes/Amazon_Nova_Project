"use client";

import { useEffect, useRef, useState } from "react";
import { Section } from "@/components/marketing/section";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils/cn";
import run from "./run.json";

// "Try me" (DESIGN.md §6): replays one saved, real run. Every finding, time and
// verdict comes from run.json, a copy of site/media/try/run.json (a test compares
// them). Only ANSWERS is ours: we made the advert, so we know what is in it.
const DURATION = 12;
const ANSWERS = [
  { real: true, text: "It is a real problem. The red can is a rival's product." },
  { real: true, text: "It is a real problem. The words are on screen from 0:09." },
  {
    real: true,
    text: "It is a real problem. The notice never appears. The model thought it saw it; the text check did not find it, so NovaFlow asks a person.",
  },
  {
    real: false,
    text: "It is a false alarm. The model's own note says there is no claim. NovaFlow marked it as unconfirmed instead of hiding it.",
  },
];
const CERTAINTY: Record<string, string> = {
  text_confirmed: "Confirmed by text read on screen",
  text_not_found: "Text not found on screen",
  needs_confirmation: "Needs your confirmation",
};
const METHODS = [
  { value: "blur", label: "Blur", help: "Softens the region. The colours stay." },
  { value: "mask", label: "Solid mask", help: "Covers the region completely." },
] as const;
type Method = (typeof METHODS)[number]["value"];
type Step = "rules" | "issues" | "correct" | "result";

const TITLES: Record<Step, string> = {
  rules: "Know the rules",
  issues: `${run.issues.length} issues to review`,
  correct: "Correct the rival can",
  result: "",
};
const STEPS: Step[] = ["rules", "issues", "correct", "result"];

const took = (seconds: number) =>
  seconds >= 60 ? `${Math.floor(seconds / 60)} min ${seconds % 60} s` : `${seconds} s`;

function Chip({
  pressed,
  onClick,
  children,
}: {
  pressed: boolean;
  onClick: () => void;
  children: React.ReactNode;
}) {
  return (
    <button
      type="button"
      aria-pressed={pressed}
      onClick={onClick}
      className={cn(
        "type-small border-control min-h-8 rounded-sm border px-3 py-1",
        pressed ? "bg-ink text-raised border-ink" : "hover:bg-sunken",
      )}
    >
      {children}
    </button>
  );
}

export function SampleReview() {
  const [step, setStep] = useState<Step>("rules");
  const [selected, setSelected] = useState<number | null>(null);
  const [decisions, setDecisions] = useState<Record<number, boolean>>({});
  const [method, setMethod] = useState<Method | null>(null);
  const [version, setVersion] = useState<"original" | Method>("original");
  const [time, setTime] = useState(0);
  const video = useRef<HTMLVideoElement>(null);
  const target = useRef(0);
  const heading = useRef<HTMLHeadingElement>(null);
  const moved = useRef(false);

  // After a step change the person reads the new step first; never on page load.
  useEffect(() => {
    if (moved.current) heading.current?.focus();
  }, [step, method]);

  function applySeek() {
    const v = video.current;
    if (!v || v.readyState < 1) return; // onLoadedMetadata applies it
    v.pause();
    v.currentTime = target.current;
  }
  function seek(seconds: number) {
    target.current = seconds;
    applySeek();
  }
  function go(next: Step) {
    moved.current = true;
    setStep(next);
  }
  function show(next: "original" | Method, seconds: number) {
    target.current = seconds;
    if (next === version) applySeek();
    else setVersion(next); // a new <video>; it seeks once its metadata is in
  }
  function select(index: number) {
    setSelected(index);
    setStep("issues");
    seek(run.issues[index]?.at ?? 0);
  }
  function toResult(next: Method) {
    setMethod(next);
    setSelected(null);
    show(next, 6);
    go("result");
  }
  function restart() {
    setSelected(null);
    setDecisions({});
    setMethod(null);
    show("original", 0);
    go("rules");
  }

  const issue = selected === null ? undefined : run.issues[selected];
  const box =
    issue?.box && issue.start !== null && time >= issue.start - 0.02 && time < issue.end
      ? issue.box
      : null;
  const decided = Object.keys(decisions).length;
  const fix = method ? run.corrections[method] : null;
  const passed = fix?.outcome === "verified";
  const other: Method = method === "blur" ? "mask" : "blur";

  return (
    <Section
      id="try"
      number="00"
      label="Try me"
      title="You are the reviewer."
      intro="Check a 12-second advert for Larkspur, an invented drink brand. Find the problems, fix one, and see whether the fix worked. No account needed."
    >
      <p className="type-small text-ink-2 border-warning max-w-prose border-l-2 pl-3">
        <strong className="font-semibold">These are saved results from a real run.</strong> The AI
        model produced every finding and verdict on 24 December 2026. Nothing is analysed while you
        click.
      </p>
      <div className="grid gap-8 lg:grid-cols-[1.35fr_1fr] lg:items-start">
        <div className="viewer bg-viewer text-viewer-text flex flex-col lg:sticky lg:top-6">
          <div className="relative aspect-video overflow-hidden">
            <video
              key={version}
              ref={video}
              src={`/sample/${version}.mp4`}
              controls
              muted
              playsInline
              preload="metadata"
              className="size-full"
              aria-label={
                version === "original" ? "Sample advert" : `Corrected advert (${version})`
              }
              onLoadedMetadata={applySeek}
              onTimeUpdate={(e) => setTime(e.currentTarget.currentTime)}
              onSeeked={(e) => setTime(e.currentTarget.currentTime)}
            />
            {box ? (
              <div
                data-testid="sample-region"
                className="border-viewer-finding bg-accent-soft pointer-events-none absolute border-[1.5px]"
                style={{
                  top: `${box[0]! / 10}%`,
                  left: `${box[1]! / 10}%`,
                  height: `${(box[2]! - box[0]!) / 10}%`,
                  width: `${(box[3]! - box[1]!) / 10}%`,
                }}
              />
            ) : null}
          </div>
          {step === "issues" ? (
            <div
              role="group"
              aria-label="Issues on the timeline"
              className="bg-viewer-raised relative mx-4 my-3 h-8"
            >
              {run.issues.map((item, index) =>
                item.start === null || item.end === null ? null : (
                  <button
                    key={item.issue_id}
                    type="button"
                    aria-pressed={selected === index}
                    aria-label={`${item.title}, ${item.time_label}`}
                    onClick={() => select(index)}
                    className={cn(
                      "type-data focus-visible:outline-viewer-focus absolute inset-y-0 truncate border px-1",
                      selected === index
                        ? "bg-viewer-text text-viewer border-viewer-text"
                        : "border-viewer-finding text-viewer-finding",
                    )}
                    style={{
                      left: `${(item.start / DURATION) * 100}%`,
                      width: `${((item.end - item.start) / DURATION) * 100}%`,
                    }}
                  >
                    {item.time_label}
                  </button>
                ),
              )}
            </div>
          ) : null}
          <p className="type-small text-viewer-muted px-4 py-3">
            {version === "original"
              ? "Original advert. It has no sound."
              : `Corrected video, ${version} from 0:04 to 0:09. The original is unchanged.`}
          </p>
        </div>

        <div className="flex flex-col gap-4">
          <p className="type-caption text-muted">Step {STEPS.indexOf(step) + 1} of 4</p>
          <h3 ref={heading} tabIndex={-1} className="type-h3 scroll-mt-6">
            {step === "result"
              ? passed
                ? "The rival is no longer detected"
                : "The rival is still visible"
              : TITLES[step]}
          </h3>

          {step === "rules" ? (
            <>
              <p>
                Larkspur gave NovaFlow three rules. Play the advert first if you like, and see what
                you spot.
              </p>
              <ul className="border-ink border-t">
                {run.rules.map((rule) => (
                  <li key={rule.title} className="border-rule flex flex-col border-b py-3">
                    <span className="type-label">{rule.title}</span>
                    <span className="type-small text-ink-2">
                      {rule.kind === "required_visual" ? "Must show" : "Must not show"}: “
                      {rule.phrase}”
                    </span>
                  </li>
                ))}
              </ul>
              <Button className="self-start" onClick={() => go("issues")}>
                Check this advert
              </Button>
            </>
          ) : null}

          {step === "issues" ? (
            <>
              <p>
                NovaFlow looked at {run.frames} frames. The real analysis took{" "}
                {took(run.analysis_seconds)} on a laptop; you are seeing its saved result.
              </p>
              <ol className="border-ink border-t">
                {run.issues.map((item, index) => {
                  const choice = decisions[index];
                  const answer = ANSWERS[index]!;
                  return (
                    <li key={item.issue_id} className="border-rule border-b">
                      <button
                        type="button"
                        aria-expanded={selected === index}
                        onClick={() => select(index)}
                        className="hover:bg-sunken flex w-full flex-col gap-1 py-3 text-left"
                      >
                        <span className="type-label">{item.title}</span>
                        <span className="type-small text-muted">
                          {item.time_label} · {item.severity} severity
                          {choice === undefined ? "" : " · you decided"}
                        </span>
                      </button>
                      {selected === index ? (
                        <div className="flex flex-col gap-3 pb-4">
                          <dl className="type-small text-ink-2 grid gap-1">
                            <dt className="text-muted">What was observed</dt>
                            <dd>{item.observed}</dd>
                            <dt className="text-muted">Your rule</dt>
                            <dd>{item.rule_title}</dd>
                            <dt className="text-muted">How certain</dt>
                            <dd>
                              {CERTAINTY[item.certainty]}. {item.certainty_basis}
                            </dd>
                          </dl>
                          <div role="group" aria-label="Your decision" className="flex gap-2">
                            {[true, false].map((real) => (
                              <Chip
                                key={String(real)}
                                pressed={choice === real}
                                onClick={() => setDecisions((d) => ({ ...d, [index]: real }))}
                              >
                                {real ? "Real problem" : "False alarm"}
                              </Chip>
                            ))}
                          </div>
                          <p role="status" className="type-small">
                            {choice === undefined ? null : (
                              <>
                                <strong className="font-semibold">
                                  {choice === answer.real ? "Correct." : "Not quite."}
                                </strong>{" "}
                                {answer.text}
                              </>
                            )}
                          </p>
                        </div>
                      ) : null}
                    </li>
                  );
                })}
              </ol>
              <p className="type-small text-muted">
                {decided
                  ? `You decided ${decided} of ${run.issues.length}.`
                  : "Open an issue to see it in the video, then decide."}
              </p>
              <Button
                className="self-start"
                onClick={() => {
                  setSelected(0);
                  seek(6);
                  go("correct");
                }}
              >
                Next: correct the rival can
              </Button>
            </>
          ) : null}

          {step === "correct" ? (
            <>
              <p>
                NovaFlow suggests the region and the time, 0:04 to 0:09. You choose how to hide the
                can. Nothing happens without your approval, and the original video is never changed.
              </p>
              <div role="radiogroup" aria-label="Correction method" className="flex flex-col gap-2">
                {METHODS.map((m) => (
                  <label
                    key={m.value}
                    className="type-small border-control has-[:checked]:border-ink flex cursor-pointer items-center gap-3 rounded-sm border px-3 py-2"
                  >
                    <input
                      type="radio"
                      name="sample-method"
                      value={m.value}
                      checked={method === m.value}
                      onChange={() => setMethod(m.value)}
                    />
                    <span>
                      <span className="type-label block">{m.label}</span>
                      {m.help}
                    </span>
                  </label>
                ))}
              </div>
              <Button
                className="self-start"
                disabled={!method}
                onClick={() => method && toResult(method)}
              >
                Approve and see the result
              </Button>
            </>
          ) : null}

          {step === "result" && fix && method ? (
            <>
              <p>
                NovaFlow analysed the corrected video again. That took {took(fix.check_seconds)} in
                the real run.
              </p>
              <p className={cn("border-l-2 pl-3", passed ? "border-success" : "border-danger")}>
                <strong className="font-semibold">
                  {passed ? "Correction worked." : "Correction failed."}
                </strong>{" "}
                {fix.explanation}
              </p>
              <p>
                {passed
                  ? "Look closely: a thin edge of the can still shows beside the mask. “No longer detected” is a check, not a guarantee. A reviewer can widen the region and run it again."
                  : `The name can no longer be read, but the model still recognised the red can at ${fix.still_seen_at
                      .map((t) => `0:0${t}`)
                      .join(", ")}. NovaFlow reports that instead of claiming success.`}
              </p>
              <div role="group" aria-label="Video version" className="flex gap-2">
                <Chip
                  pressed={version === "original"}
                  onClick={() => show("original", video.current?.currentTime ?? 6)}
                >
                  Original
                </Chip>
                <Chip
                  pressed={version !== "original"}
                  onClick={() => show(method, video.current?.currentTime ?? 6)}
                >
                  Corrected
                </Chip>
              </div>
              <h4 className="type-h4">Still open in this video</h4>
              <ul className="type-small text-ink-2 list-disc pl-5">
                {fix.remaining.map((title) => (
                  <li key={title}>{title}</li>
                ))}
              </ul>
              {passed ? (
                <p className="type-small text-muted">
                  The false alarm from step 2 did not come back in this check. Small models are not
                  perfectly consistent, which is why a person decides.
                </p>
              ) : null}
              <div className="flex flex-wrap gap-3">
                <Button variant={passed ? "secondary" : "primary"} onClick={() => toResult(other)}>
                  Try {other === "mask" ? "the solid mask" : "blur"} instead
                </Button>
                <Button variant="secondary" onClick={restart}>
                  Start again
                </Button>
              </div>
            </>
          ) : null}
        </div>
      </div>
      <p className="type-small text-muted">The advert and its brands are invented.</p>
    </Section>
  );
}
