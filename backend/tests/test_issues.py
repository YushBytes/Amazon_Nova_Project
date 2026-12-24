"""Findings consolidated into reviewable issues (ADR 0030)."""
from __future__ import annotations

import issues

BOX = [400, 600, 700, 800]
RULE = {"rule_id": "r_00000000a1", "kind": "prohibited_visual", "title": "No rival cola",
        "description": "Any rival cola brand. Our own brand Contoso Fizz is allowed.",
        "category": "competitor_branding", "severity": "high",
        "phrases": ["RivalCola"], "allowed_phrases": ["Contoso Fizz", "Contoso"]}


def det(box=BOX, read=None, rule="r_00000000a1"):
    d = {"category_key": "competitor_branding", "description": "A red can reading RIVALCOLA.",
         "risk_level": "medium", "bounding_box": box, "rule_id": rule}
    if read is not None:
        d["second_look"] = {"read": read, "matches": True}
    return d


def frames(*per_second):
    return [{"frame_number": i, "timestamp": float(i), "detections": list(ds)}
            for i, ds in enumerate(per_second)]


def policy(checks=()):
    return {"rules": [RULE], "rule_checks": list(checks)}


def test_one_object_over_consecutive_frames_is_one_issue_with_a_time_range():
    out = issues.build(frames([det()], [det()], [det()]), policy())
    assert len(out["issues"]) == 1
    issue = out["issues"][0]
    assert issue["time_label"] == "0:00–0:02" and len(issue["findings"]) == 3
    assert issue["severity"] == "high"                      # the rule's, not the model's
    assert issue["why_it_matters"].startswith("Your rule “No rival cola”")
    assert issue["needs_review"] and issue["certainty"] == "needs_confirmation"


def test_a_gap_or_a_different_region_starts_a_new_issue():
    far = [0, 0, 100, 100]
    out = issues.build(frames([det()], [], [], [], [det()], [det(box=far)]), policy())
    assert [i["time_label"] for i in sorted(out["issues"], key=lambda i: (i["start"], i["evidence"]["bounding_box"]))] \
        == ["0:00", "0:04", "0:05"]


def test_two_objects_in_the_same_frames_stay_two_issues():
    left, right = [100, 100, 300, 300], [100, 700, 300, 900]
    out = issues.build(frames([det(left), det(right)], [det(left), det(right)]), policy())
    assert len(out["issues"]) == 2 and all(len(i["findings"]) == 2 for i in out["issues"])


def test_close_up_reading_of_a_listed_name_confirms_and_an_allowed_name_is_set_aside_not_dropped():
    confirmed = issues.build(frames([det(read="RivalCola Zero")]), policy())["issues"][0]
    assert confirmed["certainty"] == "close_up_confirmed"
    out = issues.build(frames([det(read="CONTOSO FIZZ")]), policy())
    assert out["issues"] == [] and len(out["set_aside"]) == 1
    assert out["set_aside"][0]["certainty"] == issues.SET_ASIDE
    # Unreadable or unlisted text is NOT set aside: recall is never traded away.
    assert issues.build(frames([det(read="Natasha")]), policy())["issues"][0]["certainty"] == "needs_confirmation"
    assert issues.build(frames([det(read="")]), policy())["issues"][0]["certainty"] == "needs_confirmation"


def test_text_read_on_screen_confirms_a_visual_issue_or_becomes_its_own():
    match = {"phrase": "RivalCola", "text": "RIVALCOLA", "first_seen": 1.0, "last_seen": 2.0,
             "frame_number": 1}
    check = {"rule_id": RULE["rule_id"], "kind": "prohibited_visual", "status": "findings",
             "detail": "", "text_matches": [match]}
    out = issues.build(frames([], [det()], [det()]), policy([check]))
    assert [i["certainty"] for i in out["issues"]] == ["text_confirmed"]
    # The model found nothing, but the listed text was read: still an issue.
    alone = issues.build(frames([], [], []), policy([check]))["issues"]
    assert len(alone) == 1 and alone[0]["source"] == "text" and alone[0]["time_label"] == "0:01–0:02"


def test_a_missing_required_text_and_a_failed_file_rule_are_issues():
    rules = [{"rule_id": "r_00000000b2", "kind": "required_visual", "title": "Terms apply",
              "description": "Disclaimer.", "category": "disclaimer", "severity": "high"},
             {"rule_id": "r_00000000c3", "kind": "media", "title": "At most 30 s",
              "description": "", "category": "format", "severity": "low"}]
    checks = [{"rule_id": "r_00000000b2", "kind": "required_visual", "status": "not_observed",
               "detail": "None of the listed text was recognised on screen.", "checked_by": "recognised_text"},
              {"rule_id": "r_00000000c3", "kind": "media", "status": "failed", "detail": "Duration 40 s."}]
    out = issues.build([], {"rules": rules, "rule_checks": checks})
    by_source = {i["source"]: i for i in out["issues"]}
    assert by_source["missing"]["certainty"] == "text_not_found"   # absence is never "confirmed"
    assert by_source["file"]["certainty"] == "measured" and not by_source["file"]["needs_review"]
    assert out["counts"] == {"high": 1, "medium": 0, "low": 1}


def test_a_baseline_finding_cites_the_baseline_not_an_invented_rule():
    d = det(rule=None)
    out = issues.build(frames([d]), None)
    assert out["issues"][0]["rule_id"] is None
    assert "No brand name is set" in out["issues"][0]["why_it_matters"]
    assert out["issues"][0]["severity_source"] == "model"
    assert out["issues"][0]["severity"] == "medium"         # the model's label, shown as given


def test_no_findings_means_no_issues_and_says_nothing_more():
    out = issues.build(frames([], []), policy())
    assert out == {"issues": [], "set_aside": [], "counts": {"high": 0, "medium": 0, "low": 0},
                   "finding_count": 0}


def test_a_change_of_close_up_reading_splits_the_issue():
    """Found on a real advert: a rival can (4-8 s) then an allowed bottle (9-12 s)
    in the same place had become one 'confirmed' issue spanning both."""
    rival = [det(read="Coca-Cola") for _ in range(5)]
    allowed = [det(read="PEPSI") for _ in range(4)]
    cola = {"rules": [{**RULE, "phrases": ["Coca-Cola", "Coke"], "allowed_phrases": ["Pepsi"]}],
            "rule_checks": []}
    out = issues.build(frames(*[[d] for d in rival + allowed]), cola)
    assert [i["time_label"] for i in out["issues"]] == ["0:00–0:04"]
    assert out["issues"][0]["certainty"] == "close_up_confirmed"
    assert [i["time_label"] for i in out["set_aside"]] == ["0:05–0:08"]
    # An unreadable frame in between does not split a track.
    mixed = issues.build(frames([det(read="Coca-Cola")], [det(read="")], [det(read="Coke")]), cola)
    assert len(mixed["issues"]) == 1


def test_a_rule_finding_is_titled_by_its_rule():
    out = issues.build(frames([det()]), policy())
    assert out["issues"][0]["title"] == "Potential issue under “No rival cola”"


def test_a_heard_phrase_issue_starts_when_it_was_heard():
    rule = {"rule_id": "r_00000000d4", "kind": "audio_content", "title": "No guarantees",
            "description": "", "category": "claims", "severity": "medium",
            "phrases": ["guaranteed"], "phrase_mode": "prohibited"}
    check = {"rule_id": "r_00000000d4", "kind": "audio_content", "status": "findings",
             "detail": "Heard.", "first_heard": 3.2}
    out = issues.build([], {"rules": [rule], "rule_checks": [check]})
    assert out["issues"][0]["time_label"] == "Heard at 0:03" and out["issues"][0]["start"] == 3.2


def test_an_allowed_name_the_frame_text_proves_is_set_aside_but_a_quote_alone_is_not():
    """Measured: the model called the advertiser's own can a rival's, boxed it
    beside its label, and a close-up misread it."""
    def one(description, *read):
        d = {**det(read="RIVA"), "description": description}
        row = {"frame_number": 0, "timestamp": 0.0, "detections": [d],
               "ocr_text": [{"text": t, "box": [10, 10, 30, 90]} for t in read]}
        return issues.build([row], policy())
    own = "A can labelled 'Contoso', the brand name of RivalCola."
    out = one(own, "CONTOSO")
    assert out["issues"] == [] and len(out["set_aside"]) == 1
    assert "Contoso" in out["set_aside"][0]["certainty_basis"]
    assert "RIVA" in out["set_aside"][0]["certainty_basis"]
    for still_open in (one(own), one(own, "CONTOSO", "RIVALCO"),
                       one("A can labelled 'Contoso' beside 'Zestra'.", "CONTOSO")):
        assert len(still_open["issues"]) == 1 and still_open["set_aside"] == []


def test_a_finding_that_says_there_is_nothing_is_set_aside_unless_text_was_read():
    note = "The text 'RIVALCOLA' is not visible. Since it is absent, this rule is satisfied."
    out = issues.build(frames([{**det(box=None), "description": note}]), policy())
    assert out["issues"] == [] and len(out["set_aside"]) == 1
    read = issues.build(frames([{**det(box=None), "description": note,
                                 "text_read": "RIVALCOLA", "text_match": "exact"}]), policy())
    assert read["issues"][0]["certainty"] == "text_confirmed"


def test_text_read_elsewhere_never_confirms_a_different_item():
    """Measured: the advertiser's own can, flagged on the last frame, was shown
    as confirmed because the rival's name had been read elsewhere."""
    match = {"phrase": "RivalCola", "text": "RIVALCOLA", "first_seen": 0.0, "last_seen": 1.0,
             "frame_number": 0}
    check = {"rule_id": RULE["rule_id"], "kind": "prohibited_visual", "status": "findings",
             "detail": "", "text_matches": [match]}
    rival = {**det(), "text_read": "RIVALCOLA", "text_match": "exact"}
    own = {**det(box=[400, 100, 700, 300]), "description": "A blue can.", "screen_text": ["CONTOSO"]}
    unread = {**own, "screen_text": None}
    out = issues.build(frames([rival], [rival], [own]), policy([check]))
    assert [i["certainty"] for i in out["issues"]] == ["text_confirmed"] and len(out["set_aside"]) == 1
    out = issues.build(frames([rival], [rival], [unread]), policy([check]))
    assert sorted(i["certainty"] for i in out["issues"]) == ["needs_confirmation", "text_confirmed"]
    # A result from before per-frame text: an item read as an allowed name.
    out = issues.build(frames([det()], [det()], [own]), policy([check]))
    assert [i["certainty"] for i in out["issues"]] == ["text_confirmed"] and len(out["set_aside"]) == 1
