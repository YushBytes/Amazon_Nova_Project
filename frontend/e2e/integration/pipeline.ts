import { execFileSync, spawn, type ChildProcess } from "node:child_process";
import { mkdirSync, mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import type { Page } from "@playwright/test";

// REAL pipeline helpers for the upgrade Phase 3 journeys. Workers are real
// `python backend/worker.py` processes started and killed here, so the
// interruption journey controls exactly which worker holds a job. Media is
// generated with the real FFmpeg; nothing is committed.
//
// Inference is the labelled fixture adapter (ANALYSIS_PROVIDER=fixture,
// scenario `by_filename`) - NOT Amazon Nova. Storage is Moto - NOT AWS S3.
// The environment (MongoDB, Moto endpoint, bucket) is inherited from the
// shell that runs Playwright, which is the same one that started the API.

const HERE = path.dirname(fileURLToPath(import.meta.url));
const BACKEND = path.resolve(HERE, "../../../backend");
const PYTHON =
  process.env.E2E_PYTHON ??
  (process.platform === "win32" ? path.resolve(BACKEND, "../.venv/Scripts/python.exe") : "python");

export function startWorker({
  delayMs = 300,
  env = {},
}: { delayMs?: number; env?: Record<string, string> } = {}): ChildProcess {
  const child = spawn(
    PYTHON,
    [path.join(BACKEND, "worker.py"), "--poll-seconds", "1", "--recovery-seconds", "2"],
    {
      cwd: BACKEND,
      env: {
        ...process.env,
        ANALYSIS_PROVIDER: "fixture",
        ANALYSIS_FIXTURE_SCENARIO: "by_filename",
        ANALYSIS_FIXTURE_DELAY_MS: String(delayMs),
        JOB_EXECUTION_MODE: "worker",
        JOB_LEASE_SECONDS: "30",
        PYTHONUNBUFFERED: "1",
        ...env,
      },
      stdio: ["ignore", "pipe", "pipe"],
    },
  );
  child.stdout?.on("data", () => undefined);
  child.stderr?.on("data", () => undefined);
  return child;
}

/** SIGKILL on Linux, TerminateProcess on Windows: no shutdown handler runs. */
export async function killWorker(child: ChildProcess | null) {
  if (!child || child.exitCode !== null) return;
  const exited = new Promise((resolve) => child.once("exit", resolve));
  child.kill("SIGKILL");
  await exited;
}

const FFMPEG = process.env.E2E_FFMPEG ?? "ffmpeg";

/** A synthetic clip with the fixture's evidence box painted red at
 * [ymin, xmin, ymax, xmax] = [120, 560, 420, 900] (analysis_provider.FIXTURE_BOX). */
export function makeClip(name: string, seconds = 4): string {
  const dir = mkdtempSync(path.join(tmpdir(), "novaflow-e2e-"));
  const file = path.join(dir, name);
  const [w, h] = [640, 360];
  const box = `drawbox=x=${Math.round(0.56 * w)}:y=${Math.round(0.12 * h)}:w=${Math.round(0.34 * w)}:h=${Math.round(0.3 * h)}:color=red@1:t=fill`;
  execFileSync(
    FFMPEG,
    [
      "-v",
      "error",
      "-y",
      "-f",
      "lavfi",
      "-i",
      `testsrc=size=${w}x${h}:rate=25:duration=${seconds}`,
      "-vf",
      box,
      "-c:v",
      "libx264",
      "-pix_fmt",
      "yuv420p",
      file,
    ],
    { timeout: 120_000 },
  );
  return file;
}

/** A file with a video extension whose bytes are not a video. */
export function makeFakeVideo(name: string): string {
  const dir = mkdtempSync(path.join(tmpdir(), "novaflow-e2e-"));
  const file = path.join(dir, name);
  writeFileSync(file, "this is plain text, not a video ".repeat(64));
  return file;
}

export function makeFile(name: string, content: string): string {
  const dir = mkdtempSync(path.join(tmpdir(), "novaflow-e2e-"));
  const file = path.join(dir, name);
  writeFileSync(file, content);
  return file;
}

/** Optional real screenshots for the Checkpoint B review (outside the repo). */
export async function snap(page: Page, name: string) {
  const dir = process.env.E2E_SCREENSHOT_DIR;
  if (!dir) return;
  mkdirSync(dir, { recursive: true });
  await page.screenshot({ path: path.join(dir, `${name}.png`), fullPage: true });
}

/** Upgrade Phase 7 ground truth: grey video with ONE red event at 1.3-1.7 s
 * (missed by a 1 fps grid) and a tone for the first 2 s only. */
export function makeFlashClip(name: string): string {
  const dir = mkdtempSync(path.join(tmpdir(), "novaflow-e2e-"));
  const file = path.join(dir, name);
  execFileSync(FFMPEG, [
    "-v",
    "error",
    "-y",
    "-f",
    "lavfi",
    "-i",
    "color=c=gray:size=640x360:rate=25:duration=4",
    "-f",
    "lavfi",
    "-i",
    "aevalsrc='if(lt(t,2),0.5*sin(440*2*PI*t),0)':d=4",
    "-vf",
    "drawbox=x=0:y=0:w=iw:h=ih:color=red@1:t=fill:enable='between(t,1.3,1.7)'",
    "-c:v",
    "libx264",
    "-pix_fmt",
    "yuv420p",
    "-c:a",
    "aac",
    "-shortest",
    file,
  ]);
  return file;
}

/** Runs the evaluation CLI (test provider; never billed) against the real store. */
export function runEvaluation(split: "dev" | "test"): string {
  return execFileSync(PYTHON, [path.join(BACKEND, "evaluation.py"), "--split", split], {
    cwd: BACKEND,
    env: { ...process.env, ANALYSIS_PROVIDER: "fixture", PYTHONUNBUFFERED: "1" },
    encoding: "utf-8",
    timeout: 120_000,
  });
}
