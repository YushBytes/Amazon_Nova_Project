# Demonstration walkthrough (about 6 minutes)

A script for a recorded demo of the local, zero-cost deployment. Every step
was performed on the development host, and the screenshots in
`docs/screenshots/final-review/` come from it.

**Setup** (once): follow LOCAL_DEPLOYMENT.md §2, then open
<http://localhost:3000>.

1. **Landing (20 s).** The page states what is built and the evidence for
   each part. Mention: local AI by default, Amazon Nova optional, and no
   claim of live AWS verification.
2. **Sign up and create a project (30 s).** Sessions are server-side, with
   CSRF protection and a private workspace.
3. **Brand policy (45 s).** Create "No Northwind Cola" and "No weapons", then
   publish v1 and pin it to the project. Rules are versioned, and results
   record the exact version.
4. **Guidelines (45 s).** Upload a guideline PDF. Search "rival beverage
   brands visible" and show that it ranks the right page with no shared
   words (hybrid retrieval, local embeddings).
5. **Upload and analyse (90 s, cut in the edit).** Upload a short clip. Show
   the named stages and the frame counter.
6. **Video workspace (60 s).**
   - Details: "Analysed by: Local model · qwen3.5:4b@…" and "No per-call
     charge".
   - Findings with whole-object boxes on the frame, each citing a rule and
     the guideline page.
   - OCR lines on the timeline; click one to seek.
   - The playback-copy note for a format browsers cannot play.
7. **Review workflow (45 s).**
   - Start a review. Each step is badged "Chosen by the local model" with
     its reason.
   - Approve "Propose remediations" (the model never approves).
8. **Correction (60 s).**
   - Choose blur and "Follow the object", then save. Tracking shows the span
     it held, and where it would stop at a cut.
   - Approve that exact version, then build.
   - The corrected video is re-analysed. Point out "target resolved" versus
     "other findings", and that verified is not "compliant".
9. **Report and evaluation (30 s).** Show the immutable report snapshot.
   Then show the evaluation page and ADR 0024's numbers, including the
   brand-confusion weakness.

**Say plainly in the demo:**

- Accuracy figures come from small evaluation sets.
- Image generation is not yet verified.
- AWS mode has not been run against live services.
