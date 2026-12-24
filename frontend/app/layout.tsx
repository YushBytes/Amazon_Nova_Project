import type { Metadata, Viewport } from "next";
import { connection } from "next/server";
import localFont from "next/font/local";
import "./globals.css";

// Bundled fonts (SIL OFL, licences beside them): a build needs no network for
// them, and browsers never contact a font service. Latin subset, weight axis
// only: the optical-size axis more than doubled the font download.
const serif = localFont({
  src: "./fonts/newsreader-latin.woff2",
  weight: "200 800",
  variable: "--font-newsreader",
  display: "swap",
  adjustFontFallback: "Times New Roman",
});
const sans = localFont({
  src: "./fonts/ibm-plex-sans-latin.woff2",
  weight: "400 600",
  variable: "--font-plex-sans",
  display: "swap",
});
const mono = localFont({
  src: [
    { path: "./fonts/ibm-plex-mono-400-latin.woff2", weight: "400" },
    { path: "./fonts/ibm-plex-mono-500-latin.woff2", weight: "500" },
  ],
  variable: "--font-plex-mono",
  display: "swap",
});

export const metadata: Metadata = {
  title: {
    default: "NovaFlow — video compliance, marked up and verified",
    template: "%s · NovaFlow",
  },
  description:
    "NovaFlow checks a video advert against your brand's own rules with local AI, marks where and when each issue appears, and keeps a person in charge of every correction.",
};

export const viewport: Viewport = {
  themeColor: "#f5f3ee",
};

export default async function RootLayout({ children }: { children: React.ReactNode }) {
  // Every page renders per request so each response carries its own CSP
  // nonce (proxy.ts). A prerendered page would reuse one nonce for everyone.
  await connection();
  return (
    <html lang="en" className={`${serif.variable} ${sans.variable} ${mono.variable}`}>
      <body>
        <a
          href="#main"
          className="type-label bg-ink text-raised fixed top-2 left-2 z-50 -translate-y-20 px-4 py-2 focus:translate-y-0"
        >
          Skip to content
        </a>
        {children}
      </body>
    </html>
  );
}
