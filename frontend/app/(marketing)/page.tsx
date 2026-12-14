import { Architecture } from "@/components/marketing/architecture";
import { Closing } from "@/components/marketing/closing";
import { Evidence } from "@/components/marketing/evidence";
import { Hero } from "@/components/marketing/hero";
import { Method } from "@/components/marketing/method";

export default function LandingPage() {
  return (
    <>
      <Hero />
      <Method />
      <Evidence />
      <Architecture />
      <Closing />
    </>
  );
}
