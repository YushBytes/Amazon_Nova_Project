# The two-minute demonstration

The recording is `site/media/walkthrough.mp4`, with captions in
`walkthrough.vtt` and a poster image beside it. It is one continuous session of
the real application on the isolated demo stack, recorded by a script that
clicks what a person would click. Nothing is mocked. The advert is synthetic
and its brands are invented. There is no sound. Waiting is cut, and a "Time
cut" card states how long each wait really took.

## Script

| Part | On screen | What it says |
| :-- | :-- | :-- |
| Title | Card | What the product does, and that waiting is cut |
| Rules | The brand policy | No rival branding, no clinical claims, a notice that must appear |
| Upload | A 12-second advert | It is synthetic |
| Assisted review | A plan and an approval | Nothing that spends time or creates something runs unapproved |
| *Time cut* | Card | The real duration of the analysis |
| Results | Issues, the marked region, the timeline | Time range, rule, certainty and evidence for each |
| Correction | Method, preview, approval | A person approves that exact version |
| *Time cut* | Card | The real duration of rendering and the second analysis |
| Check | The verdict and the new video | The actual result, whatever it was |
| Report | Summary and open issues | It assists a reviewer; it does not certify |

## Record it again

```powershell
python scripts/demo_session.py local
python scripts/demo_advert.py demo.json
cd frontend; node scripts/record-walkthrough.mjs ../demo.json ../recording
```

It takes about ten minutes, most of it the model. Delete `demo.json`
afterwards; it holds the throwaway account.

## Showing it live

Say these plainly: the accuracy figures come from small sets; it is slow on a
laptop; corrections conceal rather than repaint; and Amazon Nova has never
been run live. For questions, see [PORTFOLIO_NOTES.md](PORTFOLIO_NOTES.md).
