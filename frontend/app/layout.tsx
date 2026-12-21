import type { Metadata, Viewport } from "next";
import { connection } from "next/server";
import { IBM_Plex_Mono, IBM_Plex_Sans, Newsreader } from "next/font/google";
import "./globals.css";

// Self-hosted at build time by next/font: browsers never contact Google.
// Weight axis only: the optical-size axis more than doubled the font
// download (measured 130 KiB) and was the main LCP cost on mobile.
const serif = Newsreader({
  subsets: ["latin"],
  variable: "--font-newsreader",
  display: "swap",
});
const sans = IBM_Plex_Sans({
  subsets: ["latin"],
  weight: ["400", "500", "600"],
  variable: "--font-plex-sans",
  display: "swap",
});
const mono = IBM_Plex_Mono({
  subsets: ["latin"],
  weight: ["400", "500"],
  variable: "--font-plex-mono",
  display: "swap",
});

export const metadata: Metadata = {
  title: {
    default: "NovaFlow — video compliance, marked up and verified",
    template: "%s · NovaFlow",
  },
  description:
    "NovaFlow examines video frame by frame with a vision-language model, on your own hardware or with Amazon Nova, marks where and when each potential issue appears, and keeps a person in charge of every correction. In active development.",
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
