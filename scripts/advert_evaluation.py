"""Held-out synthetic adverts through the REAL running stack (ADR 0032).

    python scripts/advert_evaluation.py --out docs/evaluation/adverts-v1.json
    python scripts/advert_evaluation.py --correct      # correction outcomes too

Renders adverts with known ground truth (invented brand names, none used while
tuning), uploads each from a throwaway account, waits for the local model and
scores what the API reports: per rule, per event, per sampled frame, region
and time overlap. Nothing is scored by reading internal state. Small and
synthetic: evidence of behaviour, not an accuracy guarantee. Never billed.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))
from evaluation import iou, wilson  # noqa: E402

import _localhost_cookies  # noqa: E402  (same directory)

API = os.getenv("NOVAFLOW_API_BASE", "http://localhost:8000")
ORIGIN = os.getenv("NOVAFLOW_WEB_ORIGIN", "http://localhost:3000")
BRANDS = ["Larkspur", "LARK"]
RULES = {
    "rival": {"kind": "prohibited_visual", "title": "No Zestra branding", "severity": "high",
              "category": "competitor_branding", "phrases": ["ZESTRA"], "allowed_phrases": BRANDS,
              "description": "The ZESTRA soft drink brand: its name, logo or products."},
    "claim": {"kind": "prohibited_visual", "title": "No clinical claims", "severity": "medium",
              "category": "claims", "phrases": ["Clinically proven"],
              "description": "Text that claims the drink is clinically proven."},
    "notice": {"kind": "required_visual", "title": "Responsibility notice", "severity": "high",
               "category": "disclaimer", "phrases": ["Please recycle this can"],
               "description": "The notice Please recycle this can must be shown."},
}
SPOKEN = {"kind": "audio_content", "title": "No spoken guarantee", "severity": "high", "category": "claims",
          "phrases": ["guaranteed results"], "description": "Nobody may say guaranteed results.",
          "phrase_mode": "prohibited"}

# (kind, text, box [ymin,xmin,ymax,xmax] 0-1000, start, end, rule or None, x speed/s)
OWN = ("can", "LARK", [300, 120, 800, 300], 0, 99, None, 0)
NOTICE = ("text", "Please recycle this can", [900, 250, 960, 750], 0, 99, None, 0)
CLIPS = {
    "clean": (6, [OWN, NOTICE]),
    "rival-can": (6, [OWN, NOTICE, ("can", "ZESTRA", [300, 600, 820, 800], 1.5, 4.5, "rival", 0)]),
    "rival-small-poster": (6, [OWN, NOTICE, ("text", "ZESTRA", [150, 700, 200, 800], 2, 5, "rival", 0)]),
    "rival-moving": (6, [NOTICE, ("can", "ZESTRA", [300, 50, 820, 250], 0, 99, "rival", 110)]),
    "rival-obscured": (6, [OWN, NOTICE, ("can", "ZESTRA", [300, 600, 820, 800], 2, 5, "rival", 0),
                           ("block", "", [300, 755, 820, 900], 2, 5, None, 0)]),
    "claim-no-notice": (6, [OWN, ("text", "Clinically proven", [80, 200, 170, 800], 3, 99, "claim", 0)]),
    "multiple": (6, [OWN, ("can", "ZESTRA", [300, 600, 820, 800], 1, 5, "rival", 0),
                     ("text", "Clinically proven", [80, 200, 170, 800], 2, 5, "claim", 0)]),
    "other-brand-allowed": (6, [OWN, NOTICE, ("can", "MERIDIAN", [300, 600, 820, 820], 1, 5, None, 0)]),
    "brief-claim": (6, [OWN, NOTICE, ("text", "Clinically proven", [80, 200, 170, 800], 2.2, 2.7, "claim", 0)]),
    "two-scenes": (8, [NOTICE, ("scene", "", [], 3, 5, None, 0),
                       ("can", "ZESTRA", [300, 600, 820, 800], 0, 3, "rival", 0),
                       ("can", "LARK", [300, 400, 820, 600], 3, 5, None, 0),
                       ("can", "ZESTRA", [300, 150, 820, 350], 5, 99, "rival", 0)]),
}
FPS = 24


def render(name: str, seconds: int, items: list, out: Path, size=(640, 360)) -> Path:
    from PIL import Image, ImageDraw, ImageFont

    w, h = size
    command = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}",
               "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-crf", "20", "-pix_fmt", "yuv420p", str(out)]
    pipe = subprocess.Popen(command, stdin=subprocess.PIPE)
    for n in range(seconds * FPS):
        t = n / FPS
        shown = [i for i in items if i[3] <= t < i[4]]
        image = Image.new("RGB", size, (70, 95, 80) if any(i[0] == "scene" for i in shown) else (215, 222, 230))
        draw = ImageDraw.Draw(image)
        draw.rectangle([0, h * 0.82, w, h], fill=(150, 120, 90))
        for kind, text, box, _s, _e, _r, speed in shown:
            if kind == "scene":
                continue
            y0, x0, y1, x1 = (box[0] * h / 1000, (box[1] + speed * t) * w / 1000,
                              box[2] * h / 1000, (box[3] + speed * t) * w / 1000)
            if kind == "block":
                draw.rectangle([x0, y0, x1, y1], fill=(120, 90, 60))
                continue
            if kind == "can":
                draw.rounded_rectangle([x0, y0, x1, y1], 12, fill=(205, 60, 30) if text == "ZESTRA" else (40, 90, 170))
            points = 8
            while points < 200 and draw.textlength(text, font=ImageFont.load_default(points + 1)) < (x1 - x0) * 0.92:
                points += 1
            draw.text(((x0 + x1) / 2, (y0 + y1) / 2), text, anchor="mm", font=ImageFont.load_default(points),
                      fill="white" if kind == "can" else (20, 20, 20))
        pipe.stdin.write(image.tobytes())
    pipe.stdin.close()
    if pipe.wait():
        raise RuntimeError(f"could not render {name}")
    return out


def add_speech(clip: Path, words: str) -> Path:
    """Windows' own speech engine; the clip is skipped elsewhere."""
    wav, out = clip.with_suffix(".wav"), clip.with_name("spoken.mp4")
    subprocess.run(["powershell", "-NoProfile", "-Command",
                    "Add-Type -AssemblyName System.Speech; $s=New-Object System.Speech.Synthesis.SpeechSynthesizer;"
                    f"$s.SetOutputToWaveFile('{wav}'); $s.Speak('{words}'); $s.Dispose()"], check=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(clip), "-i", str(wav), "-c:v", "copy", "-c:a", "aac",
                    str(out)], check=True)
    return out


class Client:
    def __init__(self, brands: bool = True):
        self.c = httpx.Client(base_url=API, headers={"Origin": ORIGIN}, timeout=120)
        email = f"eval-{uuid.uuid4().hex[:10]}@example.com"
        self.call("POST", "/auth/signup", csrf=True, json={
            "email": email, "password": f"eval {uuid.uuid4().hex}", "display_name": "Evaluation",
            **_localhost_cookies.invitation(API, email)})
        self.brands = brands

    def call(self, method, path, csrf=False, **kw):
        for _ in range(8):
            r = self.c.request(method, path, **kw)
            if r.status_code != 429:
                break
            time.sleep(10)
        if r.status_code >= 400:
            raise RuntimeError(f"{method} {path} -> {r.status_code} {r.text[:200]}")
        body = r.json()
        if csrf:
            self.c.headers["X-CSRF-Token"] = body["csrf_token"]
        return body

    def project(self, name, rules):
        body = {"name": name, **({"brand_names": BRANDS} if self.brands else {})}
        project = self.call("POST", "/projects", json=body)
        ids = {}
        if rules:
            policy = self.call("POST", "/policies", json={"name": name})
            policy = self.call("PATCH", f"/policies/{policy['policy_id']}",
                               json={"revision": policy["revision"], "rules": list(rules.values())})
            ids = {r["rule_id"]: key for key in rules for r in policy["draft_rules"]
                   if r["title"] == rules[key]["title"]}
            self.call("POST", f"/policies/{policy['policy_id']}/publish", json={"revision": policy["revision"]})
            self.call("POST", f"/projects/{project['project_id']}/policy",
                      json={"revision": project["revision"], "policy_id": policy["policy_id"], "version": 1})
        return project["project_id"], ids

    def analyse(self, pid, clip: Path):
        started = self.call("POST", f"/projects/{pid}/videos",
                            json={"filename": clip.name, "size_bytes": clip.stat().st_size})
        vid, grant = started["video"]["video_id"], started["upload"]
        with clip.open("rb") as fh:
            httpx.post(grant["url"], data=grant["fields"], files={"file": (clip.name, fh, "video/mp4")},
                       timeout=120).raise_for_status()
        self.call("POST", f"/videos/{vid}/upload/complete", json={"start_analysis": True})
        return vid

    def finished(self, vid):
        while True:
            video = self.call("GET", f"/videos/{vid}")
            if video["job"]["is_terminal"]:
                if video["job"]["state"] != "completed":
                    raise RuntimeError(f"{vid}: {video['job']['error_summary']}")
                return video
            time.sleep(4)


def truths(clip: str) -> list[dict]:
    seconds, items = CLIPS[clip]
    events = [{"rule": i[5], "start": i[3], "end": min(i[4], seconds), "box": i[2], "speed": i[6]}
              for i in items if i[5]]
    if not any(i[1] == RULES["notice"]["phrases"][0] for i in items):
        events.append({"rule": "notice", "start": None, "end": None, "box": None, "speed": 0})
    return events


def score(clip: str, issues: list[dict], findings: list[dict], ids: dict) -> dict:
    events, seconds = truths(clip), CLIPS[clip][0]
    left, rows = [i for i in issues if ids.get(i.get("rule_id"))], []
    for e in events:
        hits = [i for i in left if ids[i["rule_id"]] == e["rule"]
                and (e["start"] is None or (i["start"] < e["end"] and i["end"] >= e["start"]))]
        row = {**e, "found": bool(hits), "issues": len(hits)}
        if hits and e["start"] is not None:
            a, b = min(i["start"] for i in hits), max(i["end"] for i in hits)
            row["reported"] = [a, b]
            row["time_overlap"] = round(max(0, min(b, e["end"]) - max(a, e["start"]))
                                        / (max(b, e["end"]) - min(a, e["start"])), 3)
            ev = hits[0]["evidence"]
            shift = e["speed"] * ev["timestamp"]
            box = [e["box"][0], e["box"][1] + shift, e["box"][2], e["box"][3] + shift]
            row["region_iou"] = round(iou(box, ev["bounding_box"]), 3) if ev.get("bounding_box") else None
            row["severity_ok"] = {i["severity"] for i in hits} == {RULES[e["rule"]]["severity"]}
        rows.append(row)
        left = [i for i in left if i not in hits]
    frame = {"tp": 0, "fp": 0, "fn": 0, "tn": 0}
    for t in range(seconds):
        for rule in ("rival", "claim"):
            real = any(e["rule"] == rule and e["start"] <= t < e["end"] for e in events)
            seen = any(ids.get(f.get("rule_id")) == rule and abs(f["timestamp"] - t) < 0.1 for f in findings)
            frame["tp" if real and seen else "fn" if real else "fp" if seen else "tn"] += 1
    return {"events": rows, "extra_issues": [{"title": i["title"], "rule": ids[i["rule_id"]],
                                              "certainty": i["certainty"]} for i in left], "frames": frame}


def summary(clips: dict) -> dict:
    events = [e for c in clips.values() for e in c["events"]]
    tp, fn = sum(e["found"] for e in events), sum(not e["found"] for e in events)
    fp = sum(len(c["extra_issues"]) for c in clips.values())
    clean = [(n, r) for n in clips for r in RULES if r not in {e["rule"] for e in truths(n)}]
    false = {(n, x["rule"]) for n, c in clips.items() for x in c["extra_issues"]} & set(clean)
    timed = [e for e in events if e.get("time_overlap") is not None]
    fr = {k: sum(c["frames"][k] for c in clips.values()) for k in ("tp", "fp", "fn", "tn")}
    ratio = lambda a, b: round(a / b, 3) if b else None  # noqa: E731
    p, r = ratio(tp, tp + fp), ratio(tp, tp + fn)
    return {
        "clips": len(clips), "events": len(events), "tp": tp, "fp": fp, "fn": fn,
        "event_precision": p, "event_precision_ci95": wilson(tp, tp + fp),
        "event_recall": r, "event_recall_ci95": wilson(tp, tp + fn),
        "event_f1": round(2 * p * r / (p + r), 3) if p and r else None,
        "clean_rule_checks": len(clean), "false_positive_rate": ratio(len(false), len(clean)),
        "split_events": sum(e["issues"] > 1 for e in events),
        "mean_time_overlap": ratio(sum(e["time_overlap"] for e in timed), len(timed)),
        "mean_region_iou": ratio(sum(e["region_iou"] or 0 for e in timed), len(timed)),
        "rule_severity_correct": ratio(sum(e["severity_ok"] for e in timed), len(timed)),
        "frame": {**fr, "precision": ratio(fr["tp"], fr["tp"] + fr["fp"]), "recall": ratio(fr["tp"], fr["tp"] + fr["fn"])},
    }


def corrections(client: Client, vid: str, pid: str, seconds: float) -> list[dict]:
    """A right, a too-short and a chained correction, each re-analysed for real."""
    def fix(video, rule, method, window=None):
        issues = client.call("GET", f"/videos/{video}/issues")["issues"]
        issue = next(i for i in issues if i.get("rule_title") == RULES[rule]["title"])
        ev = issue["evidence"]
        rem = client.call("POST", "/remediations", json={"video_id": video, "frame_number": ev["frame_number"],
                                                        "detection_index": ev["detection_index"]})
        want = rem["suggested"]
        start, end = window or (want["start_seconds"], want["end_seconds"])
        rid = rem["remediation_id"]
        rem = client.call("PATCH", f"/remediations/{rid}/edit", json={
            "revision": rem["edit_revision"], "method": method, "bounding_box": want["bounding_box"],
            "start_seconds": start, "end_seconds": end, "motion": want["motion"]})
        client.call("POST", f"/remediations/{rid}/approve", json={"edit_revision": rem["edit_revision"]})
        client.call("POST", f"/remediations/{rid}/execute")
        t0 = time.time()
        while True:
            now = client.call("GET", f"/remediations/{rid}/status")
            v = now.get("verification") or {}
            if now["state"] in ("verified", "verification_failed", "failed") or v.get("outcome") == "inconclusive":
                break
            time.sleep(4)
        row = {"rule": rule, "method": method, "window": [start, end], "state": now["state"],
               "result": v.get("result"), "reason": v.get("reason"), "next_step": v.get("next_step"),
               "seconds": round(time.time() - t0)}
        print("correction", json.dumps(row), flush=True)
        return row, now.get("output_video_id")

    short, _ = fix(vid, "rival", "mask", (1.0, 3.0))
    first, output = fix(vid, "rival", "mask")
    chained, _ = fix(output, "claim", "blur")
    return [short, first, chained]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out")
    parser.add_argument("--no-brand-names", action="store_true", help="for a build without the field")
    parser.add_argument("--correct", action="store_true")
    parser.add_argument("--only", help="comma-separated clip names")
    parser.add_argument("--name", default="Held-out adverts",
                        help="policy name; it is in the prompt, so another name is a real repeat run")
    args = parser.parse_args()
    _localhost_cookies.allow_for(ORIGIN)
    client = Client(brands=not args.no_brand_names)
    names = args.only.split(",") if args.only else list(CLIPS)
    work = Path(tempfile.mkdtemp())
    files = {n: render(n, *CLIPS[n], work / f"{n}.mp4") for n in names}
    pid, ids = client.project(args.name, RULES)
    t0, vids = time.time(), {}
    for n in names:                                   # small queue: accounts have one running job
        vids[n] = client.analyse(pid, files[n])
        video = client.finished(vids[n])
        usage = (video["result"].get("usage") or {})
        issues = client.call("GET", f"/videos/{vids[n]}/issues")
        findings = client.call("GET", f"/videos/{vids[n]}/findings?limit=50")["items"]
        row = score(n, issues["issues"], findings, ids)
        row.update(set_aside=len(issues["set_aside"]), provider_calls=usage.get("provider_calls"),
                   reused_frames=usage.get("reused_frames"), at=round(time.time() - t0),
                   checks={ids[c["rule_id"]]: c["status"] for c in video["result"]["policy"]["rule_checks"]})
        vids[n] = (vids[n], row)
        print(n, json.dumps(row), flush=True)
    clips = {n: row for n, (_v, row) in vids.items()}
    out = {"set": "adverts-v1", "synthetic": True, "summary": summary(clips), "seconds": round(time.time() - t0),
           "clips": clips}
    # The general check: no policy, the advertiser's own names set on the project.
    gid, _ = client.project("Held-out general", None)
    out["general"] = {}
    for n in [n for n in ("clean", "rival-can", "other-brand-allowed") if n in names]:
        vid = client.analyse(gid, files[n])
        client.finished(vid)
        got = client.call("GET", f"/videos/{vid}/issues")
        out["general"][n] = [[i["title"], i["time_label"], i["severity"], i["certainty"]] for i in got["issues"]]
        print("general", n, out["general"][n], flush=True)
    if os.name == "nt" and not args.only:
        spoken = add_speech(files["clean"], "Larkspur soda. Guaranteed results in one week.")
        sid, sids = client.project("Held-out speech", {"spoken": SPOKEN})
        vid = client.analyse(sid, spoken)
        client.finished(vid)
        got = client.call("GET", f"/videos/{vid}/issues")["issues"]
        out["speech"] = [[i["title"], i["time_label"], i["certainty"]] for i in got]
        print("speech", out["speech"], flush=True)
    if args.correct and "multiple" in vids:
        out["corrections"] = corrections(client, vids["multiple"][0], pid, 6)
    print(json.dumps(out["summary"], indent=1), flush=True)
    if args.out:
        Path(args.out).write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
