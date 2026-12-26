import Link from "next/link";
import { ArrowRight } from "lucide-react";
import { Button } from "@/components/ui/button";
import { ViewerIllustration } from "./viewer-illustration";

export function Hero() {
  return (
    <section
      aria-labelledby="hero-title"
      className="grid gap-12 py-14 lg:grid-cols-[1.05fr_1fr] lg:items-center lg:gap-14 lg:py-20"
    >
      <div className="flex flex-col gap-6">
        <p className="type-caption text-accent">Video compliance and remediation</p>
        {/* The struck word is visual rhetoric; the accessible name says it plainly. */}
        <h1
          id="hero-title"
          className="type-display"
          aria-label="Mark it up. Don't guess. Prove it."
        >
          <span aria-hidden="true">
            Mark it up.{" "}
            <span className="text-muted decoration-accent line-through decoration-[0.06em]">
              Guess.
            </span>{" "}
            <span className="whitespace-nowrap">Prove it.</span>
          </span>
        </h1>
        <p className="type-lede text-ink-2 max-w-[38ch]">
          NovaFlow reads a video the way an editor reads a draft: every sampled frame examined by a
          vision-language model, every potential issue marked with where and when, every correction
          approved by a person — and checked again.
        </p>
        <div className="flex flex-wrap gap-3">
          <Button asChild size="lg">
            <Link href="#try">
              Try me
              <ArrowRight aria-hidden="true" className="size-4" strokeWidth={1.5} />
            </Link>
          </Button>
          <Button asChild size="lg" variant="secondary">
            <Link href="/sign-up">Get started</Link>
          </Button>
          <Button asChild size="lg" variant="secondary">
            <Link href="#method">See how it works</Link>
          </Button>
        </div>
        <p className="type-small text-ink-2 border-warning max-w-prose border-l-2 pl-3">
          NovaFlow finds potential issues in sampled frames; it does not certify a video. A person
          makes every decision. The review panel on this page is an illustration; “Try me” shows
          real saved results.
        </p>
      </div>

      <div className="flex flex-col gap-0">
        <ViewerIllustration />
        <dl className="bg-raised border-rule border border-t-0">
          <div className="border-rule grid grid-cols-[4.5rem_1fr] gap-3 border-b px-4 py-3">
            <dt className="type-data text-accent">00:03</dt>
            <dd className="type-small text-ink-2">
              Example annotation: a third-party mark in the upper right.
              <span className="type-caption text-muted mt-1 block">
                Confidence · as reported by the model
              </span>
            </dd>
          </div>
          <div className="grid grid-cols-[4.5rem_1fr] gap-3 px-4 py-3">
            <dt className="type-data text-muted">Fix</dt>
            <dd className="type-small text-ink-2">
              A proposed correction waits for your approval. The original file is never modified.
            </dd>
          </div>
        </dl>
      </div>
    </section>
  );
}
