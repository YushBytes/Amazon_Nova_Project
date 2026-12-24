# Capacity: what one laptop can serve (2026-12-24)

Measured on the owner's laptop: Ryzen 5 5600H (6 cores, 12 threads), 15.3 GB
RAM, integrated Radeon GPU, Windows 11 with Docker Desktop, `qwen3.5:4b`
through Ollama. These figures describe this machine and must not be scaled to
another one.

## In short

| Question | Answer |
| :-- | :-- |
| Videos analysed at once | **One.** Further ones wait in a queue that survives a restart |
| A sensible live demo | 2-3 invited people, clips under 20 seconds, 30-60 minutes |
| People browsing results at once | 20 tested without an error |
| What limits speed | The vision model: 8-45 s for each picture that differs |
| What limits everything else | Memory. Close other heavy programs first |

## How long things take

| Operation | Laptop otherwise quiet | Laptop also training another model |
| :-- | --: | --: |
| 6 s advert, model not loaded / loaded | 97 s / 71 s | 73-257 s |
| 18 s advert | 265-319 s | 643 s |
| Correct, render and analyse again, 6 s | 61-97 s | 98-173 s |
| Correct, render and analyse again, 18 s | 231-292 s | 366-466 s |
| One photograph, mean / 95th percentile | - | 42 s / 71 s |
| One picture, integrated GPU helping / processor only | about 24 s / 32 s | - |

The right-hand column is from this phase: an unrelated training job kept most
of the processor and memory for hours. Nothing failed; everything took up to
two and a half times as long.

Time grows with the number of *different* pictures, not with length alone:
unchanged pictures are analysed once. The look for brief text costs about
0.7 s for each picture that changed, at most 120 per video.

## API

| Clients at once | Through Windows, quiet laptop: typical / 95th percentile | Through Windows, busy laptop | Inside the container, busy laptop |
| --: | --: | --: | --: |
| 1 | 8-12 / 10-15 ms | 17-31 / 23-46 ms | - |
| 5 | - | 68-75 / 156-248 ms | - |
| 20 | 180-212 / 594-671 ms | 333-378 / 1,094-1,302 ms | **15-63 / 21-98 ms** |
| 50 | - | 838-1,021 / 3,011-3,791 ms | - |

No request failed at any level.

**Why 20 clients looked slow.** An earlier run was about twice as fast, and the
difference had not been explained. Three measurements point outside the app:
an address that touches no database is as slow as the others; the same server,
asked from inside its container, answers 300-1,075 requests a second; and a
second server process does not make it faster. What is left is the test client
(one Python process), Docker's path through Windows, and whatever else is using
the processor. No code was changed. If the API ever is the limit, start it with
more processes.

## Memory, processor and disk

| Part | Idle | Peak seen | Limit set in Compose |
| :-- | --: | --: | --: |
| Worker | 71 MiB | 446 MiB | 2 GiB |
| Database | 189 MiB | 318 MiB | 1 GiB |
| Object storage | 129 MiB | 223 MiB | 1 GiB |
| API | 65 MiB | 93 MiB | 6 GiB, needed only for optional image generation |
| Frontend | 102 MiB | 119 MiB | 512 MiB |
| Vision model, outside Docker | 0 when unloaded | 3.2 GB, 38% processor / 62% GPU | context window adapts to free memory |

- Images: 2.3 GB (API and worker share one) and 1.0 GB. The model is 3.4 GB.
- Media: each upload keeps its original, a playback copy where the format needs
  one, one JPEG per analysed frame, and a new file per correction. Allow three
  times the upload size.
- **Minimum to run it:** 16 GB RAM with about 6 GB free, 4 modern cores,
  20 GB of free disk.

## When it is full

Tested on the production-mode stack, whose queue limit is 3 (500 by default):

- With the queue full, four more accounts asked for an analysis. Each got
  `503 queue_full`, "NovaFlow is busy", and `Retry-After: 60`.
- Their uploads were kept, so nobody has to upload again.
- The accepted job stayed queued, and the app stayed healthy.
- One account cannot hold more than its own share: 1 at a time in the demo,
  3 by default.

One worker does analyses, corrections and assisted reviews in turn. While it
analyses one person's video, another person's assisted review waits too.

## Recovery

| Event | What happens |
| :-- | :-- |
| Worker killed in the middle of an analysis | Another attempt picks the job up after its lease ends; attempt 2 completed in the test |
| API restarted | Queued jobs are in the database and are not lost |
| Whole stack restarted | Accounts, projects, results and media intact |
| Laptop asleep | Everything stops, and continues on waking. A tunnel would drop |
| Model not running | The job fails with a readable reason and can be retried |

## Not measured

More than one worker, more than 50 clients, a machine with a dedicated GPU, and
any cloud host.
