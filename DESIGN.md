# DESIGN.md — NovaFlow

The authoritative visual specification for every NovaFlow interface.
**Direction: Redline, with Screening Room's dark viewer** — approved by the
owner on 2026-12-13 (upgrade Phase 1). Prototypes that led here are kept outside
the repository; the research behind them is `docs/design/REFERENCE_RESEARCH.md`.

Tokens below are implemented once, in `frontend/app/globals.css` (`@theme`).
**A component never uses a raw colour, size or duration — only a token.** If a
token is missing, add it here first, then to `globals.css`.

---

## 1. Identity

**What NovaFlow is.** A video-compliance tool: it examines frames sampled from a video, marks
where and when a problem appears, and lets a person approve the correction,
which is then checked again.

**Metaphor — the redline.** An editor's marked-up draft: paper, ink, and one red
pen. NovaFlow annotates video the way an editor annotates copy. Red is never
decoration; it marks something that needs a decision.

**Personality.** Precise, trustworthy, calm, professional; a creative-tool
sensibility without spectacle.

**Principles**

1. **Evidence first.** The hero of any screen is the evidence — a frame, a
   region, a timestamp, a state — never a gradient or a mascot.
2. **Say what is true.** Unbuilt features are labelled unbuilt; illustrative
   content is labelled illustrative; a missing value says "Not reported".
3. **Typography carries hierarchy.** Size, weight and family do the work that
   colour and shadow do elsewhere.
4. **One red pen.** A single accent, used sparingly and always meaningfully.
5. **Paper for reading, a dark room for watching.** Interfaces are light;
   video is shown on a dark viewer surface so frames are judged accurately.

**Wordmark.** "NovaFlow" set in the display serif (500), preceded by a solid
square in `--color-accent` sized to the cap height. No other logo exists; do not
invent one. Minimum size 16px; clear space equal to the square on every side.

---

## 2. Colour

### 2.1 Paper (default interface)

| Token | Value | Use |
| :-- | :-- | :-- |
| `--color-canvas` | `#F5F3EE` | Page background |
| `--color-sunken` | `#ECE9E1` | Wells, table headers, hovered rows, code |
| `--color-raised` | `#FBFAF7` | Cards, panels, inputs, dialogs |
| `--color-ink` | `#15140F` | Primary text, primary buttons, strong rules |
| `--color-ink-2` | `#3A3830` | Secondary text, body copy in long-form |
| `--color-muted` | `#625E54` | Captions, metadata, placeholders |
| `--color-rule` | `#D8D3C7` | Decorative dividers only (not control borders) |
| `--color-control` | `#807A6E` | Borders of inputs, selects, secondary buttons (≥3:1) |
| `--color-accent` | `#B82D1B` | The redline: brand square, findings, destructive actions |
| `--color-accent-soft` | `rgb(184 45 27 / 0.09)` | Finding region fill, accent tint backgrounds |
| `--color-success` | `#1B6E45` | Verified, healthy, completed |
| `--color-warning` | `#935700` | Degraded, needs attention, pending risk |
| `--color-danger` | `#B82D1B` | Errors (same hue as accent — red always means "act on this") |
| `--color-info` | `#2949A8` | Links, informational states |
| `--color-focus` | `#15140F` | Focus ring on paper |

### 2.2 Viewer (dark surface for video only)

Used **only** around video frames, the timeline and frame-level evidence. Never
for page chrome, navigation or marketing sections.

| Token | Value | Use |
| :-- | :-- | :-- |
| `--color-viewer` | `#0A0B0D` | Viewer background |
| `--color-viewer-raised` | `#15181D` | Viewer toolbars, timeline track |
| `--color-viewer-text` | `#ECEDEE` | Text on the viewer |
| `--color-viewer-muted` | `#9BA1AA` | Timecodes, secondary labels |
| `--color-viewer-dim` | `#80868F` | Tertiary labels |
| `--color-viewer-rule` | `#646A74` | Viewer borders and controls (≥3:1) |
| `--color-viewer-finding` | `#FF5A36` | Finding boxes and markers on dark |
| `--color-viewer-focus` | `#F5F3EE` | Focus ring on the viewer |

### 2.3 Measured contrast (WCAG 2.x)

Text tokens on every paper surface (canvas / sunken / raised):
ink 16.6 / 15.2 / 17.7 · ink-2 10.6 / 9.7 / 11.3 · muted 5.8 / 5.3 / 6.2 ·
accent 5.5 / 5.1 / 5.9 · success 5.6 / 5.2 / 6.0 · warning 5.3 / 4.8 / 5.6 ·
info 7.3 / 6.6 / 7.7. Raised paper on accent (button text) 5.9; on ink 17.7.
Control border 3.8 / 3.5 / 4.1. Viewer: text 16.8 / 15.2 · muted 7.6 / 6.8 ·
dim 5.4 / 4.9 · finding 6.4 / 5.7 · rule 3.6 / 3.3.
**Every text pair meets 4.5:1; every control boundary meets 3:1.**

### 2.4 Rules

- Status is never colour alone: every status has a word, and where space
  allows, an icon.
- No gradients on interface surfaces. The only gradient permitted is the
  illustrative scene inside a viewer frame.
- No other hues. A new semantic colour requires a DESIGN.md change.
- **One bounded exception:** the *illustrative scene art* inside a viewer frame
  (`components/marketing/viewer-illustration.tsx`) may use literal dark greys
  to paint the pretend footage. It is decoration inside the frame, never
  interface, and it never introduces a hue.

---

## 3. Typography

All three families are **SIL Open Font License 1.1**, bundled in
`frontend/app/fonts/` and served by the app — no request to Google, at build
time or at runtime.

| Role | Family | Notes |
| :-- | :-- | :-- |
| Display & headings | **Newsreader** (variable, optical size) | Weight 400–500. Never bold. |
| Interface & body | **IBM Plex Sans** | 400 / 500 / 600 |
| Data & technical | **IBM Plex Mono** | Timecodes, ids, states, coordinates, captions |

| Token | Size / line-height | Family, weight, tracking |
| :-- | :-- | :-- |
| `display` | `clamp(2.75rem, 6vw + 1rem, 5.5rem)` / 0.98 | serif 400, −0.025em |
| `h1` | `clamp(2.25rem, 3vw + 1rem, 3.5rem)` / 1.05 | serif 400, −0.02em |
| `h2` | `clamp(1.75rem, 2vw + 1rem, 2.75rem)` / 1.1 | serif 400, −0.015em |
| `h3` | 1.375rem / 1.25 | serif 500 |
| `h4` | 1.0625rem / 1.35 | sans 600 |
| `lede` | 1.25rem / 1.5 | serif 400 (marketing intros) |
| `body` | 1rem / 1.6 | sans 400 |
| `small` | 0.875rem / 1.5 | sans 400 |
| `label` | 0.875rem / 1.25 | sans 500 |
| `caption` | 0.75rem / 1.3 | mono 500, uppercase, +0.08em |
| `data` | 0.8125rem / 1.4 | mono 400, tabular figures |

Long-form text is capped at **68ch**. Body copy never goes below 16px; captions
(12px) are uppercase mono labels only, never sentences.

---

## 4. Layout

- **Spacing scale (4px base):** `1`=4 · `2`=8 · `3`=12 · `4`=16 · `6`=24 ·
  `8`=32 · `12`=48 · `16`=64 · `24`=96 · `32`=128. Use Tailwind's spacing
  utilities, which map to this scale.
- **Breakpoints:** `sm` 640 · `md` 768 · `lg` 1024 · `xl` 1280.
- **Content width:** marketing `max-w` 1200px; application content 1280px;
  prose 68ch.
- **Page margins:** 40px at `lg`+, 24px at `md`, 20px below.
- **Section rhythm (marketing):** 96px between sections at `lg`+, 64px below;
  each section opens with a mono section number (`§ 01`) and a serif heading.
- **Grid:** 12 columns, 24px gutters. Editorial sections use an asymmetric
  3 / 9 split (label column + content), never a centred hero.
- **Application shell:** top bar 56px; sidebar 240px at `lg`+, an off-canvas
  drawer below `lg`; content padding 32px (`lg`) / 20px.
- **Rules over boxes:** separate content with horizontal ink or `rule` lines
  before reaching for a card.

---

## 5. Shape and depth

- **Radius:** `--radius-none` 0 (panels, cards, buttons, tables, viewer);
  `--radius-sm` 2px (inputs, badges); `--radius-full` only for status dots.
- **Borders:** 1px. Strong separators (top of tables, section tops) use ink.
- **Shadow:** one token, `--shadow-overlay`, for dialogs, dropdowns and toasts
  only — elements that float above the page. Nothing else has a shadow.

---

## 6. Components

Every interactive component has **default, hover, focus-visible, active,
disabled** states, and loading where an action can take time. Primitives come
from **Radix UI** (behaviour and accessibility); styling is ours.

| Component | Specification |
| :-- | :-- |
| **Button** | Height 40px (`md`), 32px (`sm`), 48px (`lg`). Variants: `primary` (ink fill, paper text), `secondary` (transparent, `control` border, ink text), `ghost` (no border), `danger` (accent fill). Hover: primary → `ink-2`; secondary/ghost → `sunken` fill. Active: translateY(1px). Disabled: 45% opacity, `not-allowed`. Loading: spinner replaces the leading icon, label kept, `aria-busy`. Square corners. |
| **IconButton** | 40×40 (`md`), 32×32 (`sm`); always an `aria-label`; tooltip with the same text. |
| **Input / Textarea** | `raised` fill, `control` border, `radius-sm`, height 40px; label above (`label`), help or error below (`small`). Error: `danger` border + message with icon, linked by `aria-describedby`, `aria-invalid`. |
| **Select** | Radix Select; trigger styled as Input with a chevron; listbox uses `--shadow-overlay`. |
| **Badge** | `caption` type, `radius-sm`, 1px border in the tone colour, transparent fill. Tones: neutral, accent, success, warning, info. |
| **StatusIndicator** | 8px square (paper) / dot (viewer) in the tone colour **plus a word**. Never colour alone. |
| **Card** | `raised` fill, 1px `rule` border, no radius, no shadow. Header separated by a rule. Use sparingly — prefer rules. |
| **Dialog** | Radix Dialog; `raised`, `--shadow-overlay`, ink 1px border; title in `h3`; focus trapped and returned; `Esc` closes; overlay `rgb(21 20 15 / 0.45)`. |
| **Tooltip** | Radix Tooltip; ink fill, paper text, `small`; 300ms delay; never the only place information lives. |
| **Dropdown menu** | Radix DropdownMenu; items 36px, keyboard navigable, destructive items in `accent`. |
| **Tabs** | Radix Tabs; text tabs with a 2px ink underline on the active tab; arrow-key navigation. Section link rows (project tabs) use a 16px gap below `sm` and 24px above, and wrap rather than scroll the page. |
| **Separator** | 1px `rule` (decorative, `aria-hidden`) or ink (structural). |
| **Skeleton** | `sunken` blocks matching the final layout; a calm opacity pulse (disabled under reduced motion); the container is `aria-busy` with a visually hidden "Loading…" label. |
| **LoadingIndicator** | Inline spinner for actions; `role="status"` text label. |
| **EmptyState** | Serif one-line heading, one sentence of explanation, at most one action. |
| **ErrorState** | `role="alert"`; what failed in plain words, never raw exception text; a **Retry** action only where retrying is safe. |
| **UnavailableState** | For capabilities that are not built: names the phase that will build them. Distinct from Empty and Error. |
| **Toast** | Radix Toast; bottom-right (bottom on mobile); `raised` with a 3px tone bar on the left; auto-dismiss 5s for success, never for errors. |
| **Table** | Ink top rule, `caption` headers, 1px `rule` between rows, `data` type for ids and numbers; rows 48px. |
| **Viewer frame** | `viewer` surface; the video's own shape, at most 70% of the screen height (16:9 until known), letterboxed on the viewer surface when it is portrait; finding regions as 1.5px `viewer-finding` outlines with `accent-soft` fill and a mono label; timecode HUD in `viewer-muted`. Illustrative content carries a visible "Illustrative" label. |
| **Evidence region** *(Phase 3)* | Placed over the media's `object-fit: contain` content rectangle, never the element, so it stays on the evidence when letterboxed or pillarboxed. Its `caption` label (`viewer` fill, `viewer-finding` text) anchors to whichever side has room and drops below the box at the top edge, so it never leaves the frame. Shown on video only within the sampled frame's interval; never drawn when the model gave no location. |
| **Finding markers** *(Phase 3)* | A `viewer-raised` strip under the viewer: a 1px `viewer-rule` track, 8×24px `viewer-finding` markers (selected: `viewer-text`), each a button named "{category} at {time}". Basic navigation only; the detailed timeline is Phase 7. |
| **Progress bar** *(Phase 3)* | 6px `sunken` track, `ink` fill, square ends; `role="progressbar"` with a value text in words. Only for **measured** progress (bytes sent, frames finished of frames extracted); a stage with no measurable total shows a sentence instead, never an indeterminate animation. |
| **Filter chip** *(Phase 3)* | `small` text, `radius-sm`, min height 32px; off: `control` border; on: `ink` fill with `raised` text and `aria-pressed="true"`. Grouped in a `fieldset` with a `caption` legend. |
| **Dropzone** *(Phase 3)* | Dashed `control` border; `ink` border and `sunken` fill while a file is dragged over it; the file input is a visually hidden `<input type="file">` with a real `<label>`, so keyboard and screen-reader users choose a file the ordinary way. States formats and limits up front. |
| **Rule editor** *(Phase 4)* | Each rule is a `fieldset` between `rule` lines, numbered in `data` type, with a Badge naming **who decides it** ("Model judgment, per sampled frame", "Measured exactly from the file", "Not checked: audio is not analysed yet" in `warning`). Fields follow Input/Select. Validation problems appear under the field they concern. "Unsaved changes" is a `warning` StatusIndicator; publishing always goes through a Dialog stating that a version is permanent. |
| **Size meter** *(Phase 4)* | The Progress bar's geometry with `role="meter"`, for a measured quantity against a hard limit (compiled instruction size); `danger` fill past the limit; always followed by the numbers in words. |
| **Rule outcome list** *(Phase 4)* | Ink top rule; per rule its title (`label`), a StatusIndicator word, the measured detail (`small`, `ink-2`) and who decided it (`small`, `muted`). Words: Findings, None found in samples, Seen, Not seen, Passed, Failed, Not checked - never "compliant". |
| **Citation** *(Phase 5)* | A `figure`: the supporting sentence as a `blockquote` (`small`, `ink-2`, 2px `rule` left border), and a `figcaption` link "{file}, page {n}" into the reader at that page. Never a paraphrase; never shown when nothing cleared the relevance bar - say "no passage is relevant enough to cite" instead. |
| **Document row** *(Phase 5)* | Filename link with a file icon, size, pages (and pages without text), suggestion count; a StatusIndicator for Waiting / Indexing / Indexed / Failed, with the failure message in `danger` below. |
| **Workflow timeline** *(Phase 6)* | Numbered steps (`data`) between `rule` lines: label, a StatusIndicator word, an effect Badge ("Read-only", or "Calls the analysis provider" / "Creates records" in `warning`), "Approved by you" in `info` when approved, and one sentence of what the step actually returned (never a progress guess). Usage against budget in one `small` line. |
| **Approval card** *(Phase 6)* | `raised` panel with a 2px `warning` left border, `role="group"` named "Approval needed": the exact action in plain words, any staleness note, then Approve (primary) and Decline (secondary). Never auto-confirmed. |
| **Evidence timeline** *(Phase 7, replaces Finding markers)* | On `viewer-raised`: analysed-frame ticks above the track (`viewer-dim` 8px for the regular grid, `viewer-text` 12px for scene changes), finding markers as before (`aria-pressed` on the selected one), a 6px sound band below (`viewer-dim`, gaps where silent), and a 1px `viewer-text` playhead. Previous/next buttons and Left/Right arrow keys step between findings. A one-line legend says what the ticks and band mean. Every marker is a 24×24px target; markers that would sit closer than that share one target, named "N findings from A to B", and pressing it again steps through them (WCAG 2.5.8). |
| **Coverage statement** *(Phase 7)* | `caption` heading and a short list in `small`: frames analysed by reason, the longest unsampled stretch, sound vs silence, and what is never analysed (speech, dedicated OCR). Always shown with a result; never omitted when the news is limited. |
| **Correction editor** | Directly under the viewer, for the selected issue. Two columns from `md`: the analysed frame (its own shape, at most 60% of the screen height, region drawn by dragging) beside its controls. It opens with the suggested region and time, which cover the whole appearance. Method and motion are labelled radio chips with one line each; the region's four numeric fields (keyboard path) are in a disclosure; the window is two number fields. "Save correction", then "Approve this version" (disabled until saved). Before/After previews say "this frame only". One sentence always states the limit: hard edges, no repair of the picture underneath. |
| **Verification result** | One heading per outcome (no longer detected; others remain; still visible; visible outside the corrected time; not enough evidence; check not completed), the reason, then "Next:". Recorded evidence sits in a disclosure. A success always says it covers this correction only. |
| **Sample review ("Try me")** | On the home page, open to anyone, without an account. Replays one saved real run in four steps: rules, issues, correction, result. The Viewer frame sits beside the step panel from `lg`, above it below. It says "saved results from a real run" before the first step, and a failed correction is shown as failed. |
| **Metric tile** *(Phase 9)* | Ink top rule; `caption` label, the value in `h2` as a percentage or the word "Undefined", then `n = …` in `data`, the 95% interval in `small muted`, and one sentence of what it means. Never a bare number without its sample size. |
| **Evaluation run row** *(Phase 9)* | Date, dataset version, split, frames, a `warning` "Test provider" badge when applicable, and P/R/F1 in `data`; `aria-pressed` on the selected run. |
| **Bar table** *(Phase 10)* | A real `<table>` with a caption; each row: the label as a row header, an `ink` bar proportional to the largest value (2px minimum for non-zero, none for zero) and the number in `data`. The numbers are always text; the bars are `aria-hidden`. |
| **Report page** *(Phase 10)* | Title "{project}: compliance report", the snapshot time and policy; the limitations paragraph first (2px `warning` rule); totals grid; breakdowns; a videos table that labels test-provider rows; the content hash last. Download CSV and "Print or save as PDF" are hidden when printing. |

**Focus:** every focusable element shows a 2px solid `--color-focus` outline
with a 2px offset (`--color-viewer-focus` on the viewer). Focus is never removed
without an equal replacement.

---

## 7. Motion

Motion explains a change of state; it never decorates.

| Token | Value | Use |
| :-- | :-- | :-- |
| `--duration-micro` | 120ms | Hover, press, toggles |
| `--duration-base` | 200ms | Menus, tooltips, tabs |
| `--duration-enter` | 320ms | Dialogs, drawers, section reveals |
| `--duration-exit` | 160ms | Anything leaving |
| `--ease-out` | `cubic-bezier(0.2, 0.7, 0.1, 1)` | Entering |
| `--ease-in` | `cubic-bezier(0.4, 0, 1, 1)` | Leaving |

- Enter: opacity 0→1 with at most an 8px translate. Exit: opacity only.
- Hover: colour/fill change only — no scaling of text or cards.
- Scroll: no scroll-jacking, no parallax. Content may fade in once as it
  enters the viewport; nothing re-animates on scroll back.
- Loading: skeleton pulse at 1.6s; spinners only on explicit actions.
- **No continuous animation** anywhere except an in-progress indicator.
- **`prefers-reduced-motion: reduce`:** all transforms and loops are removed;
  state changes become instant or a ≤120ms opacity fade. Enforced globally in
  `globals.css` and tested in the browser suite.

---

## 8. Accessibility (target: WCAG 2.2 AA)

- Contrast as measured in §2.3; status never conveyed by colour alone.
- Full keyboard operation in a logical order; a "Skip to content" link on
  every page; visible focus (§6).
- One `h1` per page; headings never skip a level; landmarks (`header`, `nav`,
  `main`, `footer`) on every page.
- Every icon-only control has an accessible name; decorative icons are
  `aria-hidden`.
- Live regions: status changes announced politely (`role="status"`); errors
  assertively (`role="alert"`).
- Touch targets ≥ 24×24px (WCAG 2.5.8) and 40px for primary controls.
- Text resizes to 200% without loss; layouts reflow at 320px width.
- Automated checks (axe) run in the browser suite; they are necessary, not
  sufficient — keyboard and screen-reader behaviour is also tested by hand at
  each checkpoint.

---

## 9. Content and honesty rules (visual)

- Illustrative frames, boxes, timecodes and annotations are labelled
  **"Illustrative"** where they appear, never only in a footnote.
- Only what exists is shown. The product carries no roadmap, phase, "in
  development" or internal wording (endpoints, record ids, worker terms); a
  limit that matters to the person is stated in plain words, and engineering
  detail goes in a disclosure.
- A missing model value renders "Not reported" — never `0%`, never a default.
- A policy result states who decided each rule (model, measurement, or not
  checked). "None found" names the sampled frames; nothing reads as
  "compliant", and an unchecked rule is never shown as passed.
- No invented numbers: no customer logos, testimonials, usage counts,
  accuracy figures, uptime percentages, certifications or partnerships.

---

## 10. Prohibited patterns

- Gradients, glows, blobs or "aurora" backgrounds on interface surfaces.
- Glassmorphism / backdrop blur.
- Animated or WebGL backgrounds; cursor-following effects; particle effects.
- Repeated grids of identical icon-cards as the main way of presenting
  features.
- Centred hero with a gradient headline; emoji as icons; mixed icon sets
  (Lucide only, 1.5px stroke).
- Text below 4.5:1, placeholder text used as a label, muted text for anything
  that must be read.
- Fake charts, fake metrics, fake activity feeds, fake "AI is thinking" states.
- Uptime/history bars for data the backend does not record.
- Rounded "pill" buttons and large radii (they contradict the editorial
  register).
- Dark mode for the interface. (The viewer is dark because video needs it; the
  product chrome is paper.)

---

## 11. Attribution

Fonts: Newsreader (Production Type), IBM Plex Sans and IBM Plex Mono (IBM) —
SIL OFL 1.1. Icons: Lucide — ISC licence. Design research consulted Sitepeel's
DESIGN.md library (CC BY 4.0) as reference only; no file from it is reproduced
here. Third-party component code adapted into the frontend must name its source
and licence in a header comment.
