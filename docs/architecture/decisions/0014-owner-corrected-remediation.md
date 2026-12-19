# ADR 0014 — Owner-corrected remediation: edits, blur/mask, preview, revision-bound approval

- Status: **Accepted** (agent, under the owner's delegated authority of
  2026-12-19), upgrade Phase 8. Builds on the original-roadmap Phase 8/9
  remediation backend (proposal, approval, asset, overlay reconstruction,
  verification); nothing there was replaced.

## Decision

1. **Edits before approval.** `PATCH /remediations/{id}/edit` sets the
   method (`overlay` | `blur` | `mask`), region ([ymin,xmin,ymax,xmax] 0-1000,
   validated; at least 10 units per side) and time window (end > start,
   at most 30 s, within the video). Only while `proposed`, and only from the
   revision the owner loaded; each edit increments `edit_revision`.
2. **Approval binds to the exact revision.** `approve` must name the
   `edit_revision` it approves; anything else is 409. A decided proposal
   cannot be edited.
3. **Blur and mask need no image.** `reconstruction.apply_region` builds one
   filter graph per method (scaled overlay, box blur, solid black mask),
   shared by the video pass and the preview. The state machine gains
   APPROVED -> RECONSTRUCTING, refused by `claim_for_execution` for an
   overlay (which still needs an uploaded image). The audit record names the
   real method: `scaled_overlay`, `box_blur` or `solid_mask`.
4. **Preview.** `POST /remediations/{id}/preview` applies the same graph to
   the analysed frame and returns an inline JPEG; it writes nothing.
5. **Unchanged guarantees.** A new output video with its own id; the source
   object is never written (tested byte-for-byte); fenced, leased execution;
   verification only from the output's own persisted analysis.
6. **UI.** In the finding detail: propose, method choice, drag-to-draw region
   editor with numeric fields for keyboard use, window, before/after preview,
   save, approve this version, image upload (overlay only), build, live
   status, output playback, and the verdict in words.

## Defects found by the real-browser journey (fixed, with tests)

- The worker's build-queue query merged two `$or` clauses into one dict; the
  second overwrote the first and the state filter disappeared.
- The UI never refreshed after "Build" (polling only started once building),
  and a stale cached status could override a newer state.
- `proposal.limitations` was typed as a list in the client but is a string;
  its text also still said "no configured brand-rule system" (stale since
  Phase 4) - corrected.

## Limits (stated in the product)

Corrections are static regions with hard edges for a chosen window. No
motion tracking, no inpainting, no grain matching, no generated images
(Nova Canvas stays unimplemented: schema unverified, paid). The remediation
routes still return untyped dicts; the client validates the fields it uses
at runtime (no generated-type equality check yet).
