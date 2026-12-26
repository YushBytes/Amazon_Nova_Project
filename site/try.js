/* "Try me": walks through one saved, real run (media/try/run.json).
   Every finding, time and verdict shown comes from that file. The text marked
   "Answer" is ours: we made the advert, so we know what is really in it. */
"use strict";

const $ = (id) => document.getElementById(id);
const video = $("video");
const DURATION = 12;

const ANSWERS = [
  { real: true, text: "It is a real problem. The red can is a rival's product." },
  { real: true, text: "It is a real problem. The words are on screen from 0:09." },
  { real: true, text: "It is a real problem. The notice never appears. The model thought it saw it; the text check did not find it, so NovaFlow asks a person." },
  { real: false, text: "It is a false alarm. The model's own note says there is no claim. NovaFlow marked it as unconfirmed instead of hiding it." },
];
const CERTAINTY = {
  text_confirmed: "Confirmed by text read on screen",
  text_not_found: "Text not found on screen",
  needs_confirmation: "Needs your confirmation",
};
let run, selected = null, shownBox = null, method = null;
const decisions = {};

/* Text goes in as text nodes, never as HTML. */
function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (key in node && key !== "role") node[key] = value;
    else node.setAttribute(key, value);
  }
  node.append(...children.filter((child) => child !== null));
  return node;
}
const button = (label, onclick, kind = "primary") =>
  el("button", { type: "button", className: `button ${kind}`, onclick }, label);
const took = (seconds) => {
  const minutes = Math.floor(seconds / 60), rest = seconds % 60;
  return minutes ? `${minutes} min ${rest} s` : `${rest} s`;
};

function show(step, title, ...children) {
  const heading = el("h2", { tabIndex: -1 }, title);
  $("panel").replaceChildren(el("p", { className: "caption" }, `Step ${step} of 4`), heading, ...children.filter(Boolean));
  return heading;
}
function go(render) {
  const heading = render();
  heading.focus({ preventScroll: true });
  heading.scrollIntoView({ block: "nearest" });
}

function drawBox() {
  const box = $("box"), t = video.currentTime;
  box.hidden = !shownBox || t < shownBox.start - 0.02 || t >= shownBox.end;
  if (box.hidden) return;
  const [top, left, bottom, right] = shownBox.box;
  Object.assign(box.style, {
    top: `${top / 10}%`, left: `${left / 10}%`,
    height: `${(bottom - top) / 10}%`, width: `${(right - left) / 10}%`,
  });
}
function seek(seconds) {
  const move = () => { video.pause(); video.currentTime = seconds; };
  if (video.readyState >= 1) move();
  else video.addEventListener("loadedmetadata", move, { once: true });
}
function play(name, seconds) {
  video.src = `media/try/${name}.mp4`;
  video.load();
  seek(seconds);
  const corrected = name !== "original";
  for (const b of $("switch").children) b.setAttribute("aria-pressed", String((b.dataset.video === "corrected") === corrected));
  video.setAttribute("aria-label", corrected ? `Corrected advert (${name})` : "Sample advert");
  $("now").textContent = corrected
    ? `Corrected video, ${name} from 0:04 to 0:09. The original is unchanged.`
    : "Original advert. It has no sound.";
}

function intro() {
  return show(1, "Know the rules",
    el("p", {}, "Larkspur gave NovaFlow three rules. Play the advert first if you like, and see what you spot."),
    el("ul", { className: "rules" }, ...run.rules.map((r) => el("li", {},
      el("strong", {}, r.title),
      el("span", {}, `${r.kind === "required_visual" ? "Must show" : "Must not show"}: “${r.phrase}”`)))),
    button("Check this advert", () => go(issues)));
}

function select(index) {
  selected = index;
  const issue = run.issues[index];
  shownBox = issue.box ? issue : null;
  seek(issue.at ?? 0);
  go(issues);
  drawBox();
}
function timeline() {
  $("timeline").hidden = false;
  $("timeline").replaceChildren(...run.issues.flatMap((issue, index) => {
    if (issue.start === null) return [];
    const mark = el("button", {
      type: "button", "aria-pressed": String(selected === index),
      "aria-label": `${issue.title}, ${issue.time_label}`, onclick: () => select(index),
    }, issue.time_label);
    mark.style.left = `${(issue.start / DURATION) * 100}%`;
    mark.style.width = `${((issue.end - issue.start) / DURATION) * 100}%`;
    return [mark];
  }));
}
function decide(index, real) {
  decisions[index] = real;
  issues();
  $("answer").focus();
}
function issues() {
  timeline();
  const count = Object.keys(decisions).length;
  const list = el("ol", { className: "issues" }, ...run.issues.map((issue, index) => {
    const open = selected === index, answer = ANSWERS[index], choice = decisions[index];
    const row = el("button", {
      type: "button", className: "issue", "aria-expanded": String(open), onclick: () => select(index),
    }, el("strong", {}, issue.title),
      el("span", {}, `${issue.time_label} · ${issue.severity} severity${choice === undefined ? "" : " · you decided"}`));
    if (!open) return el("li", {}, row);
    const option = (label, real) => el("button", {
      type: "button", "aria-pressed": String(choice === real), onclick: () => decide(index, real),
    }, label);
    return el("li", {}, row, el("div", { className: "detail" },
      el("dl", {},
        el("dt", {}, "What was observed"), el("dd", {}, issue.observed),
        el("dt", {}, "Your rule"), el("dd", {}, issue.rule_title),
        el("dt", {}, "How certain"), el("dd", {}, `${CERTAINTY[issue.certainty]}. ${issue.certainty_basis}`)),
      el("div", { className: "chips", role: "group", "aria-label": "Your decision" },
        option("Real problem", true), option("False alarm", false)),
      choice === undefined ? null : el("p", { id: "answer", tabIndex: -1, className: "answer" },
        el("strong", {}, choice === answer.real ? "Correct. " : "Not quite. "), answer.text)));
  }));
  return show(2, `${run.issues.length} issues to review`,
    el("p", {}, `NovaFlow looked at ${run.frames} frames. The real analysis took ${took(run.analysis_seconds)} on a laptop; you are seeing its saved result.`),
    list,
    el("p", { className: "small", role: "status" }, count ? `You decided ${count} of ${run.issues.length}.` : "Open an issue to see it in the video, then decide."),
    button("Next: correct the rival can", () => go(correct)));
}

function correct() {
  selected = 0;
  shownBox = run.issues[0];
  if (!video.src.endsWith("original.mp4")) play("original", 6);
  else seek(6);
  timeline();
  $("switch").hidden = true;
  drawBox();
  const card = (name, title, text) => el("label", { className: "choice" },
    el("input", { type: "radio", name: "method", value: name, checked: method === name,
      onchange: () => { method = name; $("approve").disabled = false; } }),
    el("span", {}, el("strong", {}, title), text));
  const approve = button("Approve and see the result", () => go(verdict));
  approve.id = "approve";
  approve.disabled = !method;
  return show(3, "Correct the rival can",
    el("p", {}, "NovaFlow suggests the region and the time, 0:04 to 0:09. You choose how to hide the can. Nothing happens without your approval, and the original video is never changed."),
    el("fieldset", { className: "choices" }, el("legend", { className: "caption" }, "Method"),
      card("blur", "Blur", "Softens the region. The colours stay."),
      card("mask", "Solid mask", "Covers the region completely.")),
    approve);
}

function verdict() {
  const fix = run.corrections[method], passed = fix.outcome === "verified";
  const other = method === "blur" ? "mask" : "blur";
  shownBox = null;
  $("timeline").hidden = true;
  $("switch").hidden = false;
  play(method, 6);
  drawBox();
  return show(4, passed ? "The rival is no longer detected" : "The rival is still visible",
    el("p", {}, `NovaFlow analysed the corrected video again. That took ${took(fix.check_seconds)} in the real run.`),
    el("p", { className: `answer ${passed ? "good" : "bad"}` },
      el("strong", {}, passed ? "Correction worked. " : "Correction failed. "), fix.explanation),
    passed ? null : el("p", {}, "The name can no longer be read, but the model still recognised the red can at "
      + `${fix.still_seen_at.map((t) => `0:0${t}`).join(", ")}. NovaFlow reports that instead of claiming success.`),
    method === "mask" ? el("p", {}, "Look closely: a thin edge of the can still shows beside the mask. “No longer detected” is a check, not a guarantee. A reviewer can widen the region and run it again.") : null,
    el("h3", {}, "Still open in this video"),
    el("ul", {}, ...fix.remaining.map((title) => el("li", {}, title))),
    method === "mask" ? el("p", { className: "small" }, "The false alarm from step 2 did not come back in this check. Small models are not perfectly consistent, which is why a person decides.") : null,
    el("div", { className: "actions" },
      button(`Try ${other === "mask" ? "the solid mask" : "blur"} instead`, () => { method = other; go(verdict); }, passed ? "secondary" : "primary"),
      button("Start again", restart, "secondary")),
    el("p", { className: "small" }, "Next: ", el("a", { href: "index.html#evaluation" }, "how well it works, measured"), " or ",
      el("a", { href: "https://github.com/YushBytes/Amazon_Nova_Project" }, "the source code"), "."));
}

function restart() {
  selected = method = shownBox = null;
  for (const key of Object.keys(decisions)) delete decisions[key];
  $("switch").hidden = $("timeline").hidden = true;
  play("original", 0);
  drawBox();
  go(intro);
}

for (const event of ["timeupdate", "seeked", "loadeddata"]) video.addEventListener(event, drawBox);
$("switch").addEventListener("click", (event) => {
  const name = event.target.dataset.video;
  if (name) play(name === "corrected" ? method : "original", video.currentTime);
});
fetch("media/try/run.json")
  .then((response) => (response.ok ? response.json() : Promise.reject(new Error("not found"))))
  .then((data) => {
    run = data;
    $("app").hidden = false;
    intro();
  })
  .catch(() => { $("failed").hidden = false; });
