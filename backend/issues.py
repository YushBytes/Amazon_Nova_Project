"""Findings consolidated into reviewable issues (ADR 0030). Pure: no I/O.

A per-frame finding answers "what did the model say about this still?". A
reviewer needs "what is wrong, where, from when to when, under which of my
rules, how sure are we, and what should I do?". This module derives that from
stored evidence only:

- Consecutive sampled frames showing the same rule (or baseline category) in
  overlapping regions become ONE issue with a time range; every underlying
  finding stays listed as evidence.
- Required items not observed, failed file properties and prohibited spoken
  phrases become issues from the rule outcomes.
- "Why it matters" is the customer's own rule text, never invented.
- Certainty is qualitative and says what supports it: text read on screen,
  a close-up reading, or the model's judgment alone. No percentage is made up.
- A finding whose close-up reads only a name the rule ALLOWS is kept, marked
  `allowed_name_read`, and listed separately - never dropped.
- The recommended action is a fixed template per rule kind, filled with
  observed times; it never claims an outcome.
"""
from __future__ import annotations

import hashlib
import re
import unicodedata
from typing import Any

# Sampled frames further apart than this are separate issues (seconds). The
# default sampling is 1 fps, so 2.0 s tolerates one missing sample.
MAX_GAP_SECONDS = 2.0
MIN_LINK_IOU = 0.1
SET_ASIDE = "allowed_name_read"
CERTAINTY_ORDER = ("text_confirmed", "close_up_confirmed", "text_not_found",
                   "needs_confirmation", SET_ASIDE)


def _norm(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


def _contains(text: str, phrase: str) -> bool:
    t, p = f" {_norm(text)} ", f" {_norm(phrase)} "
    return len(p.strip()) >= 2 and p in t


def _iou(a, b) -> float:
    if not a or not b:
        return 0.0
    y0, x0, y1, x1 = max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])
    inter = max(0.0, y1 - y0) * max(0.0, x1 - x0)
    area = lambda r: max(0.0, r[2] - r[0]) * max(0.0, r[3] - r[1])  # noqa: E731
    union = area(a) + area(b) - inter
    return inter / union if union else 0.0


def _words(category_key: str) -> str:
    return (category_key or "other").replace("_", " ")


def clock(seconds: float | None) -> str:
    s = int(round(float(seconds or 0)))
    return f"{s // 60}:{s % 60:02d}"


def _span(start: float, end: float) -> str:
    return clock(start) if round(start) == round(end) else f"{clock(start)}–{clock(end)}"


def _issue_id(*parts: Any) -> str:
    return "iss_" + hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()[:12]


def _why(rule: dict | None, category_key: str) -> str:
    if rule:
        text = (rule.get("description") or "").strip()
        return (f"Your rule “{rule['title']}”: {text}" if text
                else f"Your rule “{rule['title']}”.")
    return f"Flagged by the baseline check for {_words(category_key)}."


def _read_class(finding: dict, rule: dict | None) -> str | None:
    """What the close-up read, against the rule: a listed name, an allowed name,
    other text, or nothing legible (None)."""
    read = str((finding.get("second_look") or {}).get("read") or "")
    if not read.strip():
        return None
    if any(_contains(read, p) for p in (rule or {}).get("phrases") or []):
        return "listed"
    if any(_contains(read, a) for a in (rule or {}).get("allowed_phrases") or []):
        return "allowed"
    return "other"


def _track(findings: list[dict], rule: dict | None = None) -> list[list[dict]]:
    """Chain findings of one rule into tracks by time gap and region overlap.

    A different close-up reading breaks the chain: a rival can followed by an
    allowed bottle in the same place is two objects, not one long issue (found
    on a real advert, ADR 0030).
    """
    tracks: list[list[dict]] = []
    for f in sorted(findings, key=lambda x: (x["timestamp"], x["detection_index"])):
        best, best_score = None, -1.0
        mine = _read_class(f, rule)
        for track in tracks:
            last = track[-1]
            if f["timestamp"] - last["timestamp"] > MAX_GAP_SECONDS or last["timestamp"] == f["timestamp"]:
                continue
            theirs = next((c for c in (_read_class(m, rule) for m in reversed(track)) if c), None)
            if mine and theirs and mine != theirs:
                continue
            score = _iou(last.get("bounding_box"), f.get("bounding_box"))
            boxes = last.get("bounding_box") and f.get("bounding_box")
            if boxes and score < MIN_LINK_IOU:
                continue
            if score > best_score:
                best, best_score = track, score
        if best is None:
            tracks.append([f])
        else:
            best.append(f)
    return tracks


def _certainty(rule: dict | None, members: list[dict], text_matches: list[dict],
               start: float, end: float) -> tuple[str, str]:
    near = [m for m in text_matches
            if m.get("first_seen") is not None
            and float(m["first_seen"]) <= end + 1.0 and float(m.get("last_seen") or m["first_seen"]) >= start - 1.0]
    if near:
        return "text_confirmed", f"The listed text “{near[0]['text'][:60]}” was read on screen at {clock(near[0]['first_seen'])}."
    phrases = (rule or {}).get("phrases") or []
    allowed = (rule or {}).get("allowed_phrases") or []
    reads = [str((m.get("second_look") or {}).get("read") or "") for m in members]
    reads = [r for r in reads if r.strip()]
    if phrases and any(_contains(r, p) for r in reads for p in phrases):
        hit = next(r for r in reads if any(_contains(r, p) for p in phrases))
        return "close_up_confirmed", f"A close-up reading found “{hit[:60]}”, a name your rule lists."
    if allowed and reads and all(any(_contains(r, a) for a in allowed) for r in reads) \
            and not any(_contains(r, p) for r in reads for p in phrases):
        return SET_ASIDE, (f"A close-up reading found “{reads[0][:60]}”, a name your rule "
                           "allows. Check it before acting; it is kept, not removed.")
    if reads:
        return "needs_confirmation", (f"The model flagged this; a close-up reading found "
                                      f"“{reads[0][:60]}”. A person should confirm it.")
    return "needs_confirmation", "Model judgment only. A person should confirm it."


def _visual_action(boxed: bool, start: float, end: float) -> str:
    if boxed:
        return (f"Review the highlighted region. If it is confirmed, blur or mask it from "
                f"{clock(start)} to {clock(end)}; the correction builds a new video and the "
                "original is kept.")
    return (f"Review the frames at {_span(start, end)}. No region was located, so a correction "
            "needs a region drawn by you.")


def build(frames: list[dict], policy: dict | None, sampling_gap: float | None = None) -> dict:
    """Issues for one published analysis.

    `frames` are audited frame rows (timestamp, frame_number, detections).
    `policy` is the published policy summary (rules + rule_checks) or None.
    """
    rules = {r["rule_id"]: r for r in (policy or {}).get("rules") or []}
    checks = {c["rule_id"]: c for c in (policy or {}).get("rule_checks") or []}
    findings: list[dict] = []
    for row in frames:
        for index, det in enumerate(row.get("detections") or []):
            findings.append({
                "frame_number": int(row["frame_number"]), "detection_index": index,
                "timestamp": float(row.get("timestamp") or 0),
                "category_key": det.get("category_key") or "other",
                "description": str(det.get("description") or ""),
                "risk_level": det.get("risk_level"), "bounding_box": det.get("bounding_box"),
                "rule_id": det.get("rule_id") if det.get("rule_id") in rules else None,
                "second_look": det.get("second_look") if isinstance(det.get("second_look"), dict) else None,
            })

    groups: dict[str, list[dict]] = {}
    for f in findings:
        groups.setdefault(f["rule_id"] or f"cat:{f['category_key']}", []).append(f)

    issues: list[dict] = []
    covered_text: set[str] = set()
    for key, members_all in groups.items():
        rule = rules.get(key)
        matches = (checks.get(key) or {}).get("text_matches") or []
        for members in _track(members_all, rule):
            start, end = members[0]["timestamp"], members[-1]["timestamp"]
            certainty, basis = _certainty(rule, members, matches, start, end)
            if certainty == "text_confirmed":
                covered_text.update(m["text"] for m in matches)
            rep = max(members, key=lambda m: (m.get("bounding_box") is not None, -abs(m["timestamp"] - (start + end) / 2)))
            levels = [m["risk_level"] for m in members if m["risk_level"] in ("high", "medium", "low")]
            severity = (rule or {}).get("severity") or (min(levels, key=("high", "medium", "low").index) if levels else None)
            boxed = any(m.get("bounding_box") for m in members)
            issues.append({
                "issue_id": _issue_id(key, members[0]["frame_number"], members[0]["detection_index"]),
                "source": "visual",
                "title": (f"Potential issue under \u201c{rule['title']}\u201d" if rule
                          else f"Possible {_words(members[0]['category_key'])}"),
                "rule_id": rule["rule_id"] if rule else None,
                "rule_title": rule["title"] if rule else None,
                "category_key": members[0]["category_key"],
                "start": start, "end": end, "time_label": _span(start, end),
                "severity": severity, "observed": rep["description"],
                "why_it_matters": _why(rule, members[0]["category_key"]),
                "certainty": certainty, "certainty_basis": basis,
                "recommended_action": _visual_action(boxed, start, end),
                "needs_review": True,
                "evidence": {"frame_number": rep["frame_number"], "detection_index": rep["detection_index"],
                             "timestamp": rep["timestamp"], "bounding_box": rep.get("bounding_box")},
                "findings": [{"frame_number": m["frame_number"], "detection_index": m["detection_index"],
                              "timestamp": m["timestamp"]} for m in members],
            })

    # Rule outcomes that are issues in their own right.
    for rid, check in checks.items():
        rule = rules.get(rid)
        if rule is None:
            continue
        status, kind = check.get("status"), rule.get("kind")
        base = {"rule_id": rid, "rule_title": rule["title"], "category_key": rule.get("category"),
                "severity": rule.get("severity"), "why_it_matters": _why(rule, rule.get("category")),
                "observed": check.get("detail") or "", "needs_review": True, "evidence": None,
                "findings": []}
        if kind == "required_visual" and status == "not_observed":
            issues.append({**base, "issue_id": _issue_id(rid, "missing"), "source": "missing",
                           "title": f"Required item not found: {rule['title']}",
                           "start": None, "end": None, "time_label": "Whole video",
                           # Absence is never "confirmed": it was not READ (ADR 0030).
                           "certainty": "text_not_found" if check.get("checked_by") == "recognised_text" else "needs_confirmation",
                           "certainty_basis": ("None of the listed text was read in any analysed frame."
                                               if check.get("checked_by") == "recognised_text"
                                               else "The model did not see it in any sampled frame. A person should confirm it."),
                           "recommended_action": ("Add it to the edit and upload the new version. If it is "
                                                  "already there, check by eye: small or stylised text can "
                                                  "be missed.")})
        elif kind == "media" and status == "failed":
            issues.append({**base, "issue_id": _issue_id(rid, "media"), "source": "file",
                           "title": f"File requirement not met: {rule['title']}",
                           "start": None, "end": None, "time_label": "Whole file",
                           "certainty": "measured", "certainty_basis": "Measured exactly from the file.",
                           "needs_review": False,
                           "recommended_action": "Export the video again so that it meets this requirement, then upload it."})
        elif kind == "audio_content" and status in ("findings", "not_observed"):
            heard = status == "findings"
            at = check.get("first_heard")
            issues.append({**base, "issue_id": _issue_id(rid, "audio"), "source": "audio",
                           "title": (f"Prohibited phrase heard: {rule['title']}" if heard
                                     else f"Required phrase not heard: {rule['title']}"),
                           "start": at, "end": at, "time_label": (f"Heard at {clock(at)}" if at is not None else "Soundtrack"),
                           "certainty": "transcript", "certainty_basis": "Matched as exact words in the English transcript, which can mishear words.",
                           "recommended_action": ("Remove or re-record the line, then upload the new version."
                                                  if heard else "Add the required line to the soundtrack, or confirm by listening.")})
        elif kind == "prohibited_visual":
            # Listed text read on screen that no visual finding covers.
            for m in (check.get("text_matches") or []):
                if m["text"] in covered_text:
                    continue
                t0 = float(m.get("first_seen") or 0)
                t1 = float(m.get("last_seen") or t0)
                issues.append({**base, "issue_id": _issue_id(rid, "text", m["text"]), "source": "text",
                               "title": f"Prohibited text on screen: {rule['title']}",
                               "start": t0, "end": t1, "time_label": _span(t0, t1),
                               "observed": f"Recognised text “{m['text'][:80]}”.",
                               "certainty": "text_confirmed",
                               "certainty_basis": "Read on screen by text recognition, matched as exact words.",
                               "recommended_action": (f"Review the frames at {_span(t0, t1)}. If confirmed, "
                                                      "blur or mask the text, or remove it in the edit."),
                               "evidence": ({"frame_number": m["frame_number"], "detection_index": None,
                                             "timestamp": t0, "bounding_box": None}
                                            if m.get("frame_number") is not None else None)})

    rank = {"high": 0, "medium": 1, "low": 2, None: 3}
    issues.sort(key=lambda i: (i["certainty"] == SET_ASIDE, rank.get(i["severity"], 3),
                               i["start"] if i["start"] is not None else -1))
    active = [i for i in issues if i["certainty"] != SET_ASIDE]
    return {
        "issues": active,
        "set_aside": [i for i in issues if i["certainty"] == SET_ASIDE],
        "counts": {s: sum(1 for i in active if i["severity"] == s) for s in ("high", "medium", "low")},
        "finding_count": len(findings),
    }


__all__ = ("CERTAINTY_ORDER", "MAX_GAP_SECONDS", "SET_ASIDE", "build", "clock")
