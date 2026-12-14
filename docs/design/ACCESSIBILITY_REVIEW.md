# Accessibility review — upgrade Phase 1

Reviewed 2026-12-14 against the production build, target WCAG 2.2 AA
(DESIGN.md §8). **This is not a claim of WCAG conformance.** Automated tools
and accessibility-tree inspection catch a subset of problems; a real
screen-reader pass by a person is still outstanding (§4).

## 1. How it was checked

| Method | What it covers | Result |
| :-- | :-- | :-- |
| axe-core via Playwright, tags wcag2a/aa, 21a/aa, 22aa | `/` and `/status`, desktop 1440×900 and mobile 390×844, in every CI run | 0 violations |
| Lighthouse 12.8.2 accessibility category | `/` and `/status` | 100 / 100 |
| Accessibility-tree and keyboard walkthrough (Playwright + Chrome) | headings, landmarks, tab order, focus visibility, dialogs, live regions, reduced motion | findings below |
| Token contrast calculation | every text/surface pair in DESIGN.md §2.3 | all text ≥ 4.5:1, control borders ≥ 3:1 |
| Zoom / reflow review (Playwright, DPR 2) | 200% and 400% zoom equivalents, 1024 and 1440 at 100% | 1 defect, fixed (§2) |
| **Real screen reader** | speech output | **Not performed** — see §4 |

## 2. Findings

| Area | Observed | Status |
| :-- | :-- | :-- |
| Skip link | First Tab stop on every page; visible when focused; Enter moves focus to `main` | Pass |
| Heading hierarchy — landing | One `h1` (accessible name "Mark it up. Don't guess. Prove it." — the struck word is visual only), then `h2` sections with `h3` items; no skipped levels | Pass |
| Heading hierarchy — status | **Defect found and fixed:** the sidebar's group labels ("Workspace", "System") were `h2` elements placed before the page `h1` in document order, so heading navigation met sidebar labels first. They are now labelled lists (`<ul aria-labelledby>`); a unit test asserts the sidebar contains no headings | Fixed |
| Landmarks | Landing: `header`, `nav "Primary"`, `main`, named sections, `footer`, `nav "Footer"`. Status: `header`, `aside`, `nav "Application"`, `main`, `nav "Breadcrumb"`, `section "Backend health"` | Pass |
| Current location | `aria-current="page"` on the active sidebar item and on the last breadcrumb | Pass |
| Tab order | Follows the visual order; every stop shows a 2px outline | Pass |
| Mobile menu / drawer | Opens as a dialog named "Menu" / "Navigation"; focus moves inside and is trapped (Tab cycles); Esc closes; focus returns to the trigger. Radix hides outside content from assistive technology instead of setting `aria-modal` | Pass |
| Status announcements | **Defect found and fixed:** the result used to appear inside a *newly inserted* live region, which several screen readers ignore. Now one persistent polite live region exists from the first render and changes text: "Checking the backend…" → result → "Checking again…" → result. Unit + e2e tests assert a single persistent region | Fixed |
| Loading state | Skeleton container is `aria-busy`; the live region says "Checking the backend…" | Pass |
| Error announcement | An unreachable backend is announced through the same live region ("Backend unreachable. …"). It is announced politely, not as an alert, because it is the requested status result rather than a failure of the user's action | Pass (by design) |
| Status by colour | Every state has a word next to its colour square | Pass |
| Reduced motion | With `prefers-reduced-motion: reduce`, transitions and the skeleton pulse are removed (computed duration 1e-05 s, animation `none`) | Pass |
| External links | Screen-reader text "(opens … in a new tab)" | Pass |
| Touch targets | Primary controls 40–48px; navigation rows 40px | Pass |
| Zoom 200% and reflow (1.4.4, 1.4.10) | 1280×800 and 1440×900 windows at 200% (640 / 720 CSS px), 1280×800 at 400% (320 CSS px), plus 1024 and 1440 at 100%, on `/` and `/status`: no horizontal scrolling, no text below 12px, every Tab stop visible in the viewport with its outline, both navigation dialogs reachable and scrollable with the focused item in view. **Defect found and fixed:** the "Jobs by state" labels (`extracting`, `analyzing`, `completed`, `uploaded`) overflowed their cells at 320px and touched the cell edge at 640px, because the grid forced 3 and then 6 columns regardless of width. It now uses 2 / 3 / 6 columns (base / `sm` / `xl`), always filling whole rows. An e2e test at 320, 640 and 1024px asserts no label overflows; its 320px case failed on the previous build (4 labels) | Fixed (2026-12-14) |

## 3. Known limitations

- No real screen reader was run (§4).
- Contrast was computed from tokens and checked by axe on rendered pages;
  forced-colours / Windows High Contrast mode was not tested.
- Zoom was emulated as the equivalent CSS viewport at device pixel ratio 2
  (how browser zoom lays out), not by pressing Ctrl + in a desktop browser.
  Text-only zoom and text-spacing overrides (1.4.12) were not tested.

## 4. Owner test script (Windows Narrator, built in)

Start Narrator with **Ctrl + Win + Enter** (same keys to stop). Use Chrome or
Edge on the production build (`npm run build && npm run start`) with the
backend running.

1. **Landing (`/`)** — press **Tab** once: Narrator should say "Skip to
   content, link". Press **Enter**, turn on scan mode (**Caps Lock + Space**)
   and read on with the **Down arrow**: the heading should be read as "Mark it
   up. Don't guess. Prove it."
2. In scan mode press **H** repeatedly to move by heading: one
   level-1 heading, then "Five stages…", "A finding is a record…",
   "Built to be inspected.", "Follow the build in the open." as level 2.
3. Tab to **Source**: it should announce that it opens GitHub in a new tab.
4. Narrow the window below 768px; Tab to **Menu** and press **Enter**:
   "Menu, dialog". Tab cycles inside; **Esc** closes and returns to "Menu".
5. **Status (`/status`)** — on load you should hear "Checking the backend…"
   then "All reported checks pass. The API, its configuration and MongoDB
   respond…". Press **H**: the first heading is "System status, heading
   level 1" (not "Workspace").
6. Tab to **Check again** and press **Enter**: "Checking again…", then the
   result.
7. Stop the backend and press **Check again**: "Backend unreachable. The
   NovaFlow API did not respond…".
8. Windows Settings → Accessibility → Visual effects → turn **Animation
   effects** off, reload: nothing should animate.

NVDA (free, <https://www.nvaccess.org>) gives a second opinion; the same
steps apply, with **Insert** in place of **Caps Lock**.
