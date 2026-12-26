# Talking about this project

For a résumé, an application or an interview. Every number links to a recorded
run. **Use a sentence only if you could explain it at a whiteboard.** Much of
the code was written with an AI coding assistant; if asked, say so, and
describe the parts you decided, reviewed, ran or changed yourself.

## Project description

> **NovaFlow** checks video adverts against a brand's own rules using AI models
> that run locally. It finds rival branding, prohibited wording and missing
> notices, shows the time and place of each, applies a correction that a person
> approved, and analyses the new video again to see whether the issue is gone.
> FastAPI, Next.js, MongoDB, FFmpeg, Ollama, Docker.

## Bullet points

Pick three to five. Replace "Built" with what you actually did ("Designed",
"Directed", "Tested") where that is more accurate.

- Built a video-review pipeline (FastAPI, MongoDB, FFmpeg) that runs a 4B
  vision model, text recognition and speech transcription on one laptop, with
  no per-video cost.
- Combined model findings with exact text matching and scene detection. On 10
  synthetic adverts with 12 violations it finds all 12 with no false alarms,
  after fixing the one earlier miss ([results](quality/PRODUCT_QUALITY_REPORT.md)).
- Built a correction workflow in which nothing changes without approval of that
  exact version, the original is never modified, and only a second analysis of
  the new video can report an issue as gone.
- Designed a job queue on MongoDB with leases and fencing tokens: a worker
  killed mid-analysis is replaced and the job finishes.
- Covered it with 2,323 automated tests, including real MongoDB, FFmpeg and
  browser journeys, in nine CI jobs.

## In one minute

"Brands publish more video than people can check. NovaFlow samples a video,
reads the text on screen, and asks a small vision model about each frame, using
rules the brand wrote. The model is good at noticing things and bad at being
certain, so I treat its answer as a claim: exact wording has to be confirmed by
text recognition, an allowed brand name sets a finding aside for a person, and
anything the system could not check is never shown as passed. If a reviewer
approves a correction, it renders a new video and analyses that one again.
It runs on a laptop, so it is slow, and I measured how slow."

## Questions you should expect

**Why a separate worker?** An analysis takes minutes, and an API request should
not. The API writes the job to MongoDB and answers. A worker claims it with a
conditional update, holds a lease it keeps renewing, and carries a token with
every write. If it dies, the lease runs out and another worker takes over; the
old one's token no longer matches, so it cannot overwrite anything. The cost:
an interrupted job starts again, and delivery is polled rather than pushed.

**How do policies work?** A policy is a list of typed rules: must not appear,
must appear, file property, spoken phrase. Publishing makes an unchangeable
version. A job copies the version it started with, so a later edit cannot
change what a result meant. Each rule reports its own outcome, and "not
checked" is one of them.

**Why text recognition next to a vision model?** The model described an
advertiser's own logo as a rival's, and once "saw" a notice that was not there.
Text recognition gives evidence that can be checked: the words, where, and
when. Partial readings never count as an allowed name. It also covers the gap
between samples: listed wording is looked for four times a second.

**What does the correction do?** FFmpeg blurs, masks or covers a region between
two times, fixed or following the object. It conceals; it does not repaint.
Tracking stops when it loses the object instead of guessing. The verdict comes
only from analysing the new file under the same policy version, and "could not
tell" is a possible answer.

**How is it secured?** Server-side sessions in HttpOnly cookies, so logging out
really ends them. CSRF tokens and an origin check. Ownership is part of the
database query, and somebody else's id answers 404. Uploads are signed for one
key and size. Invitations and recovery links are single-use and stored only as
digests. Text from documents or video is data and never chooses a tool.

**What is weak?** Small evaluation sets. One frame per second for anything that
is not text. A 4B model that confuses look-alike cans. One laptop, one job at a
time. The Amazon Nova path is written and contract-tested but has never been
run against the real service, so say exactly that.

## Do not claim

Production users, a public deployment of the application (only the project page
is public), certified compliance, detection of every
violation, real-time analysis, live Amazon Nova or AWS experience from this
project, or accuracy beyond the sets above.
