import { Architecture } from "@/components/marketing/architecture";
import { Closing } from "@/components/marketing/closing";
import { Evidence } from "@/components/marketing/evidence";
import { Hero } from "@/components/marketing/hero";
import { Method } from "@/components/marketing/method";
import { SampleReview } from "@/features/sample-review/sample-review";

export default function LandingPage() {
  return (
    <>
      <Hero />
      <SampleReview />
      <Method />
      <Evidence />
      <Architecture />
      <Closing />
    </>
  );
}
