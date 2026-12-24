"""Visual rules decided by recognised on-screen text (ADR 0030)."""
from __future__ import annotations

import brand_policy


def _rule(kind, **over):
    base = {"rule_id": "r_00000000aa", "kind": kind, "title": "Rule", "category": "disclaimer",
            "severity": "medium", "description": "The on-screen text Terms apply."}
    base.update(over)
    return base


def _ocr(*lines, frames_read=3):
    return {"frames_read": frames_read, "frames_failed": 0,
            "items": [{"text": t, "first_seen": ts, "last_seen": ts, "frames": 1,
                       "frame_number": int(ts), "box": None} for t, ts in lines]}


def _frames(observed_rule=None, detections=()):
    return [{"timestamp": 6.0, "frame_number": 6, "detections": list(detections),
             "required_observed": [observed_rule] if observed_rule else []}]


def check(rule, frames, ocr):
    return brand_policy.evaluate([rule], None, frames, None, ocr)[0]


def test_a_missing_required_text_is_not_observed_even_if_the_model_says_seen():
    """The regression found in the browser: a model 'Seen' on an absent disclaimer."""
    rule = _rule("required_visual", phrases=["Terms apply"])
    out = check(rule, _frames(observed_rule="r_00000000aa"),
                _ocr(("CONTOSO FIZZ - Taste the summer", 6.0)))
    assert out["status"] == "not_observed" and out["checked_by"] == "recognised_text"
    assert "model reported seeing it at 6.0 s" in out["detail"]


def test_required_text_that_was_read_is_observed_with_its_time():
    out = check(_rule("required_visual", phrases=["terms apply"]), _frames(),
                _ocr(("*Terms apply. See site.", 7.0)))
    assert out["status"] == "observed" and "7.0 s" in out["detail"]
    assert out["text_matches"][0]["text"] == "*Terms apply. See site."


def test_prohibited_text_read_on_screen_is_a_finding_without_a_model_detection():
    out = check(_rule("prohibited_visual", phrases=["RivalCola"], category="competitor_branding"),
                _frames(), _ocr(("RIVALCOLA", 3.0)))
    assert out["status"] == "findings" and out["text_matches"][0]["first_seen"] == 3.0


def test_words_must_match_whole_not_as_fragments():
    # "Coke" must not match "Cokeville"; matching is whole words only.
    out = check(_rule("prohibited_visual", phrases=["Coke"]), _frames(), _ocr(("Cokeville", 1.0)))
    assert out["status"] == "no_findings"


def test_without_recognised_text_the_model_decides_and_says_so():
    out = check(_rule("required_visual", phrases=["Terms apply"]),
                _frames(observed_rule="r_00000000aa"), None)
    assert out["status"] == "not_checked" and out["checked_by"] == "model"
    assert "not checked" in out["detail"]


def test_allowed_names_only_on_prohibited_visual_rules_and_old_hashes_hold():
    _, issues = brand_policy.validate_rules([_rule("required_visual", allowed_phrases=["Contoso"])])
    assert any("allowed names" in i.message for i in issues)
    rules, issues = brand_policy.validate_rules([_rule("prohibited_visual",
                                                       allowed_phrases=["Contoso Fizz"])])
    assert not issues and rules[0].allowed_phrases == ["Contoso Fizz"]
    # A rule with none of the new fields serialises exactly as before.
    plain = brand_policy.Rule.model_validate(_rule("prohibited_visual")).stored()
    assert "allowed_phrases" not in plain and "phrases" not in plain


def test_a_heard_prohibited_phrase_records_when_it_was_first_heard():
    rule = {"rule_id": "r_00000000ab", "kind": "audio_content", "title": "No guarantees",
            "category": "claims", "severity": "medium", "phrases": ["guaranteed"]}
    transcript = {"status": "transcribed",
                  "segments": [{"start": 0.4, "end": 2.0, "text": "Contoso Fizz."},
                               {"start": 2.1, "end": 4.0, "text": "Guaranteed to cool you down."}]}
    out = brand_policy.evaluate([rule], None, [], transcript)[0]
    assert out["status"] == "findings" and out["first_heard"] == 2.1
