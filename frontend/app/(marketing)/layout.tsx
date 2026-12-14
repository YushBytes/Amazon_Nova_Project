import { SiteFooter } from "@/components/marketing/site-footer";
import { SiteHeader } from "@/components/marketing/site-header";

export default function MarketingLayout({ children }: { children: React.ReactNode }) {
  return (
    <>
      <SiteHeader />
      <main
        id="main"
        tabIndex={-1}
        className="mx-auto max-w-(--container-marketing) px-5 outline-none md:px-6 lg:px-10"
      >
        {children}
      </main>
      <SiteFooter />
    </>
  );
}
