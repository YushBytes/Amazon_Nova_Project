# Frontend reference research (upgrade Phase 1)

Conducted 2026-12-13. Every source below was actually opened on that date;
anything that could not be loaded is marked. No paid or metered operation was
used: Sitepeel library files and 21st.dev `find` are free; no 21st.dev
`create`, no component code fetched, no Sitepeel page measurement.

## 1. DESIGN.md library (Sitepeel / `Josephbadigar/design-md`)

**Source.** Sitepeel MCP (`search_design_library`, `get_design_md` on stored
library files) and the GitHub repository README + LICENSE. The repository is
Sitepeel's library exported to GitHub (daily sync, 409 brands in 14
categories, Google Stitch DESIGN.md format: YAML tokens then prose rules).

**Licence.** **CC BY 4.0.** Anything adapted must credit the creator, link the
material and the licence, and indicate changes. Sitepeel's FAQ adds that each
file is an independent measurement, "not made or approved by the site's
owner", and asks users not to copy logos, names or content.
*The README's credit wording was only seen in summary; verify before quoting.*

**References examined** (stored files, summary detail):

| Brand | Why it was relevant | Measured traits we learned from |
| :-- | :-- | :-- |
| Runway (`runwayml.com`) | AI video, closest product category | Light, single vivid indigo `#2B22FA`, one neutral sans, 56px display at weight 400 — restraint over spectacle |
| Luma (`lumalabs.ai`) | AI video, dark | Pure black, white, one warm secondary; tight negative tracking (−0.04em) on display |
| Harvey (`harvey.ai`) | AI for a regulated profession (law) — trust | Monochrome warm paper `#FAFAF9`, serif display 72/1.05, almost no colour: authority from typography |
| incident.io | Operational tooling with an editorial voice | Serif display 80/1.0 at −0.04em with a sans body; one hot accent `#F25533` |
| Modal (`modal.com`) | Dark technical infrastructure | Near-black green-tinted `#040804`, mono secondary face, muted body `#A8ABA6` |
| Linear (`linear.app`) | Benchmark for dense professional app UI | `#08090A`, Inter Variable at 590 weight, Berkeley Mono for data; colour reserved for meaning |
| Retool, Darkroom, Jitter, 1Password, Anthropic, Claude, Cursor, Hugging Face, Krea, Perplexity, Pinecone, Replicate | Seen in search results (theme, fonts, palette) only | Pattern confirmation: tonal surfaces, one accent, mono for data |

**Patterns adopted.** One accent colour that carries meaning; serif or
high-contrast display type for authority on marketing pages only; a monospace
face for timecodes, ids and states; tonal surfaces rather than shadows; tight
display tracking. **Patterns rejected.** Copying any brand's palette or type
pairing wholesale; multi-accent gradients.

## 2. React Bits (`reactbits.dev`, `DavidHDev/react-bits`)

**Licence.** **MIT + Commons Clause v1.0.** Commercial *use* in a product is
allowed; components may **not** be sold, sublicensed or redistributed ("alone,
in a bundle, or as a ported version"). Using a component inside NovaFlow's own
site is fine; publishing NovaFlow's adapted copy as a reusable component
library would not be. Keep each adapted file's origin noted in a header
comment.

**Catalogue reviewed.** Category pages for Text Animations (33), Animations
(39), Components (48), Backgrounds (63), plus individual pages for 27
components. Install via shadcn registry (`@react-bits/<Name>-TS-TW`), jsrepo,
or copy-paste; JS/TS × CSS/Tailwind variants.

**Unknowns.** Per-component dependencies (gsap, motion, ogl, three) live in a
JavaScript-rendered Code tab that could not be fetched; **no page states
`prefers-reduced-motion` support**. Both must be checked in source before any
adoption.

| Component | Verdict | Reason |
| :-- | :-- | :-- |
| Count Up | **Candidate** (Phase 10 reports only) | Animating real numbers is meaningful; must render the final value immediately under reduced motion |
| Animated Content / Fade Content | **Candidate**, or replace with ~20 lines of `motion` | Section reveal; likely cheaper to write with the chosen motion library than to import |
| Stepper | **Candidate (Phase 2+)** | Multi-step flows (project setup) |
| Animated List | **Candidate (Phase 3+)** | Findings list with keyboard selection — check its a11y |
| Split Text / Blur Text | Considered, **rejected for now** | Letter-by-letter hero reveals are the most recognisable "template" tell; harms readability |
| Decrypted Text / Letter Glitch / Shiny Text | **Rejected** | "Hacker" and chrome effects signal gimmick, not compliance |
| Aurora, Beams, Threads, Lightning, Dot Grid, Grid Motion | **Rejected** | Continuous decorative WebGL/canvas backgrounds: prohibited pattern, battery and performance cost |
| Spotlight Card, Magnet, Click Spark, Gooey Nav, Dock, Glass Surface | **Rejected** | Decoration-only motion; glass and cursor effects are listed prohibited patterns |
| Noise (film grain) | **Considered** for Direction A only | A static grain texture could support the cinematic idea; must be a static image, not an animated canvas |

## 3. MotionSites (`motionsites.ai`)

**What it is.** A paid library of AI website prompts, 3D templates, animated
backgrounds and tutorials. The gallery is JavaScript-rendered; it was viewed
once in a real browser (Playwright + Chrome, homepage, one scroll). **Terms**
allow building with purchased prompts but forbid redistributing them and
forbid scraping — so it was used for inspiration only, nothing copied, no
paid content opened.

**Observed (homepage gallery).** Mostly consumer brand sites (food, fashion,
automotive, portfolio). Transferable techniques:

- *One protagonist object* per hero, lit, with everything else quiet.
- *Oversized editorial display type* with numbered sections ("01").
- *"The Long Look"* — a filmstrip receding in perspective; the most relevant
  motif for a video product.
- *"Ambrel"* — a single beam of light in a dark field as the only motion.

**Not obtained.** Category pages (AI products, SaaS & tech) and per-site
detail; the gallery offered filter labels without links.

## 4. 21st.dev

**Used:** `find` (free) for components and real-site sections. **Not used:**
`create`, publishing, component code fetches (none needed before approval).

| Searched for | Results examined | Verdict |
| :-- | :-- | :-- |
| Video timeline scrubber | Timeline Playback Scrubber (paceui), Scroll-Linked Video Scrubber, Filmstrip Scrub (motiq), Playback Scrubber, Timeline Scrubber | **Pattern reference for Phase 3** (findings on a timeline). Filmstrip Scrub is closest. Not installed in Phase 1 |
| Application shell / sidebar | Dashboard Shell (isaiahbjork), Sidebar (wensity), Sidebar with Search (uiable), Dashboard Sidebar | Structure only (grouped nav, workspace switcher, collapsed state). All ship generic SaaS styling and fabricated KPI content — **do not import**; build on Radix primitives |
| System status / health | System Status Block (HextaUI), Status (diceui), Status Bar (openstatus), Health Checks (astralyx), Model Status | **Uptime-history bars rejected** — the backend keeps no history, so they would display invented data. **Health Checks row pattern adopted** (name · source · state), without its latency sparkline for the same reason |
| AI video product heroes (Sites) | HeyGen, Descript, VEED, Synthesia, Arcade, Screen Studio | All avatar-led, bright and consumer. Useful as the **anti-reference**: NovaFlow's audience is reviewers and brand teams, so the hero shows evidence (a frame, a box, a timestamp), not a face |

Licences of individual 21st.dev components vary by author and must be read
per component before any code is used.

## 5. What was actually used in the built frontend (upgrade Phase 1)

**No third-party component code was copied** from React Bits, 21st.dev or
MotionSites. Every component in `frontend/components/` was written for
NovaFlow on Radix UI primitives (MIT). What the references contributed are
patterns, now expressed in `DESIGN.md`:

| Pattern | Source | Where it lives |
| :-- | :-- | :-- |
| Serif authority + mono data, one accent with meaning | DESIGN.md library (Harvey, incident.io, Linear) | DESIGN.md §2–§3 |
| Numbered editorial sections (`§ 01`) | MotionSites gallery | `components/marketing/section.tsx` |
| One protagonist object in the hero — here, an evidence frame | MotionSites gallery | `viewer-illustration.tsx` |
| Health-check rows (name · source · state), no invented history | 21st.dev "Health Checks" (pattern only) | `features/system-status/status-panel.tsx` |
| Evidence-first hero as the anti-thesis of avatar-led AI-video heroes | 21st.dev Sites (HeyGen, Descript, …) | `components/marketing/hero.tsx` |

Because nothing was copied, no component-level attribution is owed. The
DESIGN.md library (CC BY 4.0) is credited in DESIGN.md §11 although no file
from it is reproduced. React Bits candidates (Count Up, Stepper, Animated
List) remain deferred to the phases that need them, subject to their
MIT + Commons Clause terms and a reduced-motion check in source.

## 6. How the references shape an original NovaFlow identity

Three directions were prototyped (see the Phase 1 Checkpoint A report):
**A — Screening Room** (dark, cinematic, evidence-on-a-monitor), **B — Redline**
(light editorial, contact sheet + annotations), **C — Control Plane** (dark
diagrammatic, state machine as hero). None reuses a measured brand's palette or
type pairing; fonts are open-licence (SIL OFL: Geist, Geist Mono, Instrument
Serif, Newsreader, IBM Plex Sans/Mono, Hanken Grotesk, JetBrains Mono).

The constant across all three, drawn from the research: **evidence is the
hero** — a frame, a region, a timestamp, a state — because that is what the
product genuinely produces, and every illustrative element is labelled.
