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


# --- the situations an owner must be able to tell apart ------------------------

def test_the_same_item_just_outside_the_corrected_time_is_its_own_result():
    """The real failure: corrected 4-8 s, still visible at 8.x s."""
    ev = run(an=analysis([det(3.0)]))
    assert ev["outcome"] == verification.OUTCOME_FAILED
    assert ev["result"] == "target_visible_outside_window" and "3.0 s" in ev["reason"]
    assert "whole appearance" in ev["next_step"]


def test_an_item_missed_inside_and_outside_the_time_says_both():
    ev = run(an=analysis([det(1.0), det(3.0)]))
    assert ev["result"] == "target_still_present" and "3.0 s" in ev["reason"]
    assert "whole appearance" in ev["next_step"] and "region" in ev["next_step"]


def test_a_finding_that_says_the_item_is_not_there_does_not_fail_a_correction():
    """Measured on the owner's advert: the can was covered, and the model wrote
    "a can labeled 'NOVA', which is not RIVALCOLA ... does not violate"."""
    import issues

    rule = {"phrases": ["RIVALCOLA"], "allowed_phrases": ["NOVA"]}
    denial = {"description": "A can labeled 'NOVA', which is not RIVALCOLA and does not violate the rule."}
    assert issues.says_absent(denial, rule)
    assert not issues.says_absent({**denial, "text_read": "RIVALCOLA", "text_match": "exact"}, rule)
    assert not issues.says_absent({"description": "A red can on the right."}, rule)

    kept = {**det(1.0), "says_absent": True}
    ev = run(an=analysis([kept]))
    assert ev["result"] == "target_resolved" and ev["set_aside_findings"] == [kept]
    assert run(an=analysis([kept, det(1.0)]))["result"] == "target_still_present"


def test_results_distinguish_present_resolved_and_other_findings():
    present = run(an=analysis([det(1.0)]))
    assert present["result"] == "target_still_present" and "mask" not in present["next_step"]
    blurred = record()
    blurred["edit"] = {**blurred["edit"], "method": "blur"}
    assert "solid mask" in run(rec=blurred, an=analysis([det(1.0)]))["next_step"]
    assert run()["result"] == "target_resolved"
    other = run(an=analysis([det(1.0, category="claims")]))
    assert other["outcome"] == verification.OUTCOME_VERIFIED and other["result"] == "target_resolved_other_findings"
    assert "corrected video" in other["next_step"]
    assert run(an=analysis(timestamps=(5.0,)))["result"] == "insufficient_evidence"


def test_the_first_frame_after_the_window_is_not_inside_it():
    ev = run(an=analysis([det(2.5)], timestamps=(1.0, 2.5)))
    assert ev["covered_timestamps"] == [1.0]


def test_unread_text_in_the_corrected_time_is_not_a_pass():
    rec = record(finding={"category": "c", "rule_id": "r_0000000001", "timestamp_seconds": 1.0, "bounding_box": BOX})
    ev = run(rec=rec, an={**analysis(), "unread_timestamps": [1.0]})
    assert ev["outcome"] == verification.OUTCOME_INCONCLUSIVE and ev["result"] == "insufficient_evidence"


def test_a_name_read_inside_the_corrected_region_is_the_same_place():
    words = [200.0, 600.0, 230.0, 700.0]
    assert run(an=analysis([det(1.0, box=words)]))["target_resolved"] is False
