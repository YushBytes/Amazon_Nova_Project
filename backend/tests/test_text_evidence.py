"""Listed text as per-frame evidence, exposure and brand context (ADR 0032).

Every case below was observed on a real 18 s advert: a rival can on screen
from 4.0 to 9.0 s, a prohibited claim from 9.0 to 14.0 s, a disclaimer that
never appears, and the advertiser's own names throughout.
"""
from __future__ import annotations

import pytest

import brand_policy
import issues
import pipeline
import text_evidence as te

CAN, LABEL = [545, 730, 725, 960], [610, 760, 650, 930]
CLAIM = [420, 150, 470, 850]
RIVAL = {"rule_id": "r_00000000a1", "kind": "prohibited_visual", "title": "No rival branding",
         "description": "RIVALCOLA must not appear.", "category": "competitor_branding",
         "severity": "high", "phrases": ["RIVALCOLA"], "allowed_phrases": ["NOVA"]}
PROMISE = {"rule_id": "r_00000000b2", "kind": "prohibited_visual", "title": "No guarantees",
           "description": "No accuracy promise.", "category": "claims", "severity": "medium",
           "phrases": ["Guaranteed accuracy"]}


@pytest.mark.parametrize("text,phrase,expected", [
    ("RIVAL COLA zero", "RIVALCOLA", True),
    ("Al findings require human review", "AI findings require human review", True),
    ("Arrival colander", "RIVALCOLA", False),       # never inside other words
    ("Guaranteed accuracy?", "guaranteed ACCURACY", True),
    ("Item 1 2 3", "12", False),                    # digits are never joined
    ("Novelty", "Nova", False),
])
def test_matching_rules(text, phrase, expected):
    assert te.contains(text, phrase) is expected


@pytest.mark.parametrize("text,kind", [
    ("VALCOLA", "partial"), ("RIVALCOLA", "listed"), ("NOVA", "allowed"), ("Fresh juice", "other"), ("", None)])
def test_a_cropped_name_is_partial_never_listed(text, kind):
    assert te.classify(text, ["RIVALCOLA"], ["NOVA"]) == kind


def test_a_disclaimer_wrapped_over_two_lines_is_read_as_one():
    lines = [{"text": "Al findings require", "box": [900, 200, 930, 800]},
             {"text": "human review", "box": [935, 300, 965, 700]},
             {"text": "human error", "box": [100, 300, 130, 700]}]
    hit, = te.find("AI findings require human review", lines)
    assert hit["match"] == "exact" and hit["box"] == [900, 200, 965, 800]
    assert te.find("AI findings require human review", lines[::2]) == []


def test_a_prohibited_claim_the_model_missed_is_still_a_finding_and_nothing_is_removed():
    rules = [{**PROMISE}, {**RIVAL}]
    model = [{"category": "x", "rule_id": RIVAL["rule_id"], "bounding_box": CAN, "description": "A can."}]
    out = te.apply(model, [{"text": "Guaranteed accuracy", "box": CLAIM}, {"text": "RIVALCOLA", "box": LABEL}], rules)
    assert len(out) == 2
    assert out[0]["text_match"] == "exact" and out[0]["bounding_box"] == CAN     # words found on the can
    assert out[1]["source"] == "recognised_text" and out[1]["rule_id"] == PROMISE["rule_id"]
    assert out[1]["bounding_box"] == CLAIM and out[1]["risk_level"] == "medium"
    assert "text_match" not in model[0]                                          # input untouched


def test_a_model_box_beside_the_words_it_quotes_is_one_finding_with_the_exact_region():
    model = [{"category": "claims", "rule_id": PROMISE["rule_id"], "bounding_box": [480, 150, 520, 850],
              "description": "The text 'Guaranteed accuracy' is visible."}]
    lines = [{"text": "Guaranteed accuracy", "box": CLAIM}]
    finding, = te.apply(model, lines, [PROMISE])
    assert finding["bounding_box"] == CLAIM and finding["model_bounding_box"] == [480, 150, 520, 850]
    assert finding["text_match"] == "exact"
    assert te.settles(model[0]["bounding_box"], model[0]["description"], lines, PROMISE)
    assert not te.settles(model[0]["bounding_box"], "Something else.", lines, PROMISE)


def advert():
    """Per-frame rows for the advert, with the readings that split the can."""
    rows = []
    for t in range(18):
        lines, dets = [], []
        if 4 <= t < 9:
            lines = [{"text": "RIVALCOLA" if t != 6 else "VALCOLA", "box": LABEL}]
            dets = [{"category_key": "competitor_branding", "description": "A can.", "risk_level": "low",
                     "bounding_box": CAN, "rule_id": RIVAL["rule_id"],
                     "second_look": {"read": ["RIVALCOLA", "ALCOLA", "VALCOLA"][t % 3], "matches": True}}]
        if 9 <= t < 14:
            lines = [{"text": "Guaranteed accuracy", "box": CLAIM}]
        rows.append({"frame_number": t, "timestamp": float(t), "ocr_status": "read", "ocr_text": lines,
                     "detections": te.apply(dets, lines, [RIVAL, PROMISE])})
    return rows


PUBLISHED = {"duration_seconds": 18.0, "brand_names": ["NovaFlow", "NOVA"],
             "sampling": {"scene_cuts": [4.0, 9.0, 14.0]}}


def test_each_violation_is_one_issue_with_its_true_time_range():
    out = issues.build(advert(), {"rules": [RIVAL, PROMISE], "rule_checks": []}, PUBLISHED)
    can, claim = out["issues"]
    assert (can["start"], can["end"], len(can["findings"])) == (4.0, 9.0, 5)
    assert (claim["start"], claim["end"], len(claim["findings"])) == (9.0, 14.0, 5)
    assert can["title"] == "“RIVALCOLA” shown on screen" and claim["title"] == "“Guaranteed accuracy” shown on screen"
    assert can["severity"] == "high" and can["severity_source"] == "rule"
    assert can["certainty"] == claim["certainty"] == "text_confirmed"
    # The correction offered reaches the moment the can is gone, not the last sighting.
    fix = can["suggested_correction"]
    assert (fix["start_seconds"], fix["end_seconds"], fix["motion"]) == (4.0, 9.0, "static")
    assert "0:09.0" in can["recommended_action"]


def test_without_cuts_a_correction_reaches_the_next_clean_sample():
    out = issues.build(advert(), {"rules": [RIVAL], "rule_checks": []}, {"duration_seconds": 18.0})
    can = out["issues"][0]
    assert (can["start"], can["end"]) == (4.0, 8.0)            # only what was seen
    assert (can["suggested_correction"]["start_seconds"], can["suggested_correction"]["end_seconds"]) == (3.0, 9.0)


def test_an_item_still_visible_at_the_end_is_corrected_to_the_end():
    rows = [r for r in advert() if r["timestamp"] < 7]
    can = issues.build(rows, {"rules": [RIVAL], "rule_checks": []}, {**PUBLISHED, "duration_seconds": 7.0})["issues"][0]
    assert can["end"] == can["suggested_correction"]["end_seconds"] == 7.0


def test_a_moving_item_is_one_issue_and_is_followed():
    rows = [{"frame_number": t, "timestamp": float(t), "detections": [
        {"category_key": "c", "description": "", "bounding_box": [400, 100 + 200 * t, 500, 200 + 200 * t],
         "rule_id": RIVAL["rule_id"], "text_read": "RIVALCOLA", "text_match": "exact"}]} for t in range(4)]
    out = issues.build(rows, {"rules": [RIVAL], "rule_checks": []}, {"sampling": {"scene_cuts": []}})
    assert len(out["issues"]) == 1 and out["issues"][0]["suggested_correction"]["motion"] == "tracked"


def test_a_followed_region_starts_from_the_finding_that_anchors_the_tracking():
    """Tracking starts at the finding's own time. A box from another moment
    put the mask on the background and left the item in view."""
    # It grows as it moves, so its largest box is never where it was first seen.
    boxes = [[400 - 20 * t, 100 + 200 * t, 500 + 20 * t, 200 + 220 * t] for t in range(4)]
    rows = [{"frame_number": t, "timestamp": float(t), "detections": [
        {"category_key": "c", "description": "", "bounding_box": box, "rule_id": RIVAL["rule_id"],
         "text_read": "RIVALCOLA", "text_match": "exact"}]} for t, box in enumerate(boxes)]
    issue = issues.build(rows, {"rules": [RIVAL], "rule_checks": []}, {"sampling": {"scene_cuts": []}})["issues"][0]
    around = lambda s, b: s[0] <= b[0] and s[1] <= b[1] and s[2] >= b[2] and s[3] >= b[3] and s[1] > b[1] - 50  # noqa: E731
    assert around(issue["suggested_correction"]["bounding_box"], issue["evidence"]["bounding_box"])
    for box in boxes:
        fix = issues.suggestion_for(issue, box)
        assert around(fix["bounding_box"], box) and fix["motion"] == "tracked"
        assert fix["end_seconds"] == issue["suggested_correction"]["end_seconds"]
    assert issues.suggestion_for(issue, None) is None        # nothing to follow from: the owner draws it


def test_a_still_region_keeps_covering_every_sighting():
    can = issues.build(advert(), {"rules": [RIVAL], "rule_checks": []}, PUBLISHED)["issues"][0]
    assert issues.suggestion_for(can, [1, 1, 2, 2]) == can["suggested_correction"]


def branding(name, t, lines=None, risk="high"):
    return {"frame_number": t, "timestamp": float(t), "detections": [
        {"category_key": "competitor_branding", "description": f"Shows {name}.", "risk_level": risk,
         "bounding_box": CAN, "observed_name": name, "screen_text": lines or [name]}]}


def test_the_advertisers_own_names_are_set_aside_and_a_rival_is_a_potential_concern():
    rows = [branding("NovaFlow", 0), branding("NOVA", 5, ["NOVA / FLOW"]), branding("RIVALCOLA", 10, risk="low"),
            branding("RIVALCOLA", 11), branding("RIVALCOLA", 12)]
    out = issues.build(rows, None, PUBLISHED)
    assert len(out["set_aside"]) == 2 and out["finding_count"] == 5            # kept, not dropped
    rival, = out["issues"]
    assert rival["title"] == "Third-party branding: “RIVALCOLA”"
    assert rival["certainty"] == "needs_confirmation" and rival["severity_source"] == "model"
    assert rival["severity"] == "high"                                         # one level per issue
    assert "does not know whether it is a competitor" in rival["why_it_matters"]


def test_own_name_claimed_by_the_model_but_not_read_there_is_not_set_aside():
    out = issues.build([branding("NovaFlow", 1, ["RIVALCOLA"])], None, PUBLISHED)
    assert out["set_aside"] == [] and len(out["issues"]) == 1


# --- rule outcomes -----------------------------------------------------------

REQUIRED = {"rule_id": "r_00000000c3", "kind": "required_visual", "title": "Disclaimer",
            "description": "Must be shown.", "category": "disclaimer", "severity": "high",
            "phrases": ["AI findings require human review"]}


def outcome(rule, rows, text, **kw):
    return brand_policy.evaluate([rule], None, rows, None, text, **kw)[0]


def test_a_required_text_only_the_model_saw_is_not_observed():
    rows = [{**r, "required_observed": [REQUIRED["rule_id"]]} for r in advert()]
    assert outcome(REQUIRED, rows, {"frames_read": 18})["status"] == "not_observed"


@pytest.mark.parametrize("text,kw", [({"frames_read": 17, "frames_failed": 1}, {}),
                                     ({"frames_read": 18}, {"incomplete": "The end was not examined."})])
def test_nothing_found_in_a_partly_examined_video_is_incomplete_not_clean(text, kw):
    rows = [r for r in advert() if r["timestamp"] < 4]
    assert outcome(PROMISE, rows, text, **kw)["status"] == "incomplete"
    assert outcome(REQUIRED, rows, text, **kw)["status"] == "incomplete"
    assert outcome(PROMISE, advert(), text, **kw)["status"] == "findings"      # evidence still counts


# --- unchanged pictures --------------------------------------------------------

def test_only_an_unchanged_picture_is_reused():
    import cv2
    import numpy as np

    rng = np.random.default_rng(1)
    base = cv2.GaussianBlur(rng.integers(0, 255, (360, 640), np.uint8), (0, 0), 5)
    jpg = lambda im, q=92: cv2.imencode(".jpg", im, [cv2.IMWRITE_JPEG_QUALITY, q])[1].tobytes()  # noqa: E731
    small = base.copy()
    small[40:56, 40:56] = 255 - small[40:56, 40:56] // 2           # a 16 px change
    frames = {0: jpg(base), 1: jpg(base, 80), 2: jpg(small), 3: jpg(base)}
    assert pipeline.frame_repeats(frames) == {1: (0, "near_identical"), 3: (0, "identical")}


def test_slow_change_never_accumulates_into_a_reused_frame():
    import cv2
    import numpy as np

    frames = {n: cv2.imencode(".jpg", np.full((64, 64), 40 + 8 * n, np.uint8))[1].tobytes() for n in range(9)}
    repeats = pipeline.frame_repeats(frames)
    assert all(8 * (n - first) <= pipeline.NEAR_IDENTICAL_BLOCK_DIFF for n, (first, _) in repeats.items())
