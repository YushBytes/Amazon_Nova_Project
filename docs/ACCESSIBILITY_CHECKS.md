# Accessibility checks (2026-12-22)

Checks were run against the production frontend build and the real local
backend, in Microsoft Edge, with a signed-in account holding real analysed
data. Target: WCAG 2.2 AA (CLAUDE.md §11.2).

## Done, with results

| Check | How | Result |
| :-- | :-- | :-- |
| Automated rules | axe-core, WCAG 2.2 A/AA tags, 15 page views (desktop, 200% zoom, phone) | **0 violations** after one fix (2026-12-21: a 3.04:1 note in the dark viewer) |
| Keyboard only | Tab through landing, dashboard, project, video workspace and policies (up to 40 stops each); sign in with Enter | Every stop has a visible indicator. **Fixed:** the video player had none of its own (`a11y-video-focus.png` shows the new 4 px accent ring). First stop is "Skip to content". |
| Windows High Contrast | Playwright `forcedColors: "active"` (an emulation of forced colours) | No horizontal overflow; no hidden text apart from intentional screen-reader-only labels. Screenshots `a11y-forced-colors-*.png` |
| Text spacing (WCAG 1.4.12) | Injected line height 1.5, letter spacing 0.12em, word spacing 0.16em, paragraph spacing 2em | No overflow and no newly clipped text |
| Reflow (WCAG 1.4.10, 400% zoom) | 320 x 256 CSS px viewport | No horizontal scrolling. **Fixed:** truncated video names now carry the full name as a tooltip. |
| Zoom 200% | 720 CSS px viewport | No overflow; 0 axe violations |
| Reduced motion | `prefers-reduced-motion: reduce` | All runs used it; the UI has `motion-reduce` variants (unit tested) |
| Media | Video plays and seeks with the keyboard-accessible native controls | readyState 4; seek to 2.5 s accurate |

Reproduce with `node frontend/scripts/a11y-manual-checks.mjs EMAIL PASSWORD
PROJECT_ID VIDEO_ID OUT_DIR` against a running stack.

## Not done: needs a person or unavailable software

- **Screen reader pass** (NVDA or JAWS on Windows, VoiceOver on macOS). None
  is installed on this host, and judging spoken output needs a human. The
  markup has landmarks, labels and live regions, and axe passes, but that
  is not a screen-reader test.
- **Real Windows High Contrast themes.** The emulation approximates forced
  colours; the OS themes ("Aquatic", "Desert") should be checked by eye.
- **Real browser zoom and OS text scaling** at 200% and 400% on a physical
  display. Viewport emulation is equivalent for layout, but not for every
  font-hinting effect.
- **Speech recognition and switch control**, for example Windows Voice
  Access.

## Owner walkthrough (about 25 minutes)

1. **App, 5 min.** Open <http://localhost:3000>, sign in, open a project and a
   video: summary, one issue, its evidence, the correction, the report.
2. **Page, 5 min.** Open the portfolio page and "Try me", on a phone too.
   Decide whether it may be public under your name.
3. **Recording, 2 min.** Watch it to the end with captions on. Approve it or not.
4. **Screen reader, High Contrast and zoom, 15 min.** The checklist below.

## Owner checklist (15 minutes)

Not done until you do it. Use a project that has an analysed video. Write the
date and result beside each line; an unticked line is not a pass.

**Narrator** (Ctrl+Win+Enter turns it on and off; Caps Lock is its key):

- [ ] Sign-in: each field is announced with its name. A wrong password reads
      out the error without you searching for it.
- [ ] Video page, headings (Caps Lock+F6): summary, issues, timeline and
      coverage are all there, in a sensible order.
- [ ] Issues list: each button says the time, the title and the severity.
      Opening one says "expanded".
- [ ] Timeline: Tab to a mark; it says what it is and when. Enter moves the
      player there.
- [ ] Correction: the method choices are announced as radio buttons with the
      selected one. Approving announces the new state.
- [ ] Start an analysis and wait: progress is announced, but not constantly.
- [ ] A dialog (New project): focus moves in, stays in, and returns to the
      button when it closes.

**High Contrast** (Settings → Accessibility → Contrast themes → "Night sky",
then "Desert"):

- [ ] The focused item is always obvious while tabbing through the video page.
- [ ] Selected and unselected tabs, radio buttons and issues can be told apart.
- [ ] The finding box on the video and the marks on the timeline are visible.
- [ ] Severity and status are readable as words.

**Zoom:** Ctrl+Plus to 200%, then 400%, on the video page: nothing is cut off
and nothing needs sideways scrolling.
