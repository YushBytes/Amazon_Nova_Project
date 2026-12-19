"""Evidence-backed verification (upgrade Phase 9): same policy, covered
window, spatial and rule-aware target matching, provenance. Pure evaluate()."""

from __future__ import annotations

import verification

BOX = [120.0, 560.0, 420.0, 900.0]


def record(**over):
    base = {"video_id": "vid_src", "output_video_id": "vid_out", "analysis_job_video_id": "vid_out",
            "finding": {"category": "competitor_branding", "timestamp_seconds": 1.0,
                        "bounding_box": BOX},
            "edit": {"method": "mask", "bounding_box": BOX, "start_seconds": 0.5,
                     "end_seconds": 2.5},
            "edit_revision": 2}
    base.update(over)
    return base


def analysis(detections=(), timestamps=(0.0, 1.0, 2.0, 3.0), policy_version="baseline-policy-v1"):
    return {"detections": list(detections), "frames_seen": len(timestamps),
            "frames_audited": len(timestamps), "frames_failed": 0,
            "audited_timestamps": list(timestamps), "published_attempt": 1,
            "policy_version": policy_version, "model_id": "m", "provider": "fixture"}


SOURCE = {"published_attempt": 3, "published": {"policy_version": "baseline-policy-v1"}}


def run(rec=None, an=None, source=SOURCE, policy="target_only"):
    return verification.evaluate(record=rec or record(), job_state="completed",
                                 frames_extracted=4, analysis=an or analysis(), policy=policy,
                                 source=source)


def det(ts=1.0, box=BOX, category="competitor_branding", rule_id=None):
    return {"category": category, "timestamp": ts, "bounding_box": box, "rule_id": rule_id,
            "frame_number": int(ts)}


def test_a_clean_covered_output_is_verified_with_full_provenance():
    ev = run()
    assert ev["outcome"] == verification.OUTCOME_VERIFIED and ev["target_resolved"] is True
    assert ev["covered_timestamps"] == [1.0, 2.0]
    assert ev["edit_revision"] == 2 and ev["correction_method"] == "mask"
    assert ev["source_published_attempt"] == 3 and ev["output_published_attempt"] == 1
    assert ev["source_policy_version"] == ev["output_policy_version"] == "baseline-policy-v1"


def test_a_different_policy_version_is_inconclusive_not_a_pass():
    ev = run(an=analysis(policy_version="pol@v2#abc"))
    assert ev["outcome"] == verification.OUTCOME_INCONCLUSIVE
    assert ev["target_resolved"] is None and "different policy version" in ev["reason"]


def test_no_audited_frame_in_the_corrected_window_is_inconclusive():
    ev = run(an=analysis(timestamps=(4.0, 5.0)))
    assert ev["outcome"] == verification.OUTCOME_INCONCLUSIVE
    assert "not examined" in ev["reason"]


def test_the_same_finding_in_the_window_and_place_is_not_resolved():
    ev = run(an=analysis([det(1.0)]))
    assert ev["outcome"] == verification.OUTCOME_FAILED and ev["target_resolved"] is False
    assert len(ev["target_matches"]) == 1


def test_a_detection_elsewhere_in_the_frame_is_not_the_target():
    ev = run(an=analysis([det(1.0, box=[600, 0, 900, 200])]))
    assert ev["target_resolved"] is True and ev["other_finding_count"] == 1
    assert run(an=analysis([det(1.0, box=[600, 0, 900, 200])]),
               policy="clean_output")["outcome"] == verification.OUTCOME_FAILED


def test_a_detection_outside_the_window_is_not_the_target():
    assert run(an=analysis([det(3.6)]))["target_resolved"] is True


def test_a_policy_finding_matches_by_rule_id():
    rec = record(finding={"category": "competitor", "rule_id": "r_0000000001",
                          "timestamp_seconds": 1.0, "bounding_box": BOX})
    same_rule = run(rec=rec, an=analysis([det(1.0, category="rival", rule_id="r_0000000001")]))
    other_rule = run(rec=rec, an=analysis([det(1.0, category="competitor", rule_id="r_0000000002")]))
    assert same_rule["target_resolved"] is False and other_rule["target_resolved"] is True


def test_box_iou_math():
    assert verification.box_iou([0, 0, 10, 10], [0, 0, 10, 10]) == 1.0
    assert verification.box_iou([0, 0, 10, 10], [20, 20, 30, 30]) == 0.0
    assert abs(verification.box_iou([0, 0, 10, 10], [0, 5, 10, 15]) - 1 / 3) < 1e-9
    assert verification.box_iou(None, [0, 0, 1, 1]) is None
