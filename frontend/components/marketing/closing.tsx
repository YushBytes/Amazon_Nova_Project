import Link from "next/link";
import { Button } from "@/components/ui/button";
import { REPOSITORY_URL } from "@/lib/site";
import { Section } from "./section";

export function Closing() {
  return (
    <Section
      id="follow"
      number="04"
      label="Start"
      title="Try it on one video."
      intro={
        <>
          Create a project, upload an advert and read what NovaFlow marks. A general check needs no
          setup; add a brand policy when you want your own rules checked. The source, the measured
          results and their limits are public.
        </>
      }
    >
      <div className="flex flex-wrap gap-3">
        <Button asChild size="lg">
          <Link href="/sign-up">Get started</Link>
        </Button>
        <Button asChild size="lg" variant="secondary">
          <a href={REPOSITORY_URL} target="_blank" rel="noopener noreferrer">
            View the repository<span className="sr-only"> on GitHub (opens in a new tab)</span>
          </a>
        </Button>
      </div>
    </Section>
  );
}
