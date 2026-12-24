// Records the demonstration video and the screenshots from the REAL application.
//   python scripts/demo_advert.py demo.json          (account, project, policy, advert)
//   node scripts/record-walkthrough.mjs demo.json OUT_DIR
// Every click happens in the running app and every result comes from the local
// model. Waiting is cut, and each cut shows how long the wait really was.
import { execFileSync } from "node:child_process";
import { mkdirSync, readFileSync, renameSync, writeFileSync } from "node:fs";
import path from "node:path";
import { chromium } from "playwright";

const demo = JSON.parse(readFileSync(process.argv[2], "utf-8"));
const out = path.resolve(process.argv[3]);
mkdirSync(out, { recursive: true });
const SIZE = { width: 1440, height: 900 };

const browser = await chromium.launch({ channel: process.env.BROWSER_CHANNEL ?? "msedge" });
const context = await browser.newContext({
  viewport: SIZE,
  baseURL: demo.base,
  recordVideo: { dir: out, size: SIZE },
});
const page = await context.newPage();
const t0 = Date.now();
const now = () => (Date.now() - t0) / 1000;
/** Kept pieces of the recording: {from, to, caption}; and cards: {card}. */
const parts = [];
let open = null;
const cut = () => {
  if (open) parts.push({ ...open, to: now() });
  open = null;
};
const say = (caption) => {
  cut();
  open = { from: now(), caption };
};
const pause = (ms) => page.waitForTimeout(ms);
/** Waits off camera for something slow, then says how long it took. */
async function offCamera(what, wait) {
  cut();
  const started = Date.now();
  await wait();
  const s = Math.round((Date.now() - started) / 1000);
  parts.push({
    card: `${what}: ${s >= 60 ? `${Math.floor(s / 60)} min ` : ""}${s % 60} s, cut here`,
  });
  return s;
}
const show = async (locator) => {
  await locator.evaluate((e) => e.scrollIntoView({ block: "center", behavior: "smooth" }));
  await pause(900);
};
const shot = (name, target = page) => target.screenshot({ path: path.join(out, `${name}.png`) });

await page.goto("/sign-in", { waitUntil: "networkidle" });
await page.getByLabel("Email").fill(demo.email);
await page.getByLabel("Password", { exact: true }).fill(demo.password);
await page.keyboard.press("Enter");
await page.waitForURL(/dashboard/, { timeout: 30000 });

// 1. The rules.
await page.goto(`/policies/${demo.policy}`, { waitUntil: "networkidle" });
say("The brand's own rules: no rival branding, no clinical claims, and a notice that must appear.");
await pause(3500);
await page.mouse.move(700, 600);
for (let i = 0; i < 6; i++) {
  await page.mouse.wheel(0, 110);
  await pause(500);
}
await shot("policy-desktop");
await pause(1500);

// 2. The upload.
await page.goto(`/projects/${demo.project}`, { waitUntil: "networkidle" });
say("A 12-second advert is uploaded. It is synthetic, and its brands are invented.");
await pause(1800);
await page.getByRole("button", { name: "Upload video" }).click();
await page.locator('input[type="file"]').setInputFiles(demo.clip);
await pause(2500);
await page.getByRole("button", { name: "Upload only" }).click();
await page.waitForURL(/\/videos\//, { timeout: 60000 });
const videoPath = new URL(page.url()).pathname;
await pause(2500);

// 3. The assisted review, with a person approving.
const panel = page.getByRole("region", { name: "Review workflow" });
await show(panel);
say(
  "The assisted review plans the next step. Anything that runs a model or creates something waits for approval.",
);
await panel.getByRole("button", { name: "Start review" }).click();
const approval = panel.getByRole("group", { name: "Approval needed" });
await pause(4000);
await offCamera("The local planner proposes the next step", () =>
  approval.getByText(/Start one analysis/).waitFor({ timeout: 300000 }),
);
say("It proposes one analysis. A person approves it.");
await show(approval);
await pause(3500);
await approval.getByRole("button", { name: "Approve" }).click();
await pause(2000);
const analysis = await offCamera("The local model analyses the advert", () =>
  approval
    .getByText(/remediation proposal|correction/i)
    .first()
    .waitFor({ timeout: 1500000 }),
);
await show(approval);
say("The analysis is done. The next step, drafting corrections, asks again.");
await pause(3000);
await approval.getByRole("button", { name: "Approve" }).click();
await pause(1200);
await offCamera("Draft corrections are prepared", () =>
  panel.getByText("Completed", { exact: true }).waitFor({ timeout: 600000 }),
);
await pause(1800);

// 4. The findings.
await page.goto(videoPath, { waitUntil: "networkidle" });
say("What was found, each with its time range, rule, certainty and evidence.");
await pause(3500);
const issues = page.getByRole("list", { name: "Issues, most severe first" });
const rival = issues.getByRole("button", { name: /Zestra/i }).first();
await rival.click();
await show(rival);
await pause(4000);
await page.evaluate(() => window.scrollTo({ top: 0, behavior: "smooth" }));
await pause(1200);
await shot("workspace-desktop");
say("The region is marked in the player, and the timeline shows when each issue appears.");
await page
  .locator("video")
  .first()
  .evaluate((v) => v.play().catch(() => {}));
await pause(3500);
await page
  .locator("video")
  .first()
  .evaluate((v) => v.pause());
const firstMark = page.getByText("Evidence timeline").first();
await show(firstMark);
await pause(3000);

// 5. The correction.
const propose = page.getByRole("button", { name: "Propose a correction" });
if (await propose.count()) await propose.first().click();
const correction = page.getByRole("region", { name: "Correction", exact: true });
await correction.waitFor({ timeout: 30000 });
await show(correction);
say(
  "A person chooses the method and approves that exact version. A mask, because a blurred can stays recognisable.",
);
await pause(1500);
await correction.getByLabel(/mask/i).check();
await pause(800);
await correction.getByRole("button", { name: "Preview on this frame" }).click();
const after = correction.getByAltText("After: the correction applied to this frame");
await after.waitFor({ timeout: 60000 });
await show(after);
await shot("correction-desktop");
await pause(3500);
await correction.getByRole("button", { name: /Save correction|Save and track/ }).click();
const approve = correction.getByRole("button", { name: "Approve this version" });
await pause(1500);
await approve.click();
await pause(1500);
await correction.getByRole("button", { name: "Build corrected video" }).click();
await pause(1500);
const verdict = correction.getByRole("region", { name: "Check of the corrected video" });
const check = await offCamera("Rendering a new video and analysing it again", () =>
  verdict
    .getByText(/no longer detected|still visible|Not enough evidence|could not be completed/)
    .first()
    .waitFor({ timeout: 1500000 }),
);

// 6. The result, whatever it is.
await show(verdict);
const result = (await verdict.innerText()).split("\n").filter(Boolean).slice(0, 4).join(" | ");
say(
  "The new video was analysed again. This is the actual result; the original upload is unchanged.",
);
await pause(4500);
await shot("verdict-desktop");
const output = correction.getByLabel(/Corrected video/).first();
await show(output);
await output.evaluate((v) => {
  v.currentTime = 5;
  return v.play().catch(() => {});
});
await pause(4500);

// 7. The report.
await page.goto(`/projects/${demo.project}/reports`, { waitUntil: "networkidle" });
await page.getByRole("button", { name: "Generate report" }).click();
await page.waitForURL(/\/reports\/rpt_/, { timeout: 60000 });
await page.getByRole("heading", { name: "Summary" }).waitFor();
say(
  "A report keeps the result, including what is still open. It assists a reviewer; it does not certify.",
);
await pause(3500);
await shot("report-desktop");
await page.mouse.move(700, 600);
for (let i = 0; i < 8; i++) {
  await page.mouse.wheel(0, 90);
  await pause(450);
}
await pause(1500);
cut();
const raw = await page.video().path();
const state = await context.storageState();
await context.close();

// Phone screenshots.
const phone = await browser.newContext({
  viewport: { width: 390, height: 844 },
  deviceScaleFactor: 2,
  baseURL: demo.base,
  storageState: state,
});
const m = await phone.newPage();
for (const [name, url] of [["workspace-mobile", videoPath]]) {
  await m.goto(url, { waitUntil: "networkidle" });
  await m.waitForTimeout(1200);
  await shot(name, m);
}

// Cards are pages too, drawn with the product's colours.
const cardPage = await (await browser.newContext({ viewport: SIZE })).newPage();
const card = async (file, title, text) => {
  await cardPage.setContent(
    `<body style="margin:0;height:100vh;display:grid;place-content:center;gap:24px;text-align:center;background:#15140F;color:#FBFAF7;font:28px 'IBM Plex Sans',system-ui"><div style="font:64px Newsreader,Georgia,serif">${title}</div><div style="max-width:1000px;line-height:1.5">${text}</div></body>`,
  );
  await cardPage.screenshot({ path: file });
};

// Assemble: kept pieces and cards, in order, plus captions.
const all = [
  {
    card: "NovaFlow",
    text: "Checks a video advert against a brand's own rules, on this computer, with local AI.<br>One continuous session of the running application. Waiting is cut and labelled.",
    seconds: 5,
  },
  ...parts,
  {
    card: "NovaFlow",
    text: "Local models: Qwen 3.5 4B, RapidOCR, Whisper. No cloud service was used.<br>github.com/YushBytes/Amazon_Nova_Project",
    seconds: 5,
  },
];
const stamp = (s) => new Date(s * 1000).toISOString().slice(11, 23);
const vtt = ["WEBVTT", ""];
const inputs = [];
let at = 0;
for (const [i, part] of all.entries()) {
  const file = path.join(out, `part-${i}.mp4`);
  const scale = "scale=1280:800,fps=25,format=yuv420p";
  let seconds;
  if (part.card) {
    const image = path.join(out, `card-${i}.png`);
    await card(image, part.text ? part.card : "Time cut", part.text ?? part.card);
    seconds = part.seconds ?? 2.5;
    execFileSync("ffmpeg", [
      "-v",
      "error",
      "-y",
      "-loop",
      "1",
      "-t",
      String(seconds),
      "-i",
      image,
      "-vf",
      scale,
      "-c:v",
      "libx264",
      "-crf",
      "23",
      file,
    ]);
    if (!part.text) vtt.push(`${stamp(at)} --> ${stamp(at + seconds)}`, part.card, "");
  } else {
    seconds = part.to - part.from;
    execFileSync("ffmpeg", [
      "-v",
      "error",
      "-y",
      "-ss",
      String(part.from),
      "-t",
      String(seconds),
      "-i",
      raw,
      "-vf",
      scale,
      "-an",
      "-c:v",
      "libx264",
      "-crf",
      "23",
      file,
    ]);
    vtt.push(`${stamp(at)} --> ${stamp(at + seconds)}`, part.caption, "");
  }
  at += seconds;
  inputs.push(`file '${file.replaceAll("\\", "/")}'`);
}
await browser.close();
writeFileSync(path.join(out, "parts.txt"), inputs.join("\n"));
execFileSync("ffmpeg", [
  "-v",
  "error",
  "-y",
  "-f",
  "concat",
  "-safe",
  "0",
  "-i",
  path.join(out, "parts.txt"),
  "-c",
  "copy",
  "-movflags",
  "+faststart",
  path.join(out, "walkthrough.mp4"),
]);
writeFileSync(path.join(out, "walkthrough.vtt"), vtt.join("\n"));
renameSync(raw, path.join(out, "raw.webm"));
process.stdout.write(`${JSON.stringify({ seconds: Math.round(at), analysis, check, result })}\n`);
