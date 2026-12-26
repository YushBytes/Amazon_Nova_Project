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
- A finding is kept but listed separately (`allowed_name_read`), never dropped,
  when only a name the rule ALLOWS was read on it, or when the model's own note
  says the item is not there.
- The recommended action is a fixed template per rule kind, filled with
  observed times; it never claims an outcome.
"""
from __future__ import annotations

import hashlib
from collections import Counter
import re
from typing import Any

import text_evidence as te

# Sampled frames further apart than this are separate issues (seconds). The
# default sampling is 1 fps, so 2.0 s tolerates one missing sample.
MAX_GAP_SECONDS = 2.0
MIN_LINK_IOU = 0.1
SET_ASIDE = "allowed_name_read"
CERTAINTY_ORDER = ("text_confirmed", "close_up_confirmed", "text_not_found",
                   "needs_confirmation", SET_ASIDE)


def _iou(a, b) -> float:
    if not a or not b:
        return 0.0
    y0, x0, y1, x1 = max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])
    inter = max(0.0, y1 - y0) * max(0.0, x1 - x0)
    area = lambda r: max(0.0, r[2] - r[0]) * max(0.0, r[3] - r[1])  # noqa: E731
    union = area(a) + area(b) - inter
    return inter / union if union else 0.0


def _overlap(a, b) -> float:
    """IoU, or how much of the smaller region lies in the larger: a box around
    the words on a can and a box around the can are the same place."""
    if not a or not b:
        return 0.0
    return max(_iou(a, b), te.containment(a, b), te.containment(b, a))


def _words(category_key: str) -> str:
    return (category_key or "other").replace("_", " ")


def clock(seconds: float | None) -> str:
    s = int(round(float(seconds or 0)))
    return f"{s // 60}:{s % 60:02d}"


def precise(seconds: float) -> str:
    """0:09.0 - used where a tenth of a second matters (correction times)."""
    s = round(float(seconds or 0), 1)
    return f"{int(s // 60)}:{s % 60:04.1f}"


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


def _branding_why(name: str | None, brand_names: list[str]) -> str:
    who = f"“{name}”" if name else "This branding"
    if not brand_names:
        return (f"No brand name is set for this project, so NovaFlow cannot tell whether {who} is your "
                "own branding or another company's. Set it in the project's settings and analyse again.")
    return (f"{who} is not one of your brand names. NovaFlow does not know whether it is a competitor, a "
            "partner or something else; a brand policy can say which names are allowed or prohibited.")


def _readings(finding: dict) -> list[str]:
    """Text tied to this finding, strongest first."""
    second = (finding.get("second_look") or {}).get("read") or ""
    return [t for t in (finding.get("text_read"), str(second)) if t and str(t).strip()]


def _brand_name(finding: dict) -> tuple[str | None, bool]:
    """(the name shown on a baseline branding finding, was it read as text?).

    The model names it; recognised text inside the region confirms it."""
    name, lines = finding.get("observed_name"), finding.get("screen_text") or []
    if name and any(te.contains(line, name) for line in lines):
        return name, True
    if name:
        return name, False
    return (lines[0], True) if len(lines) == 1 else (None, False)


_QUOTED = re.compile(r"[\"“‘']([^\"“”‘’']{2,60})[\"”’']")
_SATISFIED = re.compile(r"\b(rule is (satisfied|met|not violated)|no violation|does not violate)\b", re.I)
_ABSENT = re.compile(r"\b(is|are) (not (visible|present|shown)|absent)\b", re.I)


def _denies_itself(finding: dict) -> bool:
    """The model filed a finding whose own words say there is none (measured:
    "'RIVALCOLA' is not visible ... this rule is satisfied")."""
    text = finding.get("description") or ""
    return bool(_SATISFIED.search(text) or (_ABSENT.search(text) and not finding.get("bounding_box")))


def _allowed_name(finding: dict, rule: dict | None, lines: list[dict]) -> str | None:
    """The allowed name this finding is really about, when text proves it: the
    model quotes only allowed names, one of them was READ in this frame, and no
    listed name was, not even partly. The model's quote alone proves nothing."""
    listed, allowed = (rule or {}).get("phrases"), (rule or {}).get("allowed_phrases")
    quoted = _QUOTED.findall(finding.get("description") or "")
    if not (listed and allowed and quoted) or any(te.find(p, lines) for p in listed):
        return None
    if not all(te.classify(q, listed, allowed) == "allowed" for q in quoted):
        return None
    return next((q for q in quoted if any(te.contains(x["text"], q) for x in lines)), None)


def _read_class(finding: dict, rule: dict | None) -> str | None:
    """What was read on the item, against the rule: "listed", "partial" (a
    cropped or misread listed name), "allowed", "other", or None (nothing
    legible). For a baseline branding finding, "allowed" is the owner's name."""
    listed, allowed = (rule or {}).get("phrases"), (rule or {}).get("allowed_phrases")
    if rule is None:
        return None
    if rule.get("baseline"):
        name, read = _brand_name(finding)
        lines = finding.get("screen_text") or []
        if name and te.classify(name, None, allowed) == "allowed" and (
                read or not lines or any(te.classify(x, None, allowed) == "allowed" for x in lines)):
            return "allowed"
        return f"name:{te.fold(name)}" if name else None
    readings = _readings(finding)
    classes = [te.classify(t, listed, allowed) for t in readings]
    # Other text near an item says nothing about the item itself.
    classes += [c for c in (te.classify(t, listed, allowed) for t in finding.get("screen_text") or [])
                if c in ("listed", "allowed")]
    best = next((c for c in ("listed", "allowed", "partial", "other") if c in classes), None)
    if best in ("listed", "allowed", "partial"):
        return best
    if _denies_itself(finding):
        return "denied"
    return "allowed" if finding.get("allowed_name") else best


def says_absent(finding: dict, rule: dict | None) -> bool:
    """The finding's own words say the item is not there, and no listed or
    similar text was read on it. Such a finding is not evidence that it is."""
    return _read_class(finding, rule) == "denied"


def _compatible(a: str | None, b: str | None) -> bool:
    if a is None or b is None or a == b:
        return True
    if a.startswith("name:") and b.startswith("name:"):
        return te.is_partial(a[5:], b[5:]) or te.is_partial(b[5:], a[5:])
    return {a, b} == {"listed", "partial"}


def _track(findings: list[dict], rule: dict | None = None,
           cuts: list[float] | None = None) -> list[list[dict]]:
    """Chain findings of one rule into tracks: the same thing, over time.

    Two consecutive sightings are one track when they are close in time, their
    readings do not contradict each other (a rival can followed by an allowed
    bottle in the same place is two objects) and they either overlap or carry
    the same listed name (an object that moves). A scene cut ends a track
    unless the same thing stays in the same place across it.
    """
    tracks: list[list[dict]] = []
    known: list[str | None] = []      # the latest reading of each track
    for ts in sorted({f["timestamp"] for f in findings}):
        now = [f for f in findings if f["timestamp"] == ts]
        pairs = []
        for fi, f in enumerate(now):
            mine = _read_class(f, rule)
            for ti, track in enumerate(tracks):
                last = track[-1]
                if ts - last["timestamp"] > MAX_GAP_SECONDS:
                    continue
                both = last.get("bounding_box") and f.get("bounding_box")
                place = _overlap(last.get("bounding_box"), f.get("bounding_box"))
                cut = any(last["timestamp"] < c <= ts for c in cuts or [])
                if not _compatible(known[ti], mine):
                    # Within one continuous shot, in the same place, a stray
                    # reading is a misreading, not a new object.
                    if cuts is None or cut or place < 0.5 or "allowed" in (known[ti], mine):
                        continue
                same_name = mine == known[ti] == "listed" or (mine or "").startswith("name:") and mine == known[ti]
                if both and place < (0.3 if cut else MIN_LINK_IOU) and (cut or not same_name):
                    continue
                pairs.append((place, fi, ti))
        used_f, used_t = set(), set()
        for _, fi, ti in sorted(pairs, key=lambda p: -p[0]):
            if fi in used_f or ti in used_t:
                continue
            used_f.add(fi)
            used_t.add(ti)
            tracks[ti].append(now[fi])
            read = _read_class(now[fi], rule)
            if read and known[ti] != "listed":
                known[ti] = read
        for fi, f in enumerate(now):
            if fi not in used_f:
                tracks.append([f])
                known.append(_read_class(f, rule))
    return tracks


def _certainty(rule: dict | None, members: list[dict], near: list[dict]) -> tuple[str, str]:
    phrases = (rule or {}).get("phrases") or []
    exact = [m for m in members if m.get("text_match") == "exact"]
    if exact:
        times = sorted({m["timestamp"] for m in exact})
        n = len(times)
        return "text_confirmed", (f"The listed text “{exact[0]['text_read'][:60]}” was read on screen in {n} sampled "
                                  f"frame{'' if n == 1 else 's'} ({_span(times[0], times[-1])}).")
    if near:
        return "text_confirmed", f"The listed text “{near[0]['text'][:60]}” was read on screen at {clock(near[0]['first_seen'])}."
    classes = [c for c in (_read_class(m, rule) for m in members) if c]
    if (rule or {}).get("baseline"):
        if classes and all(c == "allowed" for c in classes):
            return SET_ASIDE, "The name read here is one of your own brand names. It is kept, not removed."
        name, read = next(((n, r) for n, r in map(_brand_name, members) if n), (None, False))
        if name:
            return "needs_confirmation", (
                (f"The name “{name[:60]}” was read on screen. " if read else
                 f"The model reported the name “{name[:60]}”; text recognition did not confirm it. ")
                + "Whether it is a problem is for a person to decide.")
        return "needs_confirmation", "Model judgment only. A person should confirm it."
    reads = [r for m in members for r in _readings(m)]
    if phrases and "listed" in classes:
        hit = next((r for r in reads if te.classify(r, phrases) == "listed"), None)
        if hit:
            return "close_up_confirmed", f"A close-up reading found “{hit[:60]}”, a name your rule lists."
    if classes and all(c == "denied" for c in classes):
        return SET_ASIDE, ("The model's own note says the item is not there, and no listed text was read. "
                           "Check it if you are unsure; it is kept, not removed.")
    if "allowed" in classes and all(c in ("allowed", "denied") for c in classes):
        name = next(n for m in members for n in (m.get("allowed_name"), *_readings(m), *(m.get("screen_text") or []))
                    if n and te.classify(n, phrases, (rule or {}).get("allowed_phrases")) == "allowed")
        other = next((r for r in reads if te.classify(r, None, (rule or {}).get("allowed_phrases")) != "allowed"), None)
        return SET_ASIDE, (f"The name read here is “{name[:60]}”, which your rule allows. "
                           + (f"One close-up reading differed (“{other[:60]}”). " if other else "")
                           + "Check it before acting; it is kept, not removed.")
    if "partial" in classes:
        hit = next(r for r in reads if te.classify(r, phrases) == "partial")
        return "needs_confirmation", (f"“{hit[:60]}” was read, which is close to a listed name but not the same. "
                                      "A person should confirm it.")
    if reads:
        return "needs_confirmation", (f"The model flagged this; a close-up reading found "
                                      f"“{reads[0][:60]}”. A person should confirm it.")
    return "needs_confirmation", "Model judgment only. A person should confirm it."


def _region(box) -> str:
    if not box:
        return ""
    y, x = (box[0] + box[2]) / 2000, (box[1] + box[3]) / 2000
    row = "top" if y < 1 / 3 else "bottom" if y > 2 / 3 else "middle"
    col = "left" if x < 1 / 3 else "right" if x > 2 / 3 else "centre"
    return "centre of the frame" if (row, col) == ("middle", "centre") else f"{row} {col} of the frame"


def _exposure(first: float, last: float, times: list[float], cuts: list[float],
              duration: float | None) -> dict:
    """How long the item can have been on screen, not just when it was sampled.

    It appeared after the previous clean sample and was gone by the next one;
    a scene cut in between gives the exact moment. `start`/`end` use a cut
    where there is one, else the sighting. `window` always reaches the clean
    side: a correction that stops at the last SIGHTING leaves the item visible
    until it really disappears (the defect found on a real advert).
    """
    before = max((t for t in times if t < first - 1e-6), default=0.0)
    after = min((t for t in times if t > last + 1e-6), default=None)
    limit = after if after is not None else (duration if duration else last + 1.0)
    came = [c for c in cuts if before < c <= first + 1e-3]
    went = [c for c in cuts if last + 1e-3 < c <= limit + 1e-3]
    start = came[-1] if came else first
    end = went[0] if went else (duration if after is None and duration else last)
    return {"start": start, "end": max(end, start),
            "window": (came[-1] if came else before, went[0] if went else limit),
            "end_known": bool(went) or (after is None and duration is not None)}


def _padded(box: list[float]) -> list[float]:
    # The model's boxes run small: measured, 3% left a strip of a can uncovered.
    pad_y, pad_x = 0.08 * (box[2] - box[0]), 0.08 * (box[3] - box[1])
    return [round(max(0.0, box[0] - pad_y), 1), round(max(0.0, box[1] - pad_x), 1),
            round(min(1000.0, box[2] + pad_y), 1), round(min(1000.0, box[3] + pad_x), 1)]


def suggestion_for(issue: dict, box: list[float] | None) -> dict | None:
    """The issue's suggestion, for a correction proposed from one finding.

    Tracking starts at that finding's own time, so a moving region must be the
    finding's own box; one from another moment would follow the background."""
    fix = issue.get("suggested_correction")
    if not fix or fix["motion"] == "static":
        return fix
    return {**fix, "bounding_box": _padded(box)} if box else None


def _suggested(members: list[dict], window: tuple[float, float], anchor: list[float] | None) -> dict | None:
    """Region and time that cover every sighting, as a starting point the owner
    reviews. A region that moves is followed from `anchor`, the evidence box."""
    boxes = [m["bounding_box"] for m in members if m.get("bounding_box")]
    if not boxes:
        return None
    union = [min(b[0] for b in boxes), min(b[1] for b in boxes),
             max(b[2] for b in boxes), max(b[3] for b in boxes)]
    area = lambda b: (b[2] - b[0]) * (b[3] - b[1])  # noqa: E731
    largest = max(boxes, key=area)
    moving = area(union) > 2.5 * area(largest)
    return {"bounding_box": _padded(anchor if moving and anchor else union),
            "start_seconds": round(window[0], 3), "end_seconds": round(window[1], 3),
            "motion": "tracked" if moving else "static"}


def _visual_action(boxed: bool, exposure: dict) -> str:
    start, end = exposure["window"]
    if boxed:
        return (f"Review the highlighted region. If it is confirmed, blur, mask or cover it from "
                f"{precise(start)} to {precise(end)}, until it has left the screen. The correction builds "
                "a new video; the original is kept.")
    return (f"Review the video from {clock(start)} to {clock(end)}. No region was located, so a correction "
            "needs a region drawn by you.")


def _phrase_list(rule: dict) -> str:
    phrases = rule.get("phrases") or []
    return f"“{phrases[0]}”" if len(phrases) == 1 else rule["title"]


def _headline(rule: dict | None, members: list[dict], brand_names: list[str]) -> str:
    if rule:
        hit = next((m["text_read"] for m in members if m.get("text_match") == "exact"), None)
        phrase = next((p for p in rule.get("phrases") or [] if hit and te.contains(hit, p)), None)
        if phrase:
            return f"“{phrase}” shown on screen"
        return f"Potential issue under “{rule['title']}”"
    key = members[0]["category_key"]
    if key == "competitor_branding":
        name = next((n for n, _ in map(_brand_name, members) if n), None)
        kind = "Third-party branding" if brand_names else "Branding to check"
        return f"{kind}: “{name[:60]}”" if name else f"{kind}: name not readable"
    return f"Possible {_words(key)}"


def build(frames: list[dict], policy: dict | None, published: dict | None = None) -> dict:
    """Issues for one published analysis.

    `frames` are audited frame rows (timestamp, frame_number, detections).
    `policy` is the published policy summary (rules + rule_checks) or None.
    `published` is the published record: duration, scene cuts, brand names.
    """
    published = published or {}
    brand_names = list(published.get("brand_names") or [])
    duration = published.get("duration_seconds")
    cuts = (published.get("sampling") or {}).get("scene_cuts")
    times = sorted({float(f.get("timestamp") or 0) for f in frames})
    # The advertiser's own names are allowed under every rule.
    rules = {r["rule_id"]: {**r, "allowed_phrases": [*(r.get("allowed_phrases") or []), *brand_names]}
             for r in (policy or {}).get("rules") or []}
    # A baseline branding finding has no rule; the owner's names stand in.
    own = {"baseline": True, "allowed_phrases": brand_names}
    checks = {c["rule_id"]: c for c in (policy or {}).get("rule_checks") or []}
    findings: list[dict] = []
    for row in frames:
        for index, det in enumerate(row.get("detections") or []):
            findings.append({
                **{k: det.get(k) for k in ("text_read", "text_match", "screen_text", "observed_name",
                                           "source")},
                "frame_number": int(row["frame_number"]), "detection_index": index,
                "timestamp": float(row.get("timestamp") or 0),
                "category_key": det.get("category_key") or "other",
                "description": str(det.get("description") or ""),
                "risk_level": det.get("risk_level"),
                # Migrated rows hold Decimal coordinates.
                "bounding_box": [float(v) for v in det["bounding_box"]] if det.get("bounding_box") else None,
                "rule_id": det.get("rule_id") if det.get("rule_id") in rules else None,
                "second_look": det.get("second_look") if isinstance(det.get("second_look"), dict) else None,
            })
            findings[-1]["allowed_name"] = _allowed_name(
                findings[-1], rules.get(findings[-1]["rule_id"]), row.get("ocr_text") or [])

    groups: dict[str, list[dict]] = {}
    for f in findings:
        groups.setdefault(f["rule_id"] or f"cat:{f['category_key']}", []).append(f)

    issues: list[dict] = []
    covered_text: set[str] = set()
    for key, members_all in groups.items():
        rule = rules.get(key)
        matches = (checks.get(key) or {}).get("text_matches") or []
        branding = rule is None and members_all[0]["category_key"] == "competitor_branding"
        basis_rule = own if branding else rule
        for members in _track(members_all, basis_rule, cuts):
            first, last = members[0]["timestamp"], members[-1]["timestamp"]
            # Results made before text became per-frame evidence (ADR 0032)
            # only carry a summary of when the listed text was read.
            # Never where text IS per-frame evidence, nor on an item read as an
            # allowed name: measured, the advertiser's own can was "confirmed"
            # by a rival's name read elsewhere.
            near = ([] if any(m.get("text_match") for m in members_all)
                    or any(_read_class(m, basis_rule) == "allowed" for m in members) else
                    [m for m in matches if m.get("first_seen") is not None
                     and float(m["first_seen"]) <= last + 1.0
                     and float(m.get("last_seen") or m["first_seen"]) >= first - 1.0])
            certainty, basis = _certainty(basis_rule, members, near)
            if certainty == "text_confirmed":
                covered_text.update(m["text"] for m in matches)
            if near:
                first = min(first, *(float(m["first_seen"]) for m in near))
                last = max(last, *(float(m.get("last_seen") or m["first_seen"]) for m in near))
            exposure = _exposure(first, last, times, cuts or [], duration)
            middle = (first + last) / 2
            rep = max(members, key=lambda m: (m.get("bounding_box") is not None,
                                              m.get("text_match") == "exact",
                                              -abs(m["timestamp"] - middle)))
            levels = Counter(m["risk_level"] for m in members if m["risk_level"] in ("high", "medium", "low"))
            # One level per issue: the rule's, else the one the model gave most
            # often (the higher on a tie), always labelled as its suggestion.
            suggested = min(levels, key=lambda s: (-levels[s], ("high", "medium", "low").index(s))) if levels else None
            boxed = any(m.get("bounding_box") for m in members)
            said = next((m["description"] for m in (rep, *members)
                         if m.get("source") != "recognised_text" and m["description"]), "")
            seen = len({m["timestamp"] for m in members})
            where = _region(rep.get("bounding_box"))
            name = next((n for n, _ in map(_brand_name, members) if n), None) if branding else None
            issues.append({
                "issue_id": _issue_id(key, members[0]["frame_number"], members[0]["detection_index"]),
                "source": "text" if all(m.get("source") == "recognised_text" for m in members) else "visual",
                "title": _headline(rule, members, brand_names),
                "rule_id": rule["rule_id"] if rule else None,
                "rule_title": rule["title"] if rule else None,
                "category_key": members[0]["category_key"],
                "start": exposure["start"], "end": exposure["end"],
                "time_label": _span(exposure["start"], exposure["end"]),
                "where": where or None,
                "seen_in": (f"Seen in {seen} sampled frame{'' if seen == 1 else 's'}"
                            + (f", {where}" if where else "") + "."),
                "severity": (rule or {}).get("severity") or suggested,
                "severity_source": "rule" if (rule or {}).get("severity") else "model",
                "observed": said or rep["description"],
                "observed_by": "model" if said else "text_recognition",
                "why_it_matters": _branding_why(name, brand_names) if branding
                else _why(rule, members[0]["category_key"]),
                "certainty": certainty, "certainty_basis": basis,
                "recommended_action": _visual_action(boxed, exposure),
                "suggested_correction": _suggested(members, exposure["window"], rep.get("bounding_box")),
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
                "severity": rule.get("severity"), "severity_source": "rule",
                "where": None, "seen_in": None, "observed_by": "check", "suggested_correction": None,
                "why_it_matters": _why(rule, rule.get("category")),
                "observed": check.get("detail") or "", "needs_review": True, "evidence": None,
                "findings": []}
        if kind == "required_visual" and status in ("not_observed", "incomplete"):
            issues.append({**base, "issue_id": _issue_id(rid, "missing"), "source": "missing",
                           "title": (f"Required text not found: {_phrase_list(rule)}" if rule.get("phrases")
                                     else f"Required item not found: {rule['title']}"),
                           "start": None, "end": None, "time_label": "Whole video",
                           # Absence is never "confirmed": it was not READ (ADR 0030).
                           "certainty": ("text_not_found" if check.get("checked_by") == "recognised_text"
                                         and status == "not_observed" else "needs_confirmation"),
                           "certainty_basis": ("Part of the video could not be examined, so it may be there."
                                               if status == "incomplete" else
                                               "None of the listed text was read in any analysed frame."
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
                           "title": (f"Prohibited phrase heard: {_phrase_list(rule)}" if heard
                                     else f"Required phrase not heard: {_phrase_list(rule)}"),
                           "start": at, "end": at, "time_label": (f"Heard at {clock(at)}" if at is not None else "Soundtrack"),
                           "certainty": "transcript", "certainty_basis": "Matched as exact words in the English transcript, which can mishear words.",
                           "recommended_action": ("Remove or re-record the line, then upload the new version."
                                                  if heard else "Add the required line to the soundtrack, or confirm by listening.")})
        elif kind == "prohibited_visual":
            # Listed text read on screen that no visual finding covers.
            for m in (check.get("text_matches") or []):
                if m["text"] in covered_text or te.classify(
                        m["text"], rule.get("phrases"), rule["allowed_phrases"]) != "listed":
                    continue
                t0 = float(m.get("first_seen") or 0)
                t1 = float(m.get("last_seen") or t0)
                issues.append({**base, "issue_id": _issue_id(rid, "text", m["text"]), "source": "text",
                               "title": f"“{m['phrase']}” shown on screen",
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
