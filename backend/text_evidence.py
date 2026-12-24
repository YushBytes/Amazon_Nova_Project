"""Listed names and phrases found in recognised on-screen text. Pure: no I/O.

Literal text rules are decided by what was READ, frame by frame, rather than
by the vision model's opinion of what it saw. Three measured OCR behaviours
are handled, each by a fixed, reproducible rule and never by a model:

- look-alike characters: "AI" is read as "Al" (measured on a real advert), so
  i/l/1/| and o/0 compare equal, on both sides;
- spacing: "NOVA / FLOW", "RIVAL COLA" and "RIVALCOLA" are the same name;
- wrapping: a disclaimer set over two or three lines is joined before
  matching, with one box around all of it.

An `exact` match is evidence. A `partial` one (a cropped, half-hidden or
slightly misread name) only ever asks a person to look; it can never satisfy
a REQUIRED text.
"""
from __future__ import annotations

import difflib

from media_text import normalize_words

# Part of the frame-reuse identity: change a rule here -> bump it.
VERSION = "text-evidence-v1"

_LOOKALIKE = str.maketrans({"i": "l", "1": "l", "|": "l", "0": "o"})
MIN_JOINED = 5          # shorter names must match as whole words
PARTIAL_MIN_CHARS = 5
PARTIAL_MIN_SHARE = 0.6
PARTIAL_MIN_RATIO = 0.85
MAX_JOINED_LINES = 4


def _tokens(text: str) -> list[str]:
    return [t.translate(_LOOKALIKE) for t in normalize_words(text or "")]


def fold(text: str) -> str:
    """One comparable form of a name, whatever its case, spacing or look-alikes."""
    return "".join(_tokens(text))


def contains(text: str, phrase: str) -> bool:
    """`phrase` appears in `text` as whole words (rules above)."""
    words, target = _tokens(text), _tokens(phrase)
    if not target:
        return False
    n = len(target)
    if any(words[i:i + n] == target for i in range(len(words) - n + 1)):
        return True
    joined = "".join(target)
    # Digits stay exact: "1 2" must never match "12".
    if len(joined) < MIN_JOINED or any(c.isdigit() for c in "".join(normalize_words(phrase))):
        return False
    for i in range(len(words)):
        run = ""
        for word in words[i:]:
            run += word
            if run == joined:
                return True
            if len(run) >= len(joined):
                break
    return False


def is_partial(text: str, phrase: str) -> bool:
    """One word-run of `text` is most of a NAME, or one misread away from it.
    Only for names (one or two words): half a sentence proves nothing."""
    if len(_tokens(phrase)) > 2:
        return False
    target = "".join(_tokens(phrase))
    if len(target) < PARTIAL_MIN_CHARS or contains(text, phrase):
        return False
    words = _tokens(text)
    for candidate in {*words, "".join(words)}:
        if len(candidate) < PARTIAL_MIN_CHARS:
            continue
        if candidate in target and len(candidate) >= PARTIAL_MIN_SHARE * len(target):
            return True
        if difflib.SequenceMatcher(None, candidate, target).ratio() >= PARTIAL_MIN_RATIO:
            return True
    return False


def classify(text: str, listed=None, allowed=None) -> str | None:
    """What a reading says about a rule: "listed", "partial", "allowed",
    "other", or None when nothing was legible."""
    if not (text or "").strip():
        return None
    if any(contains(text, p) for p in listed or []):
        return "listed"
    if any(contains(text, a) for a in allowed or []):
        return "allowed"
    if any(is_partial(text, p) for p in listed or []):
        return "partial"
    return "other"


def _union(boxes: list) -> list[float] | None:
    boxes = [b for b in boxes if b]
    if not boxes:
        return None
    return [min(b[0] for b in boxes), min(b[1] for b in boxes),
            max(b[2] for b in boxes), max(b[3] for b in boxes)]


def _follows(a, b) -> bool:
    """Line `b` continues line `a`: directly below it with horizontal overlap,
    or beside it on the same row, in similar-sized type."""
    if not a or not b:
        return False
    ha, hb = a[2] - a[0], b[2] - b[0]
    if min(ha, hb) <= 0 or max(ha, hb) > 1.8 * min(ha, hb):
        return False
    below = -0.3 * ha <= b[0] - a[2] <= 1.0 * max(ha, hb)
    overlap = min(a[3], b[3]) - max(a[1], b[1])
    if below and overlap >= 0.3 * min(a[3] - a[1], b[3] - b[1]):
        return True
    same_row = abs((a[0] + a[2]) - (b[0] + b[2])) / 2 <= 0.5 * max(ha, hb)
    return same_row and 0 <= b[1] - a[3] <= 2.0 * max(ha, hb)


def find(phrase: str, lines: list[dict]) -> list[dict]:
    """Every place `phrase` was read in one frame: [{phrase, text, box, match}].

    Single lines first; wrapped lines are only joined when no line holds the
    phrase on its own. Partial matches only when nothing exact was read.
    """
    def hit(text, box, match):
        return {"phrase": phrase, "text": text, "box": box, "match": match}

    exact = [hit(x["text"], x.get("box"), "exact") for x in lines if contains(x["text"], phrase)]
    if exact:
        return exact
    ordered = sorted((x for x in lines if x.get("box")), key=lambda x: (x["box"][0], x["box"][1]))
    for i, first in enumerate(ordered):
        chain = [first]
        for nxt in ordered[i + 1:]:
            if len(chain) >= MAX_JOINED_LINES:
                break
            if _follows(chain[-1]["box"], nxt["box"]):
                chain.append(nxt)
                text = " ".join(c["text"] for c in chain)
                if contains(text, phrase):
                    return [hit(text, _union([c["box"] for c in chain]), "exact")]
    return [hit(x["text"], x.get("box"), "partial") for x in lines if is_partial(x["text"], phrase)]


def containment(inner, outer) -> float:
    """Share of `inner`'s area inside `outer` (0-1)."""
    if not inner or not outer:
        return 0.0
    area = (inner[2] - inner[0]) * (inner[3] - inner[1])
    h = min(inner[2], outer[2]) - max(inner[0], outer[0])
    w = min(inner[3], outer[3]) - max(inner[1], outer[1])
    return max(0.0, h) * max(0.0, w) / area if area > 0 else 0.0


def lines_inside(box, lines: list[dict]) -> list[str]:
    """Recognised lines lying mostly inside a region."""
    return [x["text"] for x in lines if containment(x.get("box"), box) >= 0.6]


def settles(finding_box, description: str, lines: list[dict], rule: dict) -> bool:
    """Recognised text already answers what this finding is about: a listed or
    allowed name inside its region, or the listed words the model quotes."""
    listed, allowed = rule.get("phrases"), rule.get("allowed_phrases")
    if any(classify(t, listed, allowed) in ("listed", "allowed") for t in lines_inside(finding_box, lines)):
        return True
    return any(contains(description, p) and any(h["match"] == "exact" for h in find(p, lines))
               for p in listed or [])


def apply(detections: list[dict], lines: list[dict], rules: list[dict]) -> list[dict]:
    """One frame's findings with its recognised text applied as evidence.

    - a model finding that surrounds a listed text records what was read;
    - a listed text no model finding covers becomes a finding of its own, so a
      prohibited claim is reported on EVERY frame it was read on;
    - every boxed finding records the text inside it. Nothing is removed.
    """
    out = [dict(d) for d in detections]
    for rule in rules:
        if rule.get("kind") != "prohibited_visual" or not rule.get("phrases"):
            continue
        rid = rule["rule_id"]
        hits = [h for p in rule["phrases"] for h in find(p, lines)
                if classify(h["text"], rule["phrases"], rule.get("allowed_phrases")) != "allowed"]
        for h in hits:
            mine = [d for d in out if d.get("rule_id") == rid]
            owner = next((d for d in mine if d.get("bounding_box")
                          and containment(h["box"], d["bounding_box"]) >= 0.5), None)
            if owner is None:
                owner = next((d for d in mine if not d.get("bounding_box")
                              and not d.get("text_read")), None)
            if owner is None and h["match"] == "exact" and h["box"]:
                # The model quotes these words but boxed the wrong place
                # (measured: just below them). Same finding, exact region.
                owner = next((d for d in mine if not d.get("text_read")
                              and contains(d.get("description") or "", h["phrase"])), None)
                if owner is not None:
                    owner.update(model_bounding_box=owner["bounding_box"], bounding_box=h["box"])
            if owner is not None:
                if not owner.get("bounding_box") and h["box"]:
                    owner["bounding_box"] = h["box"]
                if owner.get("text_match") != "exact":
                    owner.update(text_read=h["text"][:80], text_match=h["match"])
                continue
            said = ("The listed text “{}” was read on screen." if h["match"] == "exact"
                    else "Text close to a listed name was read on screen: “{}”.")
            finding = {"category": rule["category"], "category_key": rule["category"],
                       "description": said.format(h["text"][:80]),
                       "risk_level": rule.get("severity"), "rule_id": rid,
                       "source": "recognised_text",
                       "text_read": h["text"][:80], "text_match": h["match"]}
            if h["box"]:
                finding["bounding_box"] = h["box"]
            out.append(finding)
    for d in out:
        if d.get("bounding_box") and lines:
            inside = lines_inside(d["bounding_box"], lines)
            if inside:
                d["screen_text"] = [t[:80] for t in inside[:5]]
    return out


__all__ = ("VERSION", "apply", "classify", "contains", "containment", "find", "fold", "is_partial",
           "lines_inside", "settles")
