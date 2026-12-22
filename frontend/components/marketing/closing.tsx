import Link from "next/link";
import { Button } from "@/components/ui/button";
import { CURRENT_PHASE, REPOSITORY_URL } from "@/lib/site";
import { Section } from "./section";

export function Closing() {
  return (
    <Section
      id="follow"
      number="04"
      label="Status"
      title="Follow the build in the open."
      intro={
        <>
          Current stage — {CURRENT_PHASE}. Every capability on this page is built and tested
          locally; the live Amazon Nova run waits for authorization. Each claim is backed by
          evidence in the repository.
        </>
      }
    >
      <div className="flex flex-wrap gap-3">
        <Button asChild size="lg">
          <a href={REPOSITORY_URL} target="_blank" rel="noopener noreferrer">
            View the repository<span className="sr-only"> on GitHub (opens in a new tab)</span>
          </a>
        </Button>
        <Button asChild size="lg" variant="secondary">
          <Link href="/status">Check system status</Link>
        </Button>
      </div>
    </Section>
  );
}
